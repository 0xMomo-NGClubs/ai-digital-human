#!/usr/bin/env python3
"""Submit, poll, resume and manage ZZAI audio, Seed Audio 1.5, scene, video and transcription tasks."""
import argparse
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import subprocess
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
SEED_AUDIO_MODELS = {
    "doubao": {
        "generate": "doubao-seed-audio-1.5",
        "voiceover": "doubao-seed-audio-1.5-video-voice-over",
        "dubbing": "doubao-seed-audio-1.5-video-dubbing",
        "separation": "doubao-seed-audio-1.5-separation",
    },
    "dola": {
        "generate": "dola-seed-audio-1.5",
        "voiceover": "dola-seed-audio-1.5-video-voice-over",
        "dubbing": "dola-seed-audio-1.5-video-dubbing",
        "separation": "dola-seed-audio-1.5-separation",
    },
}
SPEAKER = "zh_female_vv_uranus_bigtts"
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp"}
SEED_IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".gif", ".heic", ".heif"}
AUDIO_TYPES = {".mp3", ".wav", ".flac"}
SEED_AUDIO_REF_TYPES = {".mp3", ".wav"}
VIDEO_TYPES = {".mp4", ".mov"}
TRANSCRIBE_TYPES = {".mp3", ".wav", ".flac", ".m4a", ".mp4", ".ogg", ".opus", ".aac", ".aiff"}
UPLOAD_LIMIT = 50 * 1024**2
IMAGE_LIMIT = 20 * 1024**2
SEED_IMAGE_LIMIT = 10 * 1024**2
SEED_AUDIO_REF_LIMIT = 15 * 1024**2
SEED_VIDEO_MIN_PIXELS = 407696
SEED_VIDEO_MAX_PIXELS = 2086876
SEED_VIDEO_MIN_SEC = 4.0
SEED_VIDEO_MAX_SEC = 360.0
SEED_AUDIO_REF_MIN_SEC = 2.0
SEED_AUDIO_REF_MAX_SEC = 30.0
SEED_AUDIO_REF_TOTAL_MAX_SEC = 180.0
SEED_SEPARATE_MIN_SEC = 2.0
SEED_SEPARATE_MAX_SEC = 360.0
DUB_LANGUAGES = (
    "zh", "en", "ja", "ko", "de", "fr", "pt-BR", "th", "id", "vi",
    "ms", "fil", "it", "ru", "nl", "pl", "tr", "sv", "es-ES", "es-MX",
    "ar", "pt-PT", "fi", "da", "no", "cs", "hu", "el", "ro", "hi",
)
EXTRA_MIMES = {
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".tiff": "image/tiff",
    ".gif": "image/gif",
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".flac": "audio/flac",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".aac": "audio/aac",
    ".aiff": "audio/aiff",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
    ".srt": "application/x-subrip",
}
SAMPLE_RATES = ("8000", "16000", "22050", "24000", "32000", "44100", "48000")
SEED_SAMPLE_RATES = ("8000", "16000", "24000", "32000", "44100", "48000")


class TransientRequest(RuntimeError):
    pass


class ClientRequestError(RuntimeError):
    pass


class NoApiRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


API_OPENER = build_opener(NoApiRedirect())


def clean_error(detail):
    key = os.environ.get("ZHENZHEN_API_KEY", "").strip()
    if key:
        detail = detail.replace(key, "[redacted]")
    return re.sub(r'https?://[^\s"<>]+', lambda m: SIGNUP if m[0] == SIGNUP else "[url]", detail)[:500]


def key_headers():
    key = os.environ.get("ZHENZHEN_API_KEY", "").strip()
    if not key:
        raise ValueError(f"未检测到 ZHENZHEN_API_KEY。请使用 ZZAI 推广注册链接 {SIGNUP} 注册，创建 API Key 后配置环境变量。")
    return {"Authorization": f"Bearer {key}", "Accept": "application/json"}


def read_response(request, expect_json=True, timeout=120):
    try:
        with API_OPENER.open(request, timeout=timeout) as response:
            raw = response.read()
            if expect_json:
                return json.loads(raw.decode("utf-8"))
            return raw
    except HTTPError as error:
        detail = clean_error(error.read(2048).decode(errors="replace"))
        if error.code in {408, 429} or error.code >= 500:
            error_type = TransientRequest
        else:
            error_type = ClientRequestError
        raise error_type(f"HTTP {error.code}: {detail}") from None
    except (URLError, TimeoutError, OSError, ValueError) as error:
        raise TransientRequest(f"请求或响应异常（{type(error).__name__}）") from None


def api(path, payload=None):
    headers = key_headers()
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return read_response(Request(API + path, data=body, headers=headers), expect_json=True)


def assert_https(url):
    if not isinstance(url, str) or urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
        raise ValueError("ZZAI 素材和结果链接必须为 HTTPS URL。")
    return url


def build_multipart(fields, files):
    boundary = uuid4().hex
    parts = []
    for name, value in fields:
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8"))
    for field_name, path in files:
        suffix = path.suffix.lower()
        mime = EXTRA_MIMES.get(suffix) or mimetypes.guess_type("asset" + suffix)[0] or "application/octet-stream"
        header = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{field_name}"; '
            f'filename="asset{suffix}"\r\nContent-Type: {mime}\r\n\r\n'
        ).encode("utf-8")
        parts.append(header)
        parts.append(path.read_bytes())
        parts.append(b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def upload(path, max_bytes=UPLOAD_LIMIT):
    size = path.stat().st_size
    if not 0 < size <= max_bytes:
        raise ValueError(f"上传文件 {path.name} 大小须介于 1–{max_bytes // (1024**2)}MB（当前 {size / (1024**2):.1f}MB）。")
    body, content_type = build_multipart([], [("file", path)])
    headers = {**key_headers(), "Content-Type": content_type}
    result = read_response(Request(API + "/v1/files/upload", data=body, headers=headers), expect_json=True, timeout=180)
    return assert_https(result.get("url"))


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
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
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def media_hash(path, suffixes, max_bytes):
    if not path.is_file():
        raise ValueError(f"找不到素材文件：{path}")
    if path.suffix.lower() not in suffixes:
        raise ValueError(f"不支持的素材格式：{path.suffix}（支持：{'/'.join(sorted(suffixes))}）")
    if not 0 < path.stat().st_size <= max_bytes:
        raise ValueError(f"素材 {path.name} 大小须介于 1–{max_bytes} 字节。")
    return file_sha256(path)


def ffprobe_json(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        text=True,
    )
    return json.loads(out)


def probe_duration(path):
    meta = ffprobe_json(path)
    fmt_dur = (meta.get("format") or {}).get("duration")
    if fmt_dur is not None:
        return float(fmt_dur)
    for stream in meta.get("streams", []):
        if stream.get("duration") is not None:
            return float(stream["duration"])
    raise ValueError(f"无法读取媒体时长：{path.name}")


def parse_fps(value):
    if not value or value == "0/0":
        return 0.0
    if "/" in str(value):
        num, den = str(value).split("/", 1)
        den_f = float(den)
        return float(num) / den_f if den_f > 0 else 0.0
    return float(value)


def probe_video_meta(path):
    meta = ffprobe_json(path)
    vstream = next((s for s in meta.get("streams", []) if s.get("codec_type") == "video"), None)
    if not vstream:
        raise ValueError(f"视频文件缺少视频轨：{path.name}")
    w, h = int(vstream["width"]), int(vstream["height"])
    fps = parse_fps(vstream.get("avg_frame_rate")) or parse_fps(vstream.get("r_frame_rate")) or 30.0
    dur = float(vstream.get("duration") or (meta.get("format") or {}).get("duration") or 0.0)
    return w, h, fps, dur


def needs_seed_video_proxy(path, force_proxy=False):
    """Validate Seed Audio 1.5 video limits and return (need_proxy, reason)."""
    w, h, fps, dur = probe_video_meta(path)
    if dur < SEED_VIDEO_MIN_SEC - 0.05 or dur > SEED_VIDEO_MAX_SEC + 0.5:
        raise ValueError(
            f"Seed Audio 1.5 视频时长须在 {int(SEED_VIDEO_MIN_SEC)} 秒–{int(SEED_VIDEO_MAX_SEC)} 秒之间"
            f"（当前 {path.name} 为 {dur:.1f} 秒）。"
        )
    if force_proxy:
        return True, "用户指定 --proxy"
    size = path.stat().st_size
    if size > UPLOAD_LIMIT:
        return True, f"体积 {size / (1024**2):.1f}MB > 50MB"
    pixels = w * h
    if pixels > SEED_VIDEO_MAX_PIXELS:
        return True, f"分辨率 {w}x{h}（{pixels} px）超过 Seed Audio 1.5 上限 {SEED_VIDEO_MAX_PIXELS} px（含 H3 1088p / 4K）"
    if pixels < SEED_VIDEO_MIN_PIXELS:
        return True, f"分辨率 {w}x{h} 低于下限 {SEED_VIDEO_MIN_PIXELS} px"
    aspect = w / h if h else 0.0
    if not 0.4 <= aspect <= 2.5:
        raise ValueError(f"视频宽高比须在 0.4–2.5 之间（当前 {w}x{h} = {aspect:.2f}）。")
    if not 12.0 <= fps <= 60.0:
        return True, f"帧率 {fps:.1f} fps 超出 12–60 fps"
    return False, ""


def validate_seed_ref_audios(paths):
    if len(paths) > 6:
        raise ValueError("参考音频最多 6 条。")
    hashes = []
    total_dur = 0.0
    for p in paths:
        hashes.append(media_hash(p, SEED_AUDIO_REF_TYPES, SEED_AUDIO_REF_LIMIT))
        dur = probe_duration(p)
        if dur < SEED_AUDIO_REF_MIN_SEC - 0.1 or dur > SEED_AUDIO_REF_MAX_SEC + 0.5:
            raise ValueError(f"参考音频 {p.name} 时长须在 2–30 秒之间（当前 {dur:.1f} 秒）。")
        total_dur += dur
    if total_dur > SEED_AUDIO_REF_TOTAL_MAX_SEC + 0.5:
        raise ValueError(f"参考音频总时长不得超过 180 秒（当前 {total_dur:.1f} 秒）。")
    return hashes


def make_video_proxy(source, target):
    """Transcode video to a ZZAI-compliant 720p H.264/AAC MP4 strictly below 50MB with matched A/V duration."""
    target.parent.mkdir(parents=True, exist_ok=True)
    meta = ffprobe_json(source)
    vstream = next((s for s in meta.get("streams", []) if s.get("codec_type") == "video"), None)
    if not vstream:
        raise ValueError(f"视频文件缺少视频轨：{source.name}")
    has_audio = any(s.get("codec_type") == "audio" for s in meta.get("streams", []))
    w, h = int(vstream["width"]), int(vstream["height"])
    dur = float(vstream.get("duration") or (meta.get("format") or {}).get("duration") or 0.0)
    portrait = h > w
    scale = "720:-2" if portrait else "-2:720"
    audio_kbps = 96 if dur > 210 else 128
    # Keep total file comfortably under 44MB even for 6-minute videos
    target_total_kbps = int((44 * 1024 * 8) / max(dur, 4.0))
    max_v_kbps = max(350, min(2200, target_total_kbps - audio_kbps - 48))
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin",
        "-i", str(source),
        "-vf", f"scale={scale}:flags=lanczos",
        "-r", "30",
        "-c:v", "libx264", "-crf", "24", "-maxrate", f"{max_v_kbps}k", "-bufsize", f"{max_v_kbps * 2}k",
        "-preset", "fast", "-pix_fmt", "yuv420p",
    ]
    if has_audio:
        cmd += ["-af", "apad", "-c:a", "aac", "-b:a", f"{audio_kbps}k", "-ac", "2", "-ar", "44100", "-shortest"]
    else:
        cmd += ["-an"]
    cmd += ["-movflags", "+faststart", str(target)]
    subprocess.run(cmd, check=True)
    return target


def make_audio_proxy_mp3(source, target):
    """Transcode >50MB audio (e.g. 6-minute 44.1kHz WAV) to compliant high-bitrate MP3 <45MB."""
    target.parent.mkdir(parents=True, exist_ok=True)
    dur = probe_duration(source)
    max_kbps = int((44 * 1024 * 8) / max(dur, 2.0))
    bitrate = 320 if max_kbps >= 320 else (256 if max_kbps >= 256 else (192 if max_kbps >= 192 else 128))
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin",
            "-i", str(source),
            "-c:a", "libmp3lame", "-b:a", f"{bitrate}k", "-ar", "44100",
            str(target),
        ],
        check=True,
    )
    return target


def resolve_prompt(prompt_arg, prompt_file_arg, max_len=5000, label="prompt"):
    if prompt_arg and prompt_file_arg:
        raise ValueError("不能同时传 --prompt 与 --prompt-file，请二选一。")
    if prompt_file_arg is not None:
        if not prompt_file_arg.is_file():
            raise ValueError(f"找不到提示词文件：{prompt_file_arg}")
        text = prompt_file_arg.read_text(encoding="utf-8").strip()
    else:
        text = (prompt_arg or "").strip()
    if not 1 <= len(text) <= max_len:
        raise ValueError(f"{label} 须在 1–{max_len} 字符之间（当前 {len(text)} 字符）。")
    return text


def download_audio_converted(url, dest_path):
    """Download an audio URL, converting format via FFmpeg if dest_path suffix differs from remote URL."""
    remote_ext = url_suffix(url, "")
    dest_ext = dest_path.suffix.lower()
    if not remote_ext or remote_ext == dest_ext or dest_ext not in {".wav", ".mp3", ".flac", ".ogg", ".opus", ".m4a"}:
        return download(url, dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    raw_tmp = dest_path.with_name(dest_path.stem + f".{uuid4().hex}.raw{remote_ext}")
    conv_tmp = dest_path.with_name(dest_path.stem + f".{uuid4().hex}.conv{dest_ext}")
    try:
        download(url, raw_tmp)
        codec = ["-c:a", "pcm_s16le"] if dest_ext == ".wav" else (
            ["-c:a", "libmp3lame", "-q:a", "2"] if dest_ext == ".mp3" else []
        )
        subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin",
             "-i", str(raw_tmp), *codec, str(conv_tmp)],
            check=True,
        )
        digest = file_sha256(conv_tmp)
        try:
            os.link(conv_tmp, dest_path)
        except FileExistsError:
            if not dest_path.is_file() or file_sha256(dest_path) != digest:
                raise RuntimeError("音频输出路径已有不同内容，请更换 --audio-out 路径。") from None
        return digest
    finally:
        raw_tmp.unlink(missing_ok=True)
        conv_tmp.unlink(missing_ok=True)


def download(url, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f".{uuid4().hex}.part")
    try:
        request = Request(assert_https(url), headers={"User-Agent": "Mozilla/5.0", "Range": "bytes=0-"})
        with urlopen(request, timeout=180) as response, temp.open("xb") as stream:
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


def sanitize_slug(value, fallback="track"):
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(value or "")).strip("-").lower()
    return slug[:32] or fallback


def url_suffix(url, default=".wav"):
    path = urlsplit(url).path
    ext = Path(path).suffix.lower()
    return ext if ext in {".wav", ".mp3", ".ogg", ".opus", ".pcm", ".mp4", ".mov", ".png", ".jpg", ".jpeg", ".webp"} else default


def extract_content(data):
    nested = data.get("data")
    if isinstance(nested, dict) and isinstance(nested.get("content"), dict):
        return nested["content"]
    if isinstance(data.get("content"), dict):
        return data["content"]
    return {}


def save_task_outputs(data, state, state_path):
    content = extract_content(data)
    mode = state.get("output_mode", "single")
    if mode == "stems":
        out_dir = Path(state["out_dir"])
        out_dir.mkdir(parents=True, exist_ok=True)
        stems_raw = content.get("stems")
        urls_raw = content.get("audio_urls")
        items = []
        if isinstance(stems_raw, list) and stems_raw:
            for idx, stem in enumerate(stems_raw, 1):
                if isinstance(stem, dict) and stem.get("audio_url"):
                    items.append({
                        "index": idx,
                        "audio_url": stem["audio_url"],
                        "role": stem.get("role") or f"stem-{idx}",
                        "label": stem.get("label") or "",
                    })
        elif isinstance(urls_raw, list) and urls_raw:
            for idx, url in enumerate(urls_raw, 1):
                items.append({"index": idx, "audio_url": url, "role": f"stem-{idx}", "label": ""})
        elif data.get("result_url"):
            items.append({"index": 1, "audio_url": data["result_url"], "role": "stem-1", "label": ""})
        if not items:
            raise RuntimeError("分轨任务成功，但响应中未找到任何音轨链接。")
        manifest = []
        default_ext = "." + state.get("format", "wav")
        for item in items:
            ext = url_suffix(item["audio_url"], default_ext)
            slug = sanitize_slug(item["role"], f"stem-{item['index']}")
            dest = out_dir / f"stem-{item['index']:02d}-{slug}{ext}"
            digest = download(item["audio_url"], dest)
            manifest.append({
                "index": item["index"],
                "role": item["role"],
                "label": item["label"],
                "file": dest.name,
                "path": str(dest),
                "sha256": digest,
            })
        manifest_path = out_dir / "stems.json"
        atomic_json(manifest_path, {"task_id": state["task_id"], "model": state["model"], "stems": manifest})
        state.update(status="SUCCESS", stems=manifest, manifest=str(manifest_path))
        atomic_json(state_path, state)
        print(manifest_path, flush=True)
        for entry in manifest:
            print(f"  [{entry['role']}] {entry['path']}  {entry['label']}", flush=True)
        return

    out = Path(state["out"])
    url = data.get("result_url") or content.get("audio_url") or content.get("video_url")
    if not url:
        raise RuntimeError("任务已成功，但响应中缺少 result_url。")
    digest = download(url, out)
    state.update(status="SUCCESS", output_sha256=digest)
    if content.get("duration") is not None:
        state["duration"] = content["duration"]

    # Optional dubbed audio track(s) for video-dubbing
    audio_out = state.get("audio_out")
    dub_urls = content.get("audio_urls")
    if audio_out and isinstance(dub_urls, list) and dub_urls:
        audio_path = Path(audio_out)
        audio_digest = download_audio_converted(dub_urls[0], audio_path)
        state["audio_output_sha256"] = audio_digest

    # Optional subtitle metadata if TTS returns it
    subtitles = content.get("subtitles") or data.get("subtitles")
    if state.get("subtitle_out"):
        if subtitles:
            atomic_json(Path(state["subtitle_out"]), subtitles)
            state["has_subtitles"] = True
        else:
            state["has_subtitles"] = False

    atomic_json(state_path, state)
    print(out, flush=True)


def is_already_downloaded(state):
    if state.get("status") != "SUCCESS":
        return False
    if state.get("output_mode") == "stems":
        stems = state.get("stems") or []
        return bool(stems) and all(
            Path(item["path"]).is_file() and file_sha256(Path(item["path"])) == item["sha256"]
            for item in stems
        )
    out = Path(state["out"])
    expected = state.get("output_sha256")
    if not (out.is_file() and out.stat().st_size and expected):
        return False
    if file_sha256(out) != expected:
        raise ValueError("现有文件与已保存的任务结果不符，请使用新的 --out 路径恢复。")
    audio_out = state.get("audio_out")
    if audio_out:
        audio_path = Path(audio_out)
        expected_audio = state.get("audio_output_sha256")
        if not (audio_path.is_file() and audio_path.stat().st_size):
            return False
        if expected_audio and file_sha256(audio_path) != expected_audio:
            raise ValueError("现有翻配音轨与已保存结果不符，请更换 --audio-out 路径恢复。")
    subtitle_out = state.get("subtitle_out")
    if subtitle_out and state.get("has_subtitles") is True:
        if not Path(subtitle_out).is_file():
            return False
    return True


def poll_once(state, state_path):
    kind = state["kind"]
    task_id = state["task_id"]
    response = api(f"/v1/{kind}/generations/{quote(task_id, safe='')}")
    data = response.get("data")
    if not isinstance(data, dict):
        raise RuntimeError("查询响应缺少 data。可使用原任务 ID 恢复查询。")
    status = str(data.get("status", "UNKNOWN")).upper()
    if status in {"FAILURE", "FAILED", "CANCELLED", "CANCELED"}:
        state.update(status=status)
        atomic_json(state_path, state)
        reason = clean_error(str(data.get("fail_reason") or data.get("error") or ""))
        raise RuntimeError(f"任务终止（{task_id}）：{reason}")
    if status == "SUCCESS":
        usage = data.get("usage")
        if isinstance(usage, dict):
            state["usage"] = {f: usage[f] for f in ("amount", "currency") if f in usage}
        if state.get("status") != "SUCCESS":
            state.update(status="READY_TO_DOWNLOAD")
            atomic_json(state_path, state)
        save_task_outputs(data, state, state_path)
        return "SUCCESS"
    return status


def poll(state, state_path, wait):
    print(f"ZZAI {state['kind']} task ({state['model']}): {state['task_id']}", flush=True)
    if is_already_downloaded(state):
        print(state.get("manifest") or state.get("out"), flush=True)
        return
    deadline = time.monotonic() + wait
    previous = None
    while True:
        try:
            status = poll_once(state, state_path)
        except TransientRequest:
            if time.monotonic() >= deadline:
                raise RuntimeError("查询超时。保留任务 ID，使用原命令继续查询。") from None
            time.sleep(10)
            continue
        if status != previous:
            print(status, flush=True)
            previous = status
        if status == "SUCCESS":
            return
        if time.monotonic() >= deadline:
            raise RuntimeError("等待超时。保留任务 ID，重跑原命令或使用 resume / wait 继续查询。")
        time.sleep(5)


def poll_batch(state_paths, wait):
    states = []
    for sp in state_paths:
        if not sp.is_file():
            raise ValueError(f"找不到状态文件：{sp}")
        st = json.loads(sp.read_text(encoding="utf-8"))
        if not st.get("task_id") or not st.get("kind"):
            raise ValueError(f"状态文件缺少 task_id 或 kind：{sp}")
        states.append((sp, st))

    pending = []
    for sp, st in states:
        if is_already_downloaded(st):
            print(f"[DONE] {sp.name} -> {st.get('manifest') or st.get('out')}", flush=True)
        else:
            pending.append([sp, st, None])

    deadline = time.monotonic() + wait
    failures = []
    while pending:
        still = []
        for entry in pending:
            sp, st, prev = entry
            try:
                status = poll_once(st, sp)
            except TransientRequest:
                still.append(entry)
                continue
            except RuntimeError as error:
                print(f"[FAIL] {sp.name}: {error}", flush=True)
                failures.append((sp.name, str(error)))
                continue
            if status != prev:
                print(f"[{sp.name}] {st['task_id']} -> {status}", flush=True)
                entry[2] = status
            if status != "SUCCESS":
                still.append(entry)
        pending = still
        if pending:
            if time.monotonic() >= deadline:
                rem = ", ".join(p[0].name for p in pending)
                raise RuntimeError(f"批量等待超时，未完成任务：{rem}")
            time.sleep(5)
    if failures:
        summary = "; ".join(f"{name}: {msg}" for name, msg in failures)
        raise RuntimeError(f"部分任务失败：{summary}")


def run_task(kind, payload, inputs, state_path, state_extra, upload_fn=None, wait=1200, no_wait=False):
    path = f"/v1/{kind}/generations"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    fingerprint = hashlib.sha256(
        json.dumps([kind, payload, inputs], sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    fd = None
    if not state_path.exists():
        try:
            fd = os.open(state_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
    if fd is not None:
        state = {
            "kind": kind,
            "model": payload["model"],
            "fingerprint": fingerprint,
            "status": "SUBMITTING",
            **state_extra,
        }
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream, indent=2, ensure_ascii=False)
        if upload_fn is not None:
            try:
                upload_fn(payload)
            except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError):
                state_path.unlink(missing_ok=True)
                raise
        try:
            response = api(path, payload)
        except ClientRequestError as error:
            state_path.unlink(missing_ok=True)
            raise RuntimeError(f"请求参数或权限被拒绝，未创建任务：{error}") from None
        except RuntimeError as error:
            raise RuntimeError(f"提交未取得任务 ID，保留状态文件。请先到 ZZAI 控制台核对。{error}") from None
        task_id = response.get("task_id") or response.get("id")
        if not isinstance(task_id, str) or not task_id:
            raise RuntimeError("提交响应缺少任务 ID。请先到 ZZAI 控制台核对。")
        state.update(task_id=task_id, status="QUEUED")
        atomic_json(state_path, state)
    else:
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state.get("fingerprint") != fingerprint:
            raise ValueError("状态文件与本次参数或素材不匹配。新任务使用新的 --state。")
        task_id = state.get("task_id")
        if not task_id:
            raise RuntimeError("此前提交结果未知。先查 ZZAI 控制台，取到任务 ID 后运行 resume。")
        state.setdefault("kind", kind)
        for k, v in state_extra.items():
            state.setdefault(k, v)
    if no_wait:
        print(f"SUBMITTED {state['kind']} ({state['model']}): {state['task_id']} [{state_path}]", flush=True)
        return
    poll(state, state_path, wait)


def run_doctor(as_json=False):
    checks = []
    key_ok = bool(os.environ.get("ZHENZHEN_API_KEY", "").strip())
    checks.append({
        "name": "ZHENZHEN_API_KEY",
        "ok": key_ok,
        "detail": "已配置" if key_ok else f"未配置，请前往 {SIGNUP} 注册获取",
    })
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    checks.append({
        "name": "python3",
        "ok": sys.version_info >= (3, 9),
        "detail": py_ver + ("（推荐 3.11+）" if sys.version_info < (3, 11) else ""),
    })
    for tool in ("ffmpeg", "ffprobe", "node", "npx"):
        binary = shutil.which(tool)
        detail = "未安装"
        ok = False
        if binary:
            try:
                flag = "-version" if tool in ("ffmpeg", "ffprobe") else "--version"
                out = subprocess.check_output([binary, flag], text=True, stderr=subprocess.STDOUT).splitlines()[0]
                detail = out.strip()
                ok = True
                if tool == "node":
                    m = re.search(r"v(\d+)", detail)
                    if m and int(m.group(1)) < 22:
                        ok = False
                        detail += "（HyperFrames 需要 Node 22+）"
            except Exception as exc:
                detail = f"检测失败：{exc}"
        checks.append({"name": tool, "ok": ok, "detail": detail})

    hf_bin = shutil.which("hyperframes")
    checks.append({
        "name": "hyperframes",
        "ok": True,
        "detail": f"全局可用 ({hf_bin})" if hf_bin else "未全局安装，将通过 npx hyperframes 调用",
    })

    all_ok = all(item["ok"] for item in checks)
    if as_json:
        print(json.dumps({"ok": all_ok, "checks": checks}, ensure_ascii=False, indent=2))
    else:
        for item in checks:
            mark = "OK" if item["ok"] else "FAIL"
            print(f"[{mark}] {item['name']}: {item['detail']}")
    if not all_ok:
        sys.exit(1)


def run_transcribe(args):
    media_hash(args.file, TRANSCRIBE_TYPES, UPLOAD_LIMIT)
    fields = [("model", "whisper-1"), ("response_format", args.format)]
    if args.language:
        fields.append(("language", args.language))
    if args.prompt:
        fields.append(("prompt", args.prompt))
    body, content_type = build_multipart(fields, [("file", args.file)])
    headers = {**key_headers(), "Content-Type": content_type}
    raw = None
    last_err = None
    for attempt in range(3):
        try:
            raw = read_response(
                Request(API + "/v1/audio/transcriptions", data=body, headers=headers),
                expect_json=False,
                timeout=180,
            )
            break
        except TransientRequest as error:
            last_err = error
            if attempt < 2:
                time.sleep(3 * (attempt + 1))
    if raw is None:
        raise last_err or RuntimeError("转写请求失败。")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.format in ("json", "verbose_json"):
        parsed = json.loads(raw.decode("utf-8"))
        atomic_json(args.out, parsed)
    else:
        args.out.write_bytes(raw)
    print(args.out)


def load_transcript_cues(path):
    """Load Whisper verbose_json or .srt transcript cues as [{start, end, text}]."""
    if not path.is_file():
        raise ValueError(f"找不到转写字幕文件：{path}")
    if path.suffix.lower() == ".srt":
        cues = []
        blocks = re.split(r"\r?\n\r?\n+", path.read_text(encoding="utf-8").strip())
        for block in blocks:
            lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
            if len(lines) < 2:
                continue
            t_idx = 1 if "-->" in lines[1] else (0 if "-->" in lines[0] else -1)
            if t_idx < 0:
                continue
            s_raw, e_raw = lines[t_idx].split("-->", 1)
            m1 = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)", s_raw.strip())
            m2 = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)", e_raw.strip())
            if not m1 or not m2:
                continue
            start = int(m1[1]) * 3600 + int(m1[2]) * 60 + int(m1[3]) + int(m1[4].ljust(3, "0")[:3]) / 1000.0
            end = int(m2[1]) * 3600 + int(m2[2]) * 60 + int(m2[3]) + int(m2[4].ljust(3, "0")[:3]) / 1000.0
            text = " ".join(lines[t_idx + 1:]).strip()
            if text:
                cues.append({"start": start, "end": end, "text": text})
        return cues
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and isinstance(raw.get("segments"), list):
        raw = raw["segments"]
    return [
        {"start": float(item["start"]), "end": float(item["end"]), "text": str(item["text"]).strip()}
        for item in raw
        if str(item.get("text", "")).strip()
    ]


def run_split_audio(args):
    if not args.audio.is_file():
        raise ValueError(f"找不到音频文件：{args.audio}")
    if args.min_sec <= 0 or args.max_sec <= args.min_sec:
        raise ValueError("请确保 0 < --min-sec < --max-sec。")
    meta = ffprobe_json(args.audio)
    total = float(meta["format"]["duration"])
    proc = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostdin", "-i", str(args.audio),
            "-af", f"silencedetect=noise={args.noise_db}dB:d={args.silence_sec}",
            "-f", "null", "-",
        ],
        capture_output=True, text=True, check=True,
    )
    silences = []
    cur_start = None
    for line in proc.stderr.splitlines():
        m_start = re.search(r"silence_start:\s*([0-9.]+)", line)
        m_end = re.search(r"silence_end:\s*([0-9.]+)", line)
        if m_start:
            cur_start = float(m_start.group(1))
        elif m_end and cur_start is not None:
            end_t = float(m_end.group(1))
            silences.append((cur_start, end_t, (cur_start + end_t) / 2.0))
            cur_start = None

    cuts = [0.0]
    cursor = 0.0
    while total - cursor > args.max_sec:
        candidates = [
            mid for _, _, mid in silences
            if cursor + args.min_sec <= mid <= cursor + args.max_sec
        ]
        if candidates:
            target = cursor + (args.min_sec + args.max_sec) * 0.55
            cut = min(candidates, key=lambda t: abs(t - target))
        else:
            cut = cursor + args.max_sec
        cuts.append(cut)
        cursor = cut
    if total - cuts[-1] < args.min_sec and len(cuts) > 1:
        # Try merging if combined <= max_sec; otherwise rebalance the last two segments evenly
        if total - cuts[-2] <= args.max_sec:
            cuts.pop()
        else:
            prev_cut = cuts[-2]
            low = max(prev_cut + args.min_sec, total - args.max_sec)
            high = min(prev_cut + args.max_sec, total - args.min_sec)
            if low <= high:
                mid_target = (prev_cut + total) / 2.0
                rebal = [mid for _, _, mid in silences if low <= mid <= high]
                cuts[-1] = min(rebal, key=lambda t: abs(t - mid_target)) if rebal else mid_target
    cuts.append(total)

    transcript_cues = load_transcript_cues(args.transcript) if args.transcript else []

    args.out_dir.mkdir(parents=True, exist_ok=True)
    ext = "." + args.format
    chunks = []
    for idx, (start, end) in enumerate(zip(cuts, cuts[1:]), 1):
        out_file = args.out_dir / f"clip-{idx:02d}{ext}"
        codec = ["-c:a", "pcm_s16le"] if args.format == "wav" else ["-c:a", "libmp3lame", "-q:a", "2"]
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-nostdin",
                "-i", str(args.audio), "-ss", f"{start:.4f}", "-to", f"{end:.4f}",
                *codec, str(out_file),
            ],
            check=True,
        )
        chunk_entry = {
            "index": idx,
            "start": round(start, 4),
            "end": round(end, 4),
            "duration": round(end - start, 4),
            "recommended_h3_seconds": max(3, min(15, int((end - start) + 0.999))),
            "file": out_file.name,
            "path": str(out_file),
        }
        if transcript_cues:
            matched = [
                cue["text"] for cue in transcript_cues
                if ((cue["start"] + cue["end"]) / 2.0) >= start - 0.05
                and ((cue["start"] + cue["end"]) / 2.0) < end + 0.05
            ]
            chunk_entry["text"] = " ".join(matched).strip()
        chunks.append(chunk_entry)
    manifest = args.out_dir / "chunks.json"
    atomic_json(manifest, {"source": str(args.audio), "total_duration": round(total, 4), "chunks": chunks})
    print(manifest)
    for item in chunks:
        text_preview = f"  | {item['text'][:40]}" if item.get("text") else ""
        print(
            f"  clip-{item['index']:02d}: {item['start']:.2f}s - {item['end']:.2f}s "
            f"({item['duration']:.2f}s, H3={item['recommended_h3_seconds']}s) -> {item['path']}{text_preview}"
        )


def add_common_task_args(parser, multi_out=False):
    if multi_out:
        parser.add_argument("--out-dir", type=Path, required=True, help="分轨输出目录")
    else:
        parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--wait", type=int, default=1200)
    parser.add_argument("--no-wait", action="store_true", help="仅提交任务并写状态文件，后续用 wait 并发轮询")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    doc = commands.add_parser("doctor", help="检测 API Key、Python、FFmpeg、Node.js 和 HyperFrames 环境")
    doc.add_argument("--json", action="store_true")

    voices = commands.add_parser("voices", help="离线查找豆包 TTS 2.0 预设音色")
    voices.add_argument("--gender", choices=["female", "male"])
    voices.add_argument("--language", help="主用语种，如 zh-cn、en、ja")
    voices.add_argument("--query", help="搜索音色名、用途或 ID")
    voices.add_argument("--json", action="store_true")

    tts = commands.add_parser("tts", help="使用 doubao-seed-tts-2.0 合成干声配音")
    tts.add_argument("--text", required=True)
    tts.add_argument("--speaker", default=SPEAKER)
    tts.add_argument("--rate", type=int, default=-10)
    tts.add_argument("--loudness", type=int, default=0)
    tts.add_argument("--pitch", type=int, default=0)
    tts.add_argument("--format", choices=["mp3", "wav", "pcm", "ogg_opus"], default="mp3")
    tts.add_argument("--sample-rate", choices=SAMPLE_RATES, default="24000")
    tts.add_argument("--silence-ms", type=int, default=0)
    tts.add_argument("--instruction")
    tts.add_argument("--language")
    tts.add_argument("--dialect", choices=["dongbei", "shaanxi", "sichuan"], help="方言（仅 Vivi 音色支持）")
    tts.add_argument("--disable-markdown-filter", action="store_true", help="开启 Markdown 过滤，朗读前去除 ** 等符号")
    tts.add_argument("--section-id", help="多轮会话 ID，连续段复用可保持连贯")
    tts.add_argument("--enable-subtitle", action="store_true")
    tts.add_argument("--subtitle-out", type=Path)
    add_common_task_args(tts)

    seed = commands.add_parser("seed-audio", help="使用 Seed Audio 1.5 生成最长 6 分钟全场景音频（人声/音效/BGM/零样本克隆/看图生声）")
    seed.add_argument("--prompt", help="剧本与声景提示词，支持 [start:end] 时间戳与 @Audio1..6 引用（≤5000字）")
    seed.add_argument("--prompt-file", type=Path, help="从 UTF-8 文本文件读取提示词（适合长剧本或 Cue 表）")
    seed.add_argument("--audio", dest="audios", action="append", type=Path, help="参考音频（最多 6 条 wav/mp3，单条 2–30 秒，总计 ≤180 秒）")
    seed.add_argument("--image", type=Path, help="参考图（1 张 ≤10MB，看图生声，与 --audio 二选一）")
    seed.add_argument("--format", choices=["wav", "mp3", "pcm", "ogg_opus"], default="wav")
    seed.add_argument("--sample-rate", choices=SEED_SAMPLE_RATES, default="44100")
    seed.add_argument("--rate", type=int, default=0)
    seed.add_argument("--loudness", type=int, default=0)
    seed.add_argument("--pitch", type=int, default=0)
    seed.add_argument("--edition", choices=["doubao", "dola"], default="doubao")
    add_common_task_args(seed)

    vo = commands.add_parser("voiceover", help="使用 Seed Audio 1.5 按参考视频画面和节奏生成配音与声景")
    vo.add_argument("--video", type=Path, required=True, help="参考视频（mp4/mov，4秒–6分钟；超像素/体积时自动压 720p 代理）")
    vo.add_argument("--prompt", help="必须包含完整台词，可结合音效/BGM描述（≤5000字）")
    vo.add_argument("--prompt-file", type=Path, help="从 UTF-8 文本文件读取完整台词与声景提示词")
    vo.add_argument("--audio", dest="audios", action="append", type=Path, help="可选最多 6 条音色参考音频")
    vo.add_argument("--format", choices=["wav", "mp3", "pcm", "ogg_opus"], default="wav")
    vo.add_argument("--sample-rate", choices=SEED_SAMPLE_RATES, default="44100")
    vo.add_argument("--rate", type=int, default=0)
    vo.add_argument("--loudness", type=int, default=0)
    vo.add_argument("--pitch", type=int, default=0)
    vo.add_argument("--proxy", action="store_true", help="强制压缩为 720p <50MB 代理视频后再上传")
    vo.add_argument("--edition", choices=["doubao", "dola"], default="doubao")
    add_common_task_args(vo)

    sep = commands.add_parser("separate", help="使用 Seed Audio 1.5 将混合音频拆分为最多 6 条独立音轨（按源时长×音轨数计费）")
    sep.add_argument("--audio", type=Path, required=True, help="待分轨的混合音频（wav/mp3，2秒–6分钟；>50MB 时自动转高码率 MP3 上传）")
    sep.add_argument("--prompt", help="描述要分出的音轨，如人声、音效、背景音乐（建议只拆需要的 2–3 轨控费）")
    sep.add_argument("--prompt-file", type=Path, help="从 UTF-8 文本文件读取分轨提示词")
    sep.add_argument("--format", choices=["wav", "mp3"], default="wav")
    sep.add_argument("--sample-rate", choices=SEED_SAMPLE_RATES, default="44100")
    sep.add_argument("--edition", choices=["doubao", "dola"], default="doubao")
    add_common_task_args(sep, multi_out=True)

    dub = commands.add_parser("dub", help="使用 Seed Audio 1.5 将中/英文视频翻配为 30 种目标语言（保留声纹与环境声）")
    dub.add_argument("--video", type=Path, required=True, help="带清晰人声的源视频（mp4/mov；超像素/体积时自动压 720p 代理）")
    dub.add_argument("--target-language", required=True, choices=DUB_LANGUAGES)
    dub.add_argument("--dialogue-enhancement", choices=["off", "low", "medium", "high"], default="off")
    dub.add_argument("--subtitle", type=Path, help="可选目标语言 .srt 字幕文件")
    dub.add_argument("--audio-out", type=Path, help="同时下载翻配音轨到此路径（后缀不同时自动转码匹配）")
    dub.add_argument("--proxy", action="store_true", help="强制压缩为 720p <50MB 代理视频后再上传")
    dub.add_argument("--edition", choices=["doubao", "dola"], default="doubao")
    add_common_task_args(dub)

    tr = commands.add_parser("transcribe", help="使用 ZZAI whisper-1 同步转写音频/视频为字幕或时间戳 JSON")
    tr.add_argument("--file", type=Path, required=True)
    tr.add_argument("--format", choices=["verbose_json", "srt", "vtt", "json", "text"], default="verbose_json")
    tr.add_argument("--language", help="可选语种代码，如 zh、en")
    tr.add_argument("--prompt", help="可选提示词（专业术语/人名校准）")
    tr.add_argument("--out", type=Path, required=True)

    sp = commands.add_parser("split-audio", help="本地按静音区间把长音频切分为 3–15 秒片段供 H3 使用（支持关联转写台词）")
    sp.add_argument("--audio", type=Path, required=True)
    sp.add_argument("--out-dir", type=Path, required=True)
    sp.add_argument("--transcript", type=Path, help="可选 Whisper verbose_json 或 .srt，自动把对应台词写入 chunks.json")
    sp.add_argument("--min-sec", type=float, default=3.5)
    sp.add_argument("--max-sec", type=float, default=13.5)
    sp.add_argument("--noise-db", type=float, default=-35.0)
    sp.add_argument("--silence-sec", type=float, default=0.25)
    sp.add_argument("--format", choices=["wav", "mp3"], default="mp3")

    scene = commands.add_parser("scene", help="生成或编辑带环境的主持人口播参考图")
    scene.add_argument("--portrait", dest="image", type=Path, help="可选主持人参考图；省略时直接文生图")
    scene.add_argument("--background", type=Path, help="可选的室内或外景参考图")
    scene.add_argument("--prompt", required=True, help="描述人物、环境、光线和机位")
    scene.add_argument("--ratio", choices=["16:9", "9:16"], default="16:9")
    scene.add_argument("--resolution", choices=["1k", "2k", "4k"], default="2k")
    add_common_task_args(scene)

    video = commands.add_parser("video", help="使用 minimax-h3-comfyui-max 生成口播人物视频片段")
    video.add_argument("--image", type=Path, required=True)
    video.add_argument("--audio", type=Path, required=True)
    video.add_argument("--prompt", required=True)
    video.add_argument("--seconds", type=int, choices=range(3, 16), required=True)
    video.add_argument("--ratio", choices=["16:9", "9:16"], default="16:9")
    video.add_argument("--resolution", choices=["480p", "608p", "768p", "896p", "1088p", "1280p", "1440p"], default="1088p")
    add_common_task_args(video)

    wait_cmd = commands.add_parser("wait", help="并发轮询并下载多个 --no-wait 提交的任务状态文件")
    wait_cmd.add_argument("states", nargs="+", type=Path)
    wait_cmd.add_argument("--wait", type=int, default=1800)

    resume = commands.add_parser("resume", help="按任务 ID 恢复轮询和下载（支持全部音频/分轨/图片/视频模型）")
    resume.add_argument("kind", choices=["audio", "image", "video"])
    resume.add_argument("task_id")
    resume.add_argument("--model", help="可选模型名，不传时沿用状态文件记录")
    resume.add_argument("--out", type=Path)
    resume.add_argument("--out-dir", type=Path, help="恢复分轨任务时使用")
    resume.add_argument("--audio-out", type=Path)
    resume.add_argument("--state", type=Path, required=True)
    resume.add_argument("--wait", type=int, default=1200)

    args = parser.parse_args()

    if args.command == "doctor":
        run_doctor(as_json=args.json)
        return

    if args.command == "split-audio":
        run_split_audio(args)
        return

    if args.command == "voices":
        path = Path(__file__).resolve().parent.parent / "references" / "doubao-voices.json"
        catalog = json.loads(path.read_text(encoding="utf-8"))
        language = (args.language or "").lower()
        query = (args.query or "").strip().casefold()
        matches = [
            v for v in catalog
            if (not args.gender or v["gender"] == args.gender)
            and (not language or v["language"] == language or v["language"].startswith(language + "-"))
            and any(query in v[f].casefold() for f in ("name", "speaker", "use"))
        ]
        if args.json:
            print(json.dumps(matches, ensure_ascii=False, indent=2))
        else:
            labels = {"tested_on_zzai": "ZZAI 已实测", "zzai_doc_example": "ZZAI 文档示例"}
            for v in matches:
                status = labels.get(v.get("zzai_status"), "火山官方预设")
                print(*(v[k] for k in ("name", "gender", "language", "speaker", "use")), status, sep="\t")
            if not matches:
                print("没有匹配的内置音色。可调整筛选条件或查看火山官方音色表。")
        return

    key_headers()

    if args.command == "transcribe":
        run_transcribe(args)
        return

    if args.command == "wait":
        poll_batch(args.states, args.wait)
        return

    if args.command == "resume":
        args.state.parent.mkdir(parents=True, exist_ok=True)
        state = json.loads(args.state.read_text(encoding="utf-8")) if args.state.exists() else {}
        if state.get("task_id", args.task_id) != args.task_id:
            raise ValueError("状态文件关联了另一个任务。")
        default_model = {"audio": TTS, "image": SCENE, "video": VIDEO}[args.kind]
        model = args.model or state.get("model") or default_model
        state.update(kind=args.kind, task_id=args.task_id, model=model)
        if args.out_dir:
            state.update(output_mode="stems", out_dir=str(args.out_dir))
        elif args.out:
            state.update(output_mode="single", out=str(args.out))
        if args.audio_out:
            state["audio_out"] = str(args.audio_out)
        if state.get("output_mode", "single") == "single" and not state.get("out"):
            raise ValueError("请提供 --out（分轨任务请提供 --out-dir）。")
        atomic_json(args.state, state)
        poll(state, args.state, args.wait)
        return

    # Common single-output collision guards
    if hasattr(args, "out") and args.out is not None:
        if args.out.resolve() == args.state.resolve():
            raise ValueError("媒体输出和任务状态须使用不同路径。")
        if args.out.exists() and not args.state.exists():
            raise ValueError("媒体输出已存在，请使用新的 --out 路径。")

    if args.command == "tts":
        if not 1 <= len(args.text.strip()) <= 10000:
            raise ValueError("TTS 文本长度须在 1–10000 字符之间。")
        if not -50 <= args.rate <= 100 or not -50 <= args.loudness <= 100 or not -12 <= args.pitch <= 12:
            raise ValueError("请检查 speech_rate (-50..100)、loudness (-50..100)、pitch (-12..12)。")
        enable_sub = bool(args.enable_subtitle or args.subtitle_out)
        metadata = {
            "speaker": args.speaker,
            "format": args.format,
            "sample_rate": args.sample_rate,
            "speech_rate": args.rate,
            "loudness_rate": args.loudness,
            "pitch": args.pitch,
            "enable_subtitle": enable_sub,
        }
        if args.silence_ms:
            metadata["silence_duration"] = args.silence_ms
        if args.instruction:
            if len(args.instruction) > 500:
                raise ValueError("语音指令最长 500 字符。")
            metadata["context_texts"] = args.instruction
        if args.language:
            metadata["explicit_language"] = args.language
        if args.dialect:
            metadata["explicit_dialect"] = args.dialect
        if args.disable_markdown_filter:
            metadata["disable_markdown_filter"] = True
        if args.section_id:
            metadata["section_id"] = args.section_id
        extra = {"output_mode": "single", "out": str(args.out)}
        if args.subtitle_out:
            extra["subtitle_out"] = str(args.subtitle_out)
        run_task("audio", {"model": TTS, "prompt": args.text, "metadata": metadata}, {}, args.state, extra, wait=args.wait, no_wait=args.no_wait)

    elif args.command == "seed-audio":
        prompt = resolve_prompt(args.prompt, args.prompt_file, max_len=5000, label="Seed Audio 1.5 prompt")
        if args.image and args.audios:
            raise ValueError("Seed Audio 1.5 的参考图与参考音频不能同时使用。")
        if not -50 <= args.rate <= 100 or not -50 <= args.loudness <= 100 or not -12 <= args.pitch <= 12:
            raise ValueError("请检查 speech_rate (-50..100)、loudness (-50..100)、pitch (-12..12)。")
        inputs = {}
        if args.image:
            inputs["image"] = media_hash(args.image, SEED_IMAGE_TYPES, SEED_IMAGE_LIMIT)
        if args.audios:
            inputs["audios"] = validate_seed_ref_audios(args.audios)
        sample_rate = "48000" if args.format == "ogg_opus" else args.sample_rate
        metadata = {
            "format": args.format,
            "sample_rate": sample_rate,
            "speech_rate": args.rate,
            "loudness_rate": args.loudness,
            "pitch_rate": args.pitch,
        }
        payload = {"model": SEED_AUDIO_MODELS[args.edition]["generate"], "prompt": prompt, "metadata": metadata}

        def do_upload(p):
            if args.image:
                p["images"] = [upload(args.image, SEED_IMAGE_LIMIT)]
            if args.audios:
                p["metadata"]["audio_urls"] = [upload(a, SEED_AUDIO_REF_LIMIT) for a in args.audios]

        run_task("audio", payload, inputs, args.state, {"output_mode": "single", "out": str(args.out)},
                 upload_fn=do_upload, wait=args.wait, no_wait=args.no_wait)

    elif args.command == "voiceover":
        prompt = resolve_prompt(args.prompt, args.prompt_file, max_len=5000, label="voiceover prompt")
        if not -50 <= args.rate <= 100 or not -50 <= args.loudness <= 100 or not -12 <= args.pitch <= 12:
            raise ValueError("请检查 speech_rate (-50..100)、loudness (-50..100)、pitch (-12..12)。")
        video_path = args.video
        if not video_path.is_file() or video_path.suffix.lower() not in VIDEO_TYPES:
            raise ValueError("参考视频须为存在的 mp4 或 mov 文件。")
        use_proxy, proxy_reason = needs_seed_video_proxy(video_path, force_proxy=args.proxy)
        inputs = {"video": file_sha256(video_path), "proxy": bool(use_proxy)}
        if args.audios:
            inputs["audios"] = validate_seed_ref_audios(args.audios)
        sample_rate = "48000" if args.format == "ogg_opus" else args.sample_rate
        metadata = {
            "format": args.format,
            "sample_rate": sample_rate,
            "speech_rate": args.rate,
            "loudness_rate": args.loudness,
            "pitch_rate": args.pitch,
        }
        payload = {"model": SEED_AUDIO_MODELS[args.edition]["voiceover"], "prompt": prompt, "metadata": metadata}

        def do_upload(p):
            src = video_path
            tmp_proxy = None
            if use_proxy:
                print(f"[auto-proxy] {proxy_reason}，自动转码为 720p 代理视频上传...", flush=True)
                tmp_proxy = args.state.with_name(args.state.stem + ".proxy.mp4")
                make_video_proxy(src, tmp_proxy)
                src = tmp_proxy
            try:
                p["metadata"]["video_url"] = upload(src, UPLOAD_LIMIT)
            finally:
                if tmp_proxy:
                    tmp_proxy.unlink(missing_ok=True)
            if args.audios:
                p["metadata"]["audio_urls"] = [upload(a, SEED_AUDIO_REF_LIMIT) for a in args.audios]

        run_task("audio", payload, inputs, args.state, {"output_mode": "single", "out": str(args.out)},
                 upload_fn=do_upload, wait=args.wait, no_wait=args.no_wait)

    elif args.command == "separate":
        prompt = resolve_prompt(args.prompt, args.prompt_file, max_len=5000, label="separate prompt")
        if not args.audio.is_file() or args.audio.suffix.lower() not in SEED_AUDIO_REF_TYPES:
            raise ValueError("待分轨音频须为存在的 wav 或 mp3 文件。")
        sep_dur = probe_duration(args.audio)
        if sep_dur < SEED_SEPARATE_MIN_SEC - 0.1 or sep_dur > SEED_SEPARATE_MAX_SEC + 0.5:
            raise ValueError(f"待分轨音频时长须在 2 秒–6 分钟之间（当前 {sep_dur:.1f} 秒）。")
        need_audio_proxy = args.audio.stat().st_size > UPLOAD_LIMIT
        inputs = {"audio": file_sha256(args.audio), "audio_proxy": need_audio_proxy}
        metadata = {"format": args.format, "sample_rate": args.sample_rate}
        payload = {"model": SEED_AUDIO_MODELS[args.edition]["separation"], "prompt": prompt, "metadata": metadata}

        def do_upload(p):
            src = args.audio
            tmp_proxy = None
            if need_audio_proxy:
                print(
                    f"[auto-proxy] {src.name} 为 {src.stat().st_size / (1024**2):.1f}MB (>50MB)，"
                    "自动转为高码率 MP3 上传...",
                    flush=True,
                )
                tmp_proxy = args.state.with_name(args.state.stem + ".proxy.mp3")
                make_audio_proxy_mp3(src, tmp_proxy)
                src = tmp_proxy
            try:
                p["metadata"]["audio_urls"] = [upload(src, UPLOAD_LIMIT)]
            finally:
                if tmp_proxy:
                    tmp_proxy.unlink(missing_ok=True)

        extra = {"output_mode": "stems", "out_dir": str(args.out_dir), "format": args.format}
        run_task("audio", payload, inputs, args.state, extra, upload_fn=do_upload, wait=args.wait, no_wait=args.no_wait)

    elif args.command == "dub":
        video_path = args.video
        if not video_path.is_file() or video_path.suffix.lower() not in VIDEO_TYPES:
            raise ValueError("翻配源视频须为存在的 mp4 或 mov 文件。")
        if args.out.resolve() == video_path.resolve():
            raise ValueError("翻配输出路径须与源视频不同。")
        use_proxy, proxy_reason = needs_seed_video_proxy(video_path, force_proxy=args.proxy)
        inputs = {"video": file_sha256(video_path), "proxy": bool(use_proxy)}
        if args.subtitle:
            inputs["subtitle"] = media_hash(args.subtitle, {".srt"}, 5 * 1024**2)
        metadata = {
            "target_language": args.target_language,
            "dialogue_enhancement": args.dialogue_enhancement,
        }
        payload = {"model": SEED_AUDIO_MODELS[args.edition]["dubbing"], "metadata": metadata}

        def do_upload(p):
            src = video_path
            tmp_proxy = None
            if use_proxy:
                print(f"[auto-proxy] {proxy_reason}，自动转码为 720p 代理视频上传...", flush=True)
                tmp_proxy = args.state.with_name(args.state.stem + ".proxy.mp4")
                make_video_proxy(src, tmp_proxy)
                src = tmp_proxy
            try:
                p["metadata"]["video_url"] = upload(src, UPLOAD_LIMIT)
            finally:
                if tmp_proxy:
                    tmp_proxy.unlink(missing_ok=True)
            if args.subtitle:
                p["metadata"]["custom_subtitle_url"] = upload(args.subtitle, 5 * 1024**2)

        extra = {"output_mode": "single", "out": str(args.out)}
        if args.audio_out:
            extra["audio_out"] = str(args.audio_out)
        run_task("video", payload, inputs, args.state, extra, upload_fn=do_upload, wait=args.wait, no_wait=args.no_wait)

    elif args.command == "scene":
        reference_paths = []
        if args.image:
            reference_paths.append(args.image)
        if args.background:
            reference_paths.append(args.background)
        if any(p.resolve() in {args.out.resolve(), args.state.resolve()} for p in reference_paths):
            raise ValueError("场景图和状态的输出路径须与参考图路径不同。")
        if not args.prompt.strip() or args.out.suffix.lower() != ".png":
            raise ValueError("请提供场景描述，并使用 .png 输出路径。")
        inputs = {"images": [media_hash(p, IMAGE_TYPES, IMAGE_LIMIT) for p in reference_paths]}
        payload = {
            "model": SCENE,
            "prompt": args.prompt,
            "size": args.ratio,
            "resolution": args.resolution,
            "quality": "high",
            "output_format": "png",
            "n": 1,
        }

        def do_upload(p):
            if reference_paths:
                p["images"] = [upload(path, IMAGE_LIMIT) for path in reference_paths]

        run_task("image", payload, inputs, args.state, {"output_mode": "single", "out": str(args.out)},
                 upload_fn=do_upload if reference_paths else None, wait=args.wait, no_wait=args.no_wait)

    elif args.command == "video":
        if args.out.resolve() in (args.audio.resolve(), args.image.resolve()):
            raise ValueError("媒体输出须与参考图及输入音频使用不同路径。")
        if not args.prompt.strip() or re.search(r"<\s*audio\b", args.prompt, flags=re.I):
            raise ValueError("请提供非空提示词，使用明文台词。此模型不接受 <Audio n> 标签。")
        pictures = re.findall(r"<\s*picture\s+(\d+)\s*>", args.prompt, flags=re.I)
        if any(v != "1" for v in pictures):
            raise ValueError("这个命令只提交一张参考图，可使用 <Picture 1>。")
        inputs = {
            "image": media_hash(args.image, IMAGE_TYPES, IMAGE_LIMIT),
            "audio": media_hash(args.audio, {".mp3", ".wav"}, 10 * 1024**2),
        }
        payload = {
            "model": VIDEO,
            "prompt": args.prompt,
            "seconds": str(args.seconds),
            "metadata": {"resolution": args.resolution, "ratio": args.ratio},
        }

        def do_upload(p):
            p["images"] = [upload(args.image, IMAGE_LIMIT)]
            p["metadata"]["audio_urls"] = [upload(args.audio, 10 * 1024**2)]

        run_task("video", payload, inputs, args.state, {"output_mode": "single", "out": str(args.out)},
                 upload_fn=do_upload, wait=args.wait, no_wait=args.no_wait)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(clean_error(str(error)))
