#!/usr/bin/env python3
"""Submit, resume and download ZZAI scene, narration and presenter tasks."""
import argparse
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from uuid import uuid4

API = "https://api.seedance.nz"
SIGNUP = "https://www.zzai.app/?s=xhFC"
TTS = "doubao-seed-tts-2.0"
VIDEO = "minimax-h3-comfyui-max"
SCENE = "zhenzhen-image-g-v2.6-lowprice"
SPEAKER = "zh_female_vv_uranus_bigtts"
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp"}
IMAGE_LIMIT = 20 * 1024**2


class TransientRequest(RuntimeError):
    pass


class NoApiRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


API_OPENER = build_opener(NoApiRedirect())


def read_json(request):
    try:
        with API_OPENER.open(request, timeout=75) as response:
            return json.load(response)
    except HTTPError as error:
        detail = clean_error(error.read(2048).decode(errors="replace"))
        error_type = TransientRequest if error.code in {408, 429} or error.code >= 500 else RuntimeError
        raise error_type(f"HTTP {error.code}: {detail}") from None
    except (URLError, TimeoutError, OSError, ValueError) as error:
        raise TransientRequest(f"请求或响应异常（{type(error).__name__}）") from None


def clean_error(detail):
    key = os.environ.get("ZHENZHEN_API_KEY", "").strip()
    if key:
        detail = detail.replace(key, "[redacted]")
    return re.sub(r'https?://[^\s"<>]+', lambda match: SIGNUP if match[0] == SIGNUP else "[url]", detail)[:500]


def key_headers():
    key = os.environ.get("ZHENZHEN_API_KEY", "").strip()
    if not key:
        raise ValueError(f"未检测到 ZHENZHEN_API_KEY。请使用 ZZAI 推广注册链接 {SIGNUP} 注册，创建 API Key 后配置环境变量。")
    return {"Authorization": f"Bearer {key}", "Accept": "application/json"}


def api(path, payload=None):
    headers = key_headers()
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload, ensure_ascii=False).encode()
    return read_json(Request(API + path, data=body, headers=headers))


def assert_https(url):
    if not isinstance(url, str) or urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
        raise ValueError("ZZAI 素材和结果链接必须为 HTTPS URL。")
    return url


def upload(path):
    boundary = uuid4().hex
    suffix = path.suffix.lower()
    mime = mimetypes.guess_type("asset" + suffix)[0] or "application/octet-stream"
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            f'filename="asset{suffix}"\r\nContent-Type: {mime}\r\n\r\n')
    tail = f"\r\n--{boundary}--\r\n"
    headers = {**key_headers(), "Content-Type": f"multipart/form-data; boundary={boundary}"}
    result = read_json(Request(API + "/v1/files/upload",
                               data=head.encode() + path.read_bytes() + tail.encode(), headers=headers))
    return assert_https(result.get("url"))


def atomic_json(path, value):
    temp = path.with_name(path.name + f".{uuid4().hex}.tmp")
    fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def file_sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def media_hash(path, suffixes, max_bytes):
    if path.suffix.lower() not in suffixes:
        raise ValueError(f"不支持的素材格式：{path.suffix}")
    if not 0 < path.stat().st_size <= max_bytes:
        raise ValueError(f"素材大小须介于 1–{max_bytes} 字节。")
    return file_sha256(path)


def download(url, path):
    temp = path.with_name(path.name + f".{uuid4().hex}.part")
    try:
        request = Request(assert_https(url), headers={"User-Agent": "Mozilla/5.0", "Range": "bytes=0-"})
        with urlopen(request, timeout=120) as response, temp.open("xb") as stream:
            if "html" in response.headers.get("Content-Type", "").lower():
                raise RuntimeError("下载地址返回了网页。")
            length = response.headers.get("Content-Length")
            if response.status == 206:
                span = re.fullmatch(r"bytes 0-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
                if not span or int(span[1]) + 1 != int(span[2]):
                    raise RuntimeError("CDN 只返回部分媒体数据，请重新下载。")
                length = span[2]
            shutil.copyfileobj(response, stream)
        size = temp.stat().st_size
        if size == 0 or (length is not None and size != int(length)):
            raise RuntimeError("下载文件为空或不完整。")
        digest = file_sha256(temp)
        try:
            os.link(temp, path)
        except FileExistsError:
            if not path.is_file() or file_sha256(path) != digest:
                raise RuntimeError("输出路径已有不同内容，请使用新的 --out 路径恢复下载。") from None
        return digest
    except HTTPError as error:
        if error.code in {401, 403, 410} and b"expired" in error.read(2048).lower():
            raise RuntimeError("结果直链已过期，请到 ZZAI 控制台检查原任务的下载入口。") from None
        raise RuntimeError(f"结果下载返回 HTTP {error.code}，可恢复查询原任务。") from None
    except (URLError, OSError, TimeoutError) as error:
        raise RuntimeError(f"结果下载失败（{type(error).__name__}），重新执行同一命令可继续下载。") from None
    finally:
        temp.unlink(missing_ok=True)


def run_task(kind, payload, inputs, args):
    path = f"/v1/{kind}/generations"
    state_path = args.state
    args.out.parent.mkdir(parents=True, exist_ok=True)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    fingerprint = hashlib.sha256(json.dumps([payload, inputs], sort_keys=True).encode()).hexdigest()
    fd = None
    if not state_path.exists():
        try:
            fd = os.open(state_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
    if fd is not None:
        state = {"model": payload["model"], "fingerprint": fingerprint, "status": "SUBMITTING"}
        with os.fdopen(fd, "w") as stream:
            json.dump(state, stream)
        if kind in {"image", "video"}:
            try:
                payload["images"] = [upload(args.image)]
                if kind == "video":
                    payload["metadata"]["audio_urls"] = [upload(args.audio)]
                elif args.background:
                    payload["images"].append(upload(args.background))
            except (RuntimeError, ValueError, OSError):
                # A generation request has not been sent yet.
                state_path.unlink()
                raise
        try:
            response = api(path, payload)
        except RuntimeError as error:
            raise RuntimeError(f"提交未取得任务 ID，保留状态文件。请先到 ZZAI 控制台核对。{error}") from None
        task_id = response.get("task_id") or response.get("id")
        if not isinstance(task_id, str) or not task_id:
            raise RuntimeError("提交响应缺少任务 ID。请先到 ZZAI 控制台核对。")
        state.update(task_id=task_id, status="QUEUED")
        atomic_json(state_path, state)
    else:
        state = json.loads(state_path.read_text())
        if state.get("fingerprint") != fingerprint:
            raise ValueError("状态文件与本次参数或素材不匹配。新任务使用新的 --state。")
        task_id = state.get("task_id")
        if not task_id:
            raise RuntimeError("此前提交结果未知。先查 ZZAI 控制台，取到任务 ID 后运行 resume。")
    poll(kind, task_id, args.out, state_path, state, args.wait)


def poll(kind, task_id, out, state_path, state, wait):
    print(f"ZZAI {kind} task: {task_id}", flush=True)
    if state.get("status") == "SUCCESS" and out.is_file() and out.stat().st_size:
        expected = state.get("output_sha256")
        if expected:
            if file_sha256(out) != expected:
                raise ValueError("现有文件与已保存的任务结果不符，请使用新的 --out 路径恢复。")
            print(out, flush=True)
            return
    deadline = time.monotonic() + wait
    previous = None
    while True:
        try:
            response = api(f"/v1/{kind}/generations/{quote(task_id, safe='')}")
        except TransientRequest:
            if time.monotonic() >= deadline:
                raise RuntimeError("查询超时。保留任务 ID，使用原命令继续查询。") from None
            time.sleep(10)
            continue
        data = response.get("data")
        if not isinstance(data, dict):
            raise RuntimeError("查询响应缺少 data。可使用原任务 ID 恢复查询。")
        status = str(data.get("status", "UNKNOWN")).upper()
        if status != previous:
            print(status, flush=True)
            previous = status
        if status in {"FAILURE", "FAILED", "CANCELLED", "CANCELED"}:
            state.update(status=status)
            atomic_json(state_path, state)
            reason = clean_error(str(data.get("fail_reason") or data.get("error") or ""))
            raise RuntimeError(f"任务终止：{reason}")
        if status == "SUCCESS":
            url = data.get("result_url")
            usage = data.get("usage")
            if isinstance(usage, dict):
                state["usage"] = {field: usage[field] for field in ("amount", "currency") if field in usage}
            if state.get("status") != "SUCCESS":
                state.update(status="READY_TO_DOWNLOAD")
                atomic_json(state_path, state)
            digest = download(url, out)
            state.update(status="SUCCESS", output_sha256=digest)
            atomic_json(state_path, state)
            print(out, flush=True)
            return
        if time.monotonic() >= deadline:
            raise RuntimeError("等待超时。保留任务 ID，重跑原命令或使用 resume 继续查询。")
        time.sleep(5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="仅检测环境变量")
    voices = commands.add_parser("voices", help="离线查找豆包 TTS 2.0 预设音色")
    voices.add_argument("--gender", choices=["female", "male"])
    voices.add_argument("--language", help="主用语种，如 zh-cn、en、ja")
    voices.add_argument("--query", help="搜索音色名、用途或 ID")
    voices.add_argument("--json", action="store_true")
    tts = commands.add_parser("tts")
    tts.add_argument("--text", required=True)
    tts.add_argument("--speaker", default=SPEAKER)
    tts.add_argument("--rate", type=int, default=-10)
    tts.add_argument("--instruction")
    tts.add_argument("--language")
    scene = commands.add_parser("scene", help="用主持人参考图制作带环境的口播参考图")
    scene.add_argument("--portrait", dest="image", type=Path, required=True)
    scene.add_argument("--background", type=Path, help="可选的室内或外景参考图")
    scene.add_argument("--prompt", required=True, help="描述要保留的形象、环境、光线和机位")
    scene.add_argument("--ratio", choices=["16:9", "9:16"], default="16:9")
    scene.add_argument("--resolution", choices=["1k", "2k", "4k"], default="2k")
    video = commands.add_parser("video")
    video.add_argument("--image", type=Path, required=True)
    video.add_argument("--audio", type=Path, required=True)
    video.add_argument("--prompt", required=True)
    video.add_argument("--seconds", type=int, choices=range(3, 16), required=True)
    video.add_argument("--ratio", choices=["16:9", "9:16"], default="16:9")
    video.add_argument("--resolution", choices=["480p", "608p", "768p", "896p", "1088p", "1280p", "1440p"], default="1088p")
    resume = commands.add_parser("resume")
    resume.add_argument("kind", choices=["audio", "image", "video"])
    resume.add_argument("task_id")
    for command in (tts, scene, video, resume):
        command.add_argument("--out", type=Path, required=True)
        command.add_argument("--state", type=Path, required=True)
        command.add_argument("--wait", type=int, default=1200)
    args = parser.parse_args()
    if args.command == "voices":
        path = Path(__file__).resolve().parent.parent / "references" / "doubao-voices.json"
        catalog = json.loads(path.read_text(encoding="utf-8"))
        language = (args.language or "").lower()
        query = (args.query or "").strip().casefold()
        matches = [
            voice for voice in catalog
            if (not args.gender or voice["gender"] == args.gender)
            and (not language or voice["language"] == language or voice["language"].startswith(language + "-"))
            and any(query in voice[field].casefold() for field in ("name", "speaker", "use"))
        ]
        if args.json:
            print(json.dumps(matches, ensure_ascii=False, indent=2))
        else:
            labels = {"tested_on_zzai": "ZZAI 已实测", "zzai_doc_example": "ZZAI 文档示例"}
            for voice in matches:
                status = labels.get(voice.get("zzai_status"), "火山官方预设")
                fields = [voice[key] for key in ("name", "gender", "language", "speaker", "use")]
                print(*fields, status, sep="\t")
            if not matches:
                print("没有匹配的内置音色。可调整筛选条件或查看火山官方音色表。")
        return
    key_headers()
    if args.command == "doctor":
        print("ZHENZHEN_API_KEY 已配置。")
        return
    if args.out.resolve() == args.state.resolve():
        raise ValueError("媒体输出和任务状态须使用不同路径。")
    if args.out.exists() and not args.state.exists():
        raise ValueError("媒体输出已存在，请使用新的 --out 路径。")
    if args.command == "tts":
        if not 1 <= len(args.text.strip()) <= 10000 or not -50 <= args.rate <= 100:
            raise ValueError("请检查文本长度和 speech_rate。")
        metadata = {"speaker": args.speaker, "format": "mp3", "sample_rate": "24000",
                    "speech_rate": args.rate, "enable_subtitle": False}
        if args.instruction:
            if len(args.instruction) > 500:
                raise ValueError("语音指令最长 500 字符。")
            metadata["context_texts"] = args.instruction
        if args.language:
            metadata["explicit_language"] = args.language
        run_task("audio", {"model": TTS, "prompt": args.text, "metadata": metadata}, {}, args)
    elif args.command == "scene":
        reference_paths = [args.image]
        if args.background:
            reference_paths.append(args.background)
        if any(path.resolve() in {args.out.resolve(), args.state.resolve()} for path in reference_paths):
            raise ValueError("场景图和状态的输出路径须与参考图路径不同。")
        if not args.prompt.strip() or args.out.suffix.lower() != ".png":
            raise ValueError("请提供场景编辑描述，并使用 .png 输出路径。")
        inputs = {"images": [media_hash(path, IMAGE_TYPES, IMAGE_LIMIT) for path in reference_paths]}
        payload = {"model": SCENE, "prompt": args.prompt, "size": args.ratio,
                   "resolution": args.resolution, "quality": "high", "output_format": "png", "n": 1}
        run_task("image", payload, inputs, args)
    elif args.command == "video":
        if args.out.resolve() in (args.audio.resolve(), args.image.resolve()):
            raise ValueError("媒体输出须与参考图及输入音频使用不同路径。")
        if not args.prompt.strip() or re.search(r"<\s*audio\b", args.prompt, flags=re.I):
            raise ValueError("请提供非空提示词，使用明文台词。此模型不接受 <Audio n> 标签。")
        pictures = re.findall(r"<\s*picture\s+(\d+)\s*>", args.prompt, flags=re.I)
        if any(value != "1" for value in pictures):
            raise ValueError("这个命令只提交一张参考图，可使用 <Picture 1>。")
        inputs = {"image": media_hash(args.image, IMAGE_TYPES, IMAGE_LIMIT),
                  "audio": media_hash(args.audio, {".mp3", ".wav"}, 10 * 1024**2)}
        payload = {"model": VIDEO, "prompt": args.prompt, "seconds": str(args.seconds),
                   "metadata": {"resolution": args.resolution, "ratio": args.ratio}}
        run_task("video", payload, inputs, args)
    else:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.state.parent.mkdir(parents=True, exist_ok=True)
        state = json.loads(args.state.read_text()) if args.state.exists() else {}
        if state.get("task_id", args.task_id) != args.task_id:
            raise ValueError("状态文件关联了另一个任务。")
        model = {"audio": TTS, "image": SCENE, "video": VIDEO}[args.kind]
        if state.get("model", model) != model:
            raise ValueError("状态文件与音频或视频任务类型不匹配。")
        state.update(task_id=args.task_id, model=model)
        atomic_json(args.state, state)
        poll(args.kind, args.task_id, args.out, args.state, state, args.wait)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError) as error:
        sys.exit(clean_error(str(error)))
