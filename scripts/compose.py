#!/usr/bin/env python3
"""Create an editable HyperFrames project with dynamic camera, multi-speaker drama, motion cards, beats, subtitles and Seed Audio 1.5 multi-track audio."""
import argparse
from html import escape
import json
import math
from pathlib import Path
import re
import shutil
import subprocess

PIP_RATIOS = {"9:16": 9 / 16, "4:5": 4 / 5, "1:1": 1, "16:9": 16 / 9, "circle": 1}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXTS = {".mp4", ".mov", ".webm"}
CAMERAS = {"static", "push-in", "pull-out", "punch-in", "pan-left", "pan-right", "breathe"}
TRANSITIONS = {"cut", "fade-black", "flash", "whip"}
BEAT_STYLES = {"impact", "accent", "subtle"}
DEFAULT_THEME = {
    "bg": "#0b1118",
    "bg_glow": "#152538",
    "panel_bg": "#121b27",
    "card_bg": "#182434",
    "accent": "#5eead4",
    "accent_soft": "#99f6e4",
    "danger": "#fb7185",
    "text": "#f8fafc",
    "muted": "#cbd5e1",
    "border": "rgba(148, 163, 184, 0.22)",
}


def crop_pose(width, height, aspect, focus, x, y, target_height, radius=24, zoom=1):
    crop_width = min(width, height * aspect) / zoom
    crop_height = min(height, width / aspect) / zoom
    left = max(0, min(width - crop_width, focus[0] * width - crop_width / 2))
    top = max(0, min(height - crop_height, focus[1] * height - crop_height / 2))
    scale = target_height / crop_height
    right = width - x - crop_width * scale
    bottom = height - y - target_height
    return {
        "media": {"x": x - left * scale, "y": y - top * scale, "scale": scale},
        "mask": {f"--crop-{edge}": f"{value:.4f}px" for edge, value in
                 zip(("top", "right", "bottom", "left", "radius"), (y, right, bottom, x, radius))},
    }


def presenter_layout(width, height, options):
    portrait = height > width
    ratio = options.get("ratio", "9:16")
    side = options.get("side", "left")
    focus = options.get("focus", [0.5, 0.42])
    zoom = options.get("zoom", 1.15 if ratio == "circle" else 1)
    if not isinstance(ratio, str) or ratio not in PIP_RATIOS or side not in ("left", "right"):
        raise ValueError("presenter_pip.ratio 可用 9:16、4:5、1:1、16:9、circle，side 可用 left 或 right。")
    if not isinstance(focus, list) or len(focus) != 2 or not all(
        isinstance(value, (float, int)) and 0 <= value <= 1 for value in focus
    ):
        raise ValueError("presenter_pip.focus 须为两个 0 到 1 的取景坐标。")
    if not isinstance(zoom, (float, int)) or not 1 <= zoom <= 2:
        raise ValueError("presenter_pip.zoom 须在 1–2 之间。")

    aspect = PIP_RATIOS[ratio]
    if portrait:
        # Leave clear top/side safe margins for vertical short-form UI and clean non-overlapping card/subtitle zones
        box_height = min(height * 0.28, width * 0.72 / aspect)
        box_width = box_height * aspect
        x, y = (width - box_width) / 2, 120
        panel_left, panel_right = 120.0, 140.0
    else:
        max_height = height * (0.48 if ratio == "circle" else 0.70)
        box_height = min(max_height, width * 0.45 / aspect)
        box_width = box_height * aspect
        margin = 64
        x = margin if side == "left" else width - margin - box_width
        y = (height - box_height) / 2 - 22
        panel_left, panel_right = (x + box_width + 72, 72) if side == "left" else (72, width - x + 72)
    radius = box_height / 2 if ratio == "circle" else 28
    return crop_pose(width, height, aspect, focus, x, y, box_height, radius, zoom), panel_left, panel_right


def duration(path, stream=None):
    selection = ["-select_streams", stream] if stream else []
    entries = "stream=codec_type,duration:format=duration" if stream else "format=duration"
    result = subprocess.check_output(
        ["ffprobe", "-v", "error", *selection, "-show_entries", entries, "-of", "json", str(path)], text=True
    )
    metadata = json.loads(result)
    if stream:
        tracks = metadata.get("streams")
        if not tracks:
            raise ValueError(f"找不到媒体轨道：{path.name}")
        return float(tracks[0].get("duration") or metadata["format"]["duration"])
    return float(metadata["format"]["duration"])


def copy_media(src, root, kind, index):
    target = root / "assets" / f"{kind}-{index:03d}{src.suffix.lower()}"
    shutil.copyfile(src, target)
    return target.relative_to(root).as_posix()


def parse_srt_time(text):
    m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)", text.strip())
    if not m:
        raise ValueError(f"无法解析 SRT 时间：{text}")
    h, mi, s, ms = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4).ljust(3, "0")[:3])
    return h * 3600 + mi * 60 + s + ms / 1000.0


def parse_subtitle_source(spec, base_dir):
    entries = []
    if isinstance(spec, str):
        path = base_dir / spec
        if not path.is_file():
            raise ValueError(f"找不到字幕文件：{path}")
        if path.suffix.lower() == ".srt":
            blocks = re.split(r"\r?\n\r?\n+", path.read_text(encoding="utf-8").strip())
            for block in blocks:
                lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
                if len(lines) < 2:
                    continue
                time_idx = 1 if "-->" in lines[1] else (0 if "-->" in lines[0] else -1)
                if time_idx < 0:
                    continue
                start_s, end_s = lines[time_idx].split("-->", 1)
                text_lines = lines[time_idx + 1:]
                if not text_lines:
                    continue
                entries.append({
                    "start": parse_srt_time(start_s),
                    "end": parse_srt_time(end_s),
                    "text": text_lines[0],
                    "subtext": text_lines[1] if len(text_lines) > 1 else "",
                })
        else:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("segments"), list):
                raw = raw["segments"]
            for item in raw:
                entries.append({
                    "start": float(item["start"]),
                    "end": float(item["end"]),
                    "text": str(item["text"]).strip(),
                    "subtext": str(item.get("subtext", "")).strip(),
                })
    elif isinstance(spec, list):
        for item in spec:
            entries.append({
                "start": float(item["start"]),
                "end": float(item["end"]),
                "text": str(item["text"]).strip(),
                "subtext": str(item.get("subtext", "")).strip(),
            })
    else:
        raise ValueError("subtitles 须为 .srt/.json 路径或字幕对象数组。")
    return entries


def load_subtitles(spec, base_dir, max_seconds, shift=0.0, min_bound=0.0):
    if not spec:
        return []
    entries = parse_subtitle_source(spec, base_dir)
    cleaned = []
    for cue in entries:
        start = max(min_bound, cue["start"] + shift)
        end = min(max_seconds, cue["end"] + shift)
        if end - start >= 0.08 and cue["text"]:
            cleaned.append({"start": start, "end": end, "text": cue["text"], "subtext": cue.get("subtext", "")})
    return cleaned


def build_volume_automation(track_start, track_dur, base_vol, fade_in, fade_out, duck_to, speech_windows):
    """Generate a valid HyperFrames data-automation volume lane (clip-local time, strictly monotonic)."""
    has_fade = fade_in > 0 or fade_out > 0
    has_duck = duck_to is not None and bool(speech_windows)
    if not has_fade and not has_duck:
        return None

    raw_points = [(0.0, base_vol), (track_dur, base_vol)]
    if has_duck:
        ramp = 0.25
        local_wins = []
        for s_start, s_end in sorted(speech_windows):
            ls = max(0.0, s_start - track_start)
            le = min(track_dur, s_end - track_start)
            if le - ls > 0.05:
                if local_wins and ls - local_wins[-1][1] < 0.65:
                    local_wins[-1][1] = max(local_wins[-1][1], le)
                else:
                    local_wins.append([ls, le])
        pts = [(0.0, duck_to if local_wins and local_wins[0][0] <= 0.1 else base_vol)]
        for ls, le in local_wins:
            if ls > ramp:
                pts.append((ls - ramp, base_vol))
            pts.append((ls, duck_to))
            pts.append((le, duck_to))
            if le + ramp < track_dur:
                pts.append((le + ramp, base_vol))
        pts.append((track_dur, duck_to if local_wins and track_dur - local_wins[-1][1] <= 0.1 else base_vol))
        raw_points = pts

    def fade_mult(t):
        m = 1.0
        if fade_in > 0 and t < fade_in:
            m = min(m, max(0.0, t / fade_in))
        if fade_out > 0 and t > track_dur - fade_out:
            m = min(m, max(0.0, (track_dur - t) / fade_out))
        return m

    extra_t = set(t for t, _ in raw_points)
    if fade_in > 0 and fade_in < track_dur:
        extra_t.add(fade_in)
    if fade_out > 0 and track_dur - fade_out > 0:
        extra_t.add(track_dur - fade_out)

    raw_sorted = sorted(raw_points, key=lambda p: p[0])

    def eval_raw(t):
        if t <= raw_sorted[0][0]:
            return raw_sorted[0][1]
        for (t0, v0), (t1, v1) in zip(raw_sorted, raw_sorted[1:]):
            if t <= t1:
                if t1 - t0 < 1e-6:
                    return v1
                alpha = (t - t0) / (t1 - t0)
                return v0 + (v1 - v0) * alpha
        return raw_sorted[-1][1]

    deduped = []
    for t in sorted(extra_t):
        t = round(max(0.0, min(track_dur, t)), 4)
        v = round(max(0.0, min(1.0, eval_raw(t) * fade_mult(t))), 4)
        if deduped and abs(t - deduped[-1]["t"]) < 0.01:
            deduped[-1]["v"] = v
        else:
            deduped.append({"t": t, "v": v})
    if len(deduped) > 512:
        deduped = deduped[:512]
    return {"version": 1, "lanes": [{"target": "volume", "points": deduped}]}


def resolve_stems_tracks(stems_spec, base_dir):
    """Expand a Seed Audio 1.5 stems.json manifest into compose audio_tracks definitions."""
    if not stems_spec:
        return []
    if isinstance(stems_spec, str):
        cfg = {"manifest": stems_spec}
    elif isinstance(stems_spec, dict) and stems_spec.get("manifest"):
        cfg = stems_spec
    else:
        raise ValueError("stems 须为 stems.json 路径或含 manifest 字段的对象。")
    manifest_path = base_dir / cfg["manifest"]
    if not manifest_path.is_file():
        raise ValueError(f"找不到分轨清单：{manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    stems = manifest.get("stems") if isinstance(manifest, dict) else manifest
    if not isinstance(stems, list):
        raise ValueError(f"无法解析分轨清单：{manifest_path}")

    include_vocals = bool(cfg.get("include_vocals", False))
    bgm_vol = float(cfg.get("bgm_volume", 0.28))
    duck_to = cfg.get("duck_to", 0.14)
    sfx_vol = float(cfg.get("sfx_volume", 0.85))
    amb_vol = float(cfg.get("ambience_volume", 0.35))
    fade_in = float(cfg.get("fade_in", 0.6))
    fade_out = float(cfg.get("fade_out", 1.0))

    tracks = []
    for item in stems:
        role_text = f"{item.get('role', '')} {item.get('label', '')}".lower()
        is_vocal = any(k in role_text for k in ("speaker", "vocal", "voice", "speech", "dialogue", "人声", "对白"))
        if is_vocal and not include_vocals:
            continue
        stem_file = manifest_path.parent / item["file"]
        if not stem_file.is_file() and item.get("path"):
            stem_file = Path(item["path"])
        if not stem_file.is_file():
            continue
        is_bgm = any(k in role_text for k in ("bgm", "music", "score", "配乐", "音乐"))
        is_amb = any(k in role_text for k in ("ambien", "room", "atmos", "环境"))
        entry = {
            "src": str(stem_file.resolve()),
            "start": float(cfg.get("start", 0.0)),
            "volume": bgm_vol if is_bgm else (amb_vol if is_amb else sfx_vol),
            "fade_in": fade_in if (is_bgm or is_amb) else 0.0,
            "fade_out": fade_out if (is_bgm or is_amb) else 0.0,
            "duck_to": duck_to if (is_bgm or is_amb) else None,
        }
        tracks.append(entry)
    return tracks


def export_cue_sheet(path, total_seconds, music_mood, seg_info, cards, beats, callouts):
    """Export a clean, directly runnable Seed Audio 1.5 prompt file (usable via --prompt-file)."""
    mood = music_mood or (
        "Modern cinematic tech-creator background music with warm minimal synth pulse and subtle dynamic swells, "
        "clean and unobtrusive underneath spoken narration."
    )
    lines = [f"[0.0s:{total_seconds:.1f}s] {mood}"]
    for idx, seg in enumerate(seg_info, 1):
        trans = seg.get("transition", "cut")
        if trans == "whip" and seg["start"] > 0.05:
            t0 = max(0.0, seg["start"] - 0.25)
            lines.append(f"[{t0:.1f}s:{seg['start'] + 0.25:.1f}s] Crisp kinetic whip-pan whoosh transition.")
        elif trans == "flash" and seg["start"] > 0.05:
            t0 = max(0.0, seg["start"] - 0.15)
            lines.append(f"[{t0:.1f}s:{seg['start'] + 0.30:.1f}s] Bright cinematic shutter flash chime.")
        elif trans == "fade-black" and seg["start"] > 0.05:
            t0 = max(0.0, seg["start"] - 0.35)
            lines.append(f"[{t0:.1f}s:{seg['start'] + 0.35:.1f}s] Deep soft atmospheric swell between scenes.")

        script = (seg.get("script") or "").strip()
        speaker = seg.get("speaker") or seg.get("label") or f"Speaker {idx}"
        voice_ref = (seg.get("voice_ref") or "").strip()
        if script:
            tag = f"{speaker} ({voice_ref})" if voice_ref else speaker
            lines.append(f'[{seg["start"]:.1f}s:{seg["end"]:.1f}s] {tag}: "{script}"')

    for card in cards:
        c_type = card.get("type", "panel")
        if c_type == "chapter":
            lines.append(
                f"[{card['start']:.1f}s:{min(total_seconds, card['start'] + 0.8):.1f}s] "
                f"Cinematic low sub-bass riser and crisp resonant chime for chapter '{card['title']}'."
            )
        elif c_type in ("metrics", "compare", "quote"):
            lines.append(
                f"[{card['start']:.1f}s:{min(total_seconds, card['start'] + 0.5):.1f}s] "
                f"Clean tactile UI reveal whoosh and warm glass accent for '{card['title']}'."
            )
        else:
            lines.append(
                f"[{card['start']:.1f}s:{min(total_seconds, card['start'] + 0.45):.1f}s] "
                f"Soft crisp UI whoosh and subtle glass chime as card '{card['title']}' enters."
            )
        if card.get("focus"):
            at = card["start"] + card["focus"]["at"]
            lines.append(f"[{at:.1f}s:{min(total_seconds, at + 0.35):.1f}s] Subtle precision camera zoom click.")
        if card.get("exit") and c_type != "chapter":
            ex = card["end"] - card["exit"]
            lines.append(f"[{ex:.1f}s:{card['end']:.1f}s] Gentle soft swoosh as presenter returns to full frame.")

    for beat in beats:
        sfx = beat.get("sfx") or (
            "Punchy cinematic sub-bass impact hit and crisp air whoosh."
            if beat["style"] == "impact"
            else "Clean modern percussive pop accent."
        )
        t_end = min(total_seconds, beat["start"] + min(0.6, beat["duration"]))
        lines.append(f"[{beat['start']:.1f}s:{t_end:.1f}s] {sfx}")

    for item in callouts:
        lines.append(
            f"[{item['start']:.1f}s:{min(total_seconds, item['start'] + 0.35):.1f}s] "
            f"Soft notification ping for badge '{item['text']}'."
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(path)


def build_card_body(card, index, plan_dir, start, end, exit_dur, card_assets):
    """Build card inner HTML and return (card_type, is_video_card, media_html, focus, has_rows, has_metrics)."""
    is_video_card = False
    focus = None
    has_rows = False
    has_metrics = False
    c_type = card.get("type") or ("chapter" if card.get("full_screen") else None)

    if c_type == "chapter":
        media_html = '<div class="chapter-rule"></div>'
        return "chapter", False, media_html, None, False, False

    if card.get("video"):
        vid = plan_dir / card["video"]
        if vid.suffix.lower() not in VIDEO_EXTS or not vid.is_file():
            raise ValueError(f"找不到受支持的演示视频：{vid.name}")
        vid_total = duration(vid, "v:0")
        media_start = float(card.get("media_start", 0.0))
        card_dur = end - start
        if media_start < 0 or media_start + card_dur > vid_total + 0.05:
            raise ValueError(
                f"录屏视频 {vid.name} 可用时长不足（总长 {vid_total:.2f}s，起点 {media_start:.2f}s，卡片需要 {card_dur:.2f}s）。"
            )
        is_video_card = True
        card_assets.append(("screen", index, vid))
        vid_src = f"assets/screen-{index:03d}{vid.suffix.lower()}"
        has_audio = bool(card.get("has_audio", False))
        vid_vol = float(card.get("volume", 1.0))
        audio_attrs = "muted"
        if has_audio:
            vid_fade_out = exit_dur * 0.55 if exit_dur > 0 else 0.0
            vid_auto = build_volume_automation(start, card_dur, vid_vol, 0.12, vid_fade_out, None, [])
            if vid_auto:
                auto_attr = f' data-automation="{escape(json.dumps(vid_auto, separators=(",", ":")), quote=True)}"'
                audio_attrs = f'data-has-audio="true" data-volume="1"{auto_attr}'
            else:
                audio_attrs = f'data-has-audio="true" data-volume="{vid_vol:.3f}"'
        ms_attr = f' data-media-start="{media_start:.6f}"' if media_start > 0 else ""
        media_html = (
            f'<figure class="screen"><video id="screen-video-{index}" class="clip screen-media" '
            f'data-layout-allow-overflow playsinline {audio_attrs} src="{escape(vid_src, quote=True)}" '
            f'data-start="{start:.6f}" data-duration="{card_dur:.6f}"{ms_attr} '
            f'data-track-index="2"></video></figure>'
        )
        c_type = "video"
    elif card.get("image"):
        picture = plan_dir / card["image"]
        if picture.suffix.lower() not in IMAGE_EXTS or not picture.is_file():
            raise ValueError(f"找不到受支持的截图：{picture.name}")
        card_assets.append(("screen", index, picture))
        image_src = f"assets/screen-{index:03d}{picture.suffix.lower()}"
        media_html = (
            f'<figure class="screen"><img class="screen-media" data-layout-allow-overflow '
            f'src="{escape(image_src, quote=True)}" alt=""></figure>'
        )
        c_type = "image"
    elif card.get("metrics"):
        has_metrics = True
        items = []
        for metric in card["metrics"]:
            detail_html = f'<span class="metric-detail">{escape(metric["detail"])}</span>' if metric.get("detail") else ""
            items.append(
                f'<div class="metric-card">'
                f'<strong class="metric-value">{escape(str(metric["value"]))}</strong>'
                f'<span class="metric-label">{escape(metric["label"])}</span>'
                f'{detail_html}</div>'
            )
        media_html = f'<div class="metrics-grid">{"".join(items)}</div>'
        c_type = "metrics"
    elif card.get("compare"):
        cmp_data = card["compare"]
        cols = []
        for side_key, css_cls in (("left", "compare-left"), ("right", "compare-right")):
            col = cmp_data.get(side_key) or {}
            tag_html = f'<span class="compare-tag" data-layout-ignore>{escape(col["tag"])}</span>' if col.get("tag") else ""
            title_html = f'<strong>{escape(col.get("title", ""))}</strong>' if col.get("title") else ""
            lis = "".join(f"<li>{escape(it)}</li>" for it in col.get("items", []))
            cols.append(f'<div class="compare-col {css_cls}">{tag_html}{title_html}<ul class="compare-list">{lis}</ul></div>')
        media_html = f'<div class="compare-grid">{"".join(cols)}</div>'
        c_type = "compare"
    elif card.get("quote"):
        q = card["quote"]
        q_text = q["text"] if isinstance(q, dict) else str(q)
        q_author = q.get("author", "") if isinstance(q, dict) else ""
        author_html = f'<cite class="quote-author">— {escape(q_author)}</cite>' if q_author else ""
        media_html = (
            f'<blockquote class="quote-box">'
            f'<span class="quote-mark" data-layout-ignore>“</span>'
            f'<p class="quote-text">{escape(q_text)}</p>{author_html}</blockquote>'
        )
        c_type = "quote"
    else:
        has_rows = bool(card.get("rows"))
        row_items = []
        for row in card.get("rows", []):
            tag_html = f'<span class="step-tag" data-layout-ignore>{escape(row["tag"])}</span>' if row.get("tag") else ""
            row_items.append(
                f'<div class="step">{tag_html}'
                f'<strong>{escape(row["title"])}</strong>'
                f'<span>{escape(row["text"])}</span></div>'
            )
        media_html = f'<div class="steps">{"".join(row_items)}</div>'
        c_type = "rows"

    if card.get("focus") and (card.get("image") or card.get("video")):
        focus = {key: float(card["focus"][key]) for key in ("at", "hold", "scale", "x", "y")}
        if not (0 <= focus["at"] < focus["hold"] - 0.3 and focus["hold"] + 0.3 <= end - start
                and 1 <= focus["scale"] <= 3 and 0 <= focus["x"] <= 1 and 0 <= focus["y"] <= 1):
            raise ValueError("请检查截图/录屏聚焦的相对时刻、倍率及坐标。")

    return c_type, is_video_card, media_html, focus, has_rows, has_metrics


def build(plan, root, gsap, export_cues=None):
    if root.exists() and any(root.iterdir()):
        raise ValueError("请选择空目录输出 HyperFrames 工程。")
    config = json.loads(plan.read_text(encoding="utf-8"))
    ratio = config.get("ratio", "16:9")
    if ratio not in ("16:9", "9:16") or not config.get("segments"):
        raise ValueError("请指定 16:9 或 9:16，至少提供一段人物或剧情画面。")
    portrait = ratio == "9:16"
    width, height = (1080, 1920) if portrait else (1920, 1080)
    theme = {**DEFAULT_THEME, **(config.get("theme") or {})}
    pip = config.get("presenter_pip", {})
    if not isinstance(pip, dict):
        raise ValueError("presenter_pip 须为 JSON 对象。")
    default_layout = presenter_layout(width, height, pip)
    jump_cut_zoom = float(config.get("jump_cut_zoom", 1.0))
    if not 1.0 <= jump_cut_zoom <= 1.15:
        raise ValueError("jump_cut_zoom 须在 1.0–1.15 之间。")

    seconds = 0.0
    segments = []
    speech_windows = []
    seg_info = []
    merged_subtitles = []
    speaker_plates = []

    for idx, segment in enumerate(config["segments"], 1):
        has_video = bool(segment.get("video"))
        has_image = bool(segment.get("image"))
        if has_video == has_image:
            raise ValueError(f"第 {idx} 段须二选一指定 video 或 image（剧情空镜）。")
        source = plan.parent / segment["audio"] if segment.get("audio") else None
        keep_audio = bool(segment.get("keep_audio", False)) and has_video
        video_start = float(segment.get("video_start", 0.0))

        if has_video:
            picture = plan.parent / segment["video"]
            available = duration(picture, "v:0") - video_start
            length = float(segment.get("duration", available))
            if not math.isfinite(length) or length <= 0 or length > available + 0.02:
                raise ValueError(f"片段时长超出视频范围：{picture.name}")
        else:
            picture = plan.parent / segment["image"]
            if picture.suffix.lower() not in IMAGE_EXTS or not picture.is_file():
                raise ValueError(f"找不到剧情静态图：{picture.name}")
            if segment.get("duration") is None:
                if source:
                    length = duration(source, "a:0") + max(0.0, float(segment.get("audio_offset", 0.0)))
                else:
                    raise ValueError(f"静态空镜段 {picture.name} 须指定 duration 或配音 audio。")
            else:
                length = float(segment["duration"])
            if not math.isfinite(length) or length <= 0.2:
                raise ValueError(f"静态空镜时长无效：{picture.name}")

        camera = segment.get("camera") or ("push-in" if has_image else "static")
        if camera not in CAMERAS:
            raise ValueError(f"不支持的镜头运动 camera：{camera}（支持：{', '.join(sorted(CAMERAS))}）")
        transition = segment.get("transition", "cut")
        if transition not in TRANSITIONS:
            raise ValueError(f"不支持的转场 transition：{transition}（支持：{', '.join(sorted(TRANSITIONS))}）")

        speech = duration(source, "a:0") if source else 0.0
        offset = float(segment.get("audio_offset", 0.0))
        audio_media_start = float(segment.get("audio_start", 0.0))
        if offset < 0:
            audio_media_start += -offset
            offset = 0.0
        if source:
            usable_speech = max(0.0, speech - audio_media_start)
            if not math.isfinite(offset) or usable_speech <= 0 or offset >= length:
                raise ValueError(f"配音偏移超出对应镜头：{picture.name}")
            speech_dur = min(usable_speech, length - offset)
            speech_windows.append((seconds + offset, seconds + offset + speech_dur))
        elif keep_audio:
            speech_dur = length
            speech_windows.append((seconds, seconds + length))
        else:
            speech_dur = 0.0

        # Per-segment subtitles auto-shifted to global timeline time
        if segment.get("subtitles"):
            seg_shift = seconds + offset - audio_media_start
            merged_subtitles.extend(
                load_subtitles(segment["subtitles"], plan.parent, seconds + length, shift=seg_shift, min_bound=seconds)
            )

        speaker = (segment.get("speaker") or "").strip()
        role = (segment.get("role") or "").strip()
        if speaker:
            plate_dur = min(length - 0.15, float(segment.get("speaker_duration", min(3.4, length))))
            if plate_dur >= 0.6:
                speaker_plates.append({
                    "id": f"speaker-{idx}",
                    "start": seconds + 0.12,
                    "end": seconds + plate_dur,
                    "speaker": speaker,
                    "role": role,
                })

        seg_vol = float(segment.get("volume", 1.0))
        segments.append({
            "kind": "video" if has_video else "image",
            "picture": picture,
            "source": source,
            "keep_audio": keep_audio,
            "video_start": video_start,
            "length": length,
            "speech_dur": speech_dur,
            "offset": offset,
            "audio_media_start": audio_media_start,
            "volume": seg_vol,
            "start": seconds,
            "end": seconds + length,
            "camera": camera,
            "transition": transition,
            "label": segment.get("label", ""),
            "speaker": speaker,
            "role": role,
            "script": segment.get("script", ""),
            "voice_ref": segment.get("voice_ref", ""),
        })
        seg_info.append({
            "start": seconds,
            "end": seconds + length,
            "label": segment.get("label", f"clip-{idx:02d}"),
            "speaker": speaker,
            "voice_ref": segment.get("voice_ref", ""),
            "script": segment.get("script", ""),
            "transition": transition,
        })
        seconds += length

    windows = []
    cards_html = []
    card_assets = []
    last_end = 0.0
    previous_dock = None
    configured_cards = config.get("cards", [])
    for index, card in enumerate(configured_cards, 1):
        start, end = float(card["start"]), float(card["end"])
        if not 0 <= last_end <= start < end <= seconds + 0.005 or end - start < 0.6:
            raise ValueError("演示卡片须按顺序排布，各自至少 0.6 秒，并处于视频范围内。")
        is_chapter = (card.get("type") == "chapter") or bool(card.get("full_screen", False))
        override = card.get("presenter_pip", {})
        if not isinstance(override, dict):
            raise ValueError("卡片的 presenter_pip 须为 JSON 对象。")
        if is_chapter:
            dock = None
            panel_left, panel_right = (88.0, 88.0) if portrait else (160.0, 160.0)
            move_in = False
            move_out = False
            previous_dock = None
        else:
            dock, panel_left, panel_right = presenter_layout(width, height, {**pip, **override}) if override else default_layout
            move_in = dock != previous_dock or start - last_end > 0.001
            previous_dock = dock
            next_is_chapter = (
                index < len(configured_cards)
                and (configured_cards[index].get("type") == "chapter" or bool(configured_cards[index].get("full_screen", False)))
            )
            move_out = (
                index == len(configured_cards)
                or next_is_chapter
                or float(configured_cards[index]["start"]) - end > 0.001
            )
        last_end = end
        ident = f"card-{index}"
        fade = min(0.50, (end - start) * 0.28)
        exit_dur = fade if end < seconds - 0.02 else 0.0

        c_type, is_video_card, media_html, focus, has_rows, has_metrics = build_card_body(
            card, index, plan.parent, start, end, exit_dur, card_assets
        )
        badge_html = f'<div class="eyebrow" data-layout-ignore>{escape(card["badge"])}</div>' if card.get("badge") else ""
        sub_html = f'<p class="panel-sub">{escape(card["subtitle"])}</p>' if card.get("subtitle") else ""

        windows.append({
            "id": ident,
            "type": c_type,
            "title": card["title"],
            "start": start,
            "end": end,
            "enter": fade,
            "exit": exit_dur,
            "moveIn": move_in,
            "moveOut": move_out,
            "focus": focus,
            "dock": dock,
            "hasRows": has_rows,
            "hasMetrics": has_metrics,
        })

        if c_type == "chapter":
            cards_html.append(
                f'<section id="{ident}" class="clip card-clip chapter-card" data-start="{start:.6f}" '
                f'data-duration="{end - start:.6f}" data-track-index="2" data-track-kind="graphics" '
                f'data-layout-allow-overlap><div class="chapter-backdrop"></div>'
                f'<div class="panel chapter-panel">{badge_html}<h1>{escape(card["title"])}</h1>{sub_html}{media_html}</div>'
                f'</section>'
            )
        elif is_video_card:
            cards_html.append(
                f'<section id="{ident}" class="card-video-host" data-layout-allow-overlap '
                f'style="--panel-left:{panel_left:.2f}px;--panel-right:{panel_right:.2f}px">'
                f'<div class="panel">{badge_html}<h1>{escape(card["title"])}</h1>{sub_html}{media_html}</div>'
                f'</section>'
            )
        else:
            cards_html.append(
                f'<section id="{ident}" class="clip card-clip" data-start="{start:.6f}" '
                f'data-duration="{end - start:.6f}" data-track-index="2" data-track-kind="graphics" '
                f'data-layout-allow-overlap style="--panel-left:{panel_left:.2f}px;--panel-right:{panel_right:.2f}px">'
                f'<div class="panel">{badge_html}<h1>{escape(card["title"])}</h1>{sub_html}{media_html}</div>'
                f'</section>'
            )

    # Kinetic dramatic beats (emphasis stamps / SFX hits)
    beats = []
    beats_html = []
    for idx, item in enumerate(config.get("beats", []), 1):
        b_start = float(item["start"])
        b_dur = float(item.get("duration", 1.15))
        if not 0 <= b_start < b_start + b_dur <= seconds + 0.05 or b_dur < 0.35:
            raise ValueError(f"第 {idx} 个 beat 时间超出视频范围或过短（至少 0.35s）。")
        b_style = item.get("style", "impact")
        if b_style not in BEAT_STYLES:
            raise ValueError(f"beat.style 须为 impact / accent / subtle（收到 {b_style}）。")
        b_id = f"beat-{idx}"
        kicker_html = f'<span class="beat-kicker" data-layout-ignore>{escape(item["kicker"])}</span>' if item.get("kicker") else ""
        beats.append({
            "id": b_id,
            "start": b_start,
            "duration": b_dur,
            "end": b_start + b_dur,
            "text": item["text"],
            "style": b_style,
            "sfx": item.get("sfx", ""),
        })
        beats_html.append(
            f'<div id="{b_id}" class="clip beat-clip" data-start="{b_start:.6f}" '
            f'data-duration="{b_dur:.6f}" data-track-index="3" data-track-kind="graphics" '
            f'data-layout-allow-overlap><div class="beat-card beat-{b_style}">'
            f'{kicker_html}<span class="beat-text">{escape(item["text"])}</span></div></div>'
        )

    # Floating callout badges
    callouts = []
    callouts_html = []
    for idx, item in enumerate(config.get("callouts", []), 1):
        c_start, c_end = float(item["start"]), float(item["end"])
        if not 0 <= c_start < c_end <= seconds + 0.005:
            raise ValueError("callout 时间须在视频范围内。")
        c_id = f"callout-{idx}"
        live = bool(item.get("live", False))
        dot = '<span class="live-dot"></span>' if live else ""
        callouts.append({"id": c_id, "start": c_start, "end": c_end, "text": item["text"]})
        callouts_html.append(
            f'<div id="{c_id}" class="clip callout-clip" data-start="{c_start:.6f}" '
            f'data-duration="{c_end - c_start:.6f}" data-track-index="4" data-track-kind="graphics" '
            f'data-layout-allow-overlap><div class="callout-pill">{dot}<span>{escape(item["text"])}</span></div></div>'
        )

    # Speaker nameplates (for multi-speaker Seed Audio 1.5 dialogues)
    speakers_html = []
    for plate in speaker_plates:
        role_html = f'<span class="speaker-role" data-layout-ignore>{escape(plate["role"])}</span>' if plate["role"] else ""
        speakers_html.append(
            f'<div id="{plate["id"]}" class="clip speaker-clip" data-start="{plate["start"]:.6f}" '
            f'data-duration="{plate["end"] - plate["start"]:.6f}" data-track-index="4" data-track-kind="graphics" '
            f'data-layout-allow-overlap><div class="speaker-pill">'
            f'<span class="speaker-bar"></span><div class="speaker-copy">'
            f'<strong class="speaker-name">{escape(plate["speaker"])}</strong>{role_html}</div></div></div>'
        )

    # Subtitles (global + per-segment merged, sorted chronologically)
    global_subs = load_subtitles(config.get("subtitles"), plan.parent, seconds)
    all_subtitles = sorted(global_subs + merged_subtitles, key=lambda c: (c["start"], c["end"]))
    subtitles_html = []
    for idx, cue in enumerate(all_subtitles, 1):
        sub_line = f'<span class="sub-secondary">{escape(cue["subtext"])}</span>' if cue.get("subtext") else ""
        subtitles_html.append(
            f'<div id="sub-{idx}" class="clip subtitle-cue" data-start="{cue["start"]:.6f}" '
            f'data-duration="{cue["end"] - cue["start"]:.6f}" data-track-index="5" data-track-kind="captions" '
            f'data-layout-allow-overlap><div class="subtitle-pill">'
            f'<span class="sub-primary">{escape(cue["text"])}</span>{sub_line}</div></div>'
        )

    # Extra multi-track audio: explicit audio_tracks + auto-expanded Seed Audio 1.5 stems manifest
    stems_tracks = resolve_stems_tracks(config.get("stems"), plan.parent)
    extra_audio_defs = stems_tracks + list(config.get("audio_tracks", []))
    extra_audios_html = []
    extra_audio_files = []
    for idx, track in enumerate(extra_audio_defs, 1):
        raw_src = Path(track["src"])
        src_path = raw_src if raw_src.is_absolute() else (plan.parent / raw_src)
        if not src_path.is_file():
            raise ValueError(f"找不到额外音轨：{src_path}")
        avail = duration(src_path, "a:0")
        t_start = float(track.get("start", 0.0))
        t_media_start = float(track.get("media_start", 0.0))
        max_len = min(avail - t_media_start, seconds - t_start)
        t_dur = float(track.get("duration", max_len))
        t_dur = min(t_dur, max_len)
        if t_dur <= 0.05:
            continue
        t_vol = float(track.get("volume", 1.0))
        fade_in = float(track.get("fade_in", 0.0))
        fade_out = float(track.get("fade_out", 0.0))
        duck_to = float(track["duck_to"]) if track.get("duck_to") is not None else None
        track_idx = int(track.get("track_index", 6 + idx))
        extra_audio_files.append((idx, src_path))
        dest_rel = f"assets/track-{idx:03d}{src_path.suffix.lower()}"
        automation = build_volume_automation(t_start, t_dur, t_vol, fade_in, fade_out, duck_to, speech_windows)
        auto_attr = ""
        vol_attr = f' data-volume="{t_vol:.4f}"'
        if automation:
            auto_attr = f' data-automation="{escape(json.dumps(automation, separators=(",", ":")), quote=True)}"'
            vol_attr = ' data-volume="1"'
        ms_attr = f' data-media-start="{t_media_start:.6f}"' if t_media_start > 0 else ""
        extra_audios_html.append(
            f'<audio id="track-{idx}" class="clip" src="{escape(dest_rel, quote=True)}" '
            f'data-start="{t_start:.6f}" data-duration="{t_dur:.6f}"{ms_attr}{vol_attr}{auto_attr} '
            f'data-track-index="{track_idx}"></audio>'
        )

    if export_cues:
        export_cue_sheet(export_cues, seconds, config.get("music_mood"), seg_info, windows, beats, callouts)

    (root / "assets").mkdir(parents=True)
    scriptsrc = "https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"
    if gsap:
        scriptsrc = "assets/gsap.min.js"
        shutil.copyfile(gsap, root / scriptsrc)

    videos = []
    audios = []
    seg_motions = []
    for index, seg in enumerate(segments, 1):
        if seg["kind"] == "video":
            video_src = escape(copy_media(seg["picture"], root, "video", index), quote=True)
            vs_attr = f' data-media-start="{seg["video_start"]:.6f}"' if seg["video_start"] > 0 else ""
            audio_attr = f'data-has-audio="true" data-volume="{seg["volume"]:.3f}"' if seg["keep_audio"] else "muted"
            videos.append(
                f'<video id="avatar-{index}" class="clip avatar" {audio_attr} playsinline src="{video_src}" '
                f'data-start="{seg["start"]:.6f}" data-duration="{seg["length"]:.6f}"{vs_attr} '
                f'data-track-index="0"></video>'
            )
        else:
            img_src = escape(copy_media(seg["picture"], root, "scene", index), quote=True)
            videos.append(
                f'<img id="avatar-{index}" class="clip avatar" src="{img_src}" alt="" '
                f'data-start="{seg["start"]:.6f}" data-duration="{seg["length"]:.6f}" '
                f'data-track-index="0">'
            )
        if seg["source"]:
            audio_src = escape(copy_media(seg["source"], root, "audio", index), quote=True)
            ms_attr = f' data-media-start="{seg["audio_media_start"]:.6f}"' if seg["audio_media_start"] > 0 else ""
            vol_attr = f' data-volume="{seg["volume"]:.3f}"' if seg["volume"] != 1.0 else ""
            audios.append(
                f'<audio id="voice-{index}" class="clip" src="{audio_src}" '
                f'data-start="{seg["start"] + seg["offset"]:.6f}" data-duration="{seg["speech_dur"]:.6f}"'
                f'{ms_attr}{vol_attr} data-track-index="1"></audio>'
            )
        base_scale = jump_cut_zoom if (jump_cut_zoom > 1.0 and index % 2 == 0 and seg["camera"] == "static") else 1.0
        seg_motions.append({
            "id": f"avatar-{index}",
            "start": seg["start"],
            "end": seg["end"],
            "duration": seg["length"],
            "baseScale": base_scale,
            "camera": seg["camera"],
            "transition": seg["transition"],
        })

    for kind, index, asset_path in card_assets:
        copy_media(asset_path, root, kind, index)
    for index, asset_path in extra_audio_files:
        copy_media(asset_path, root, "track", index)

    # Master bus true-peak limiter (prevents clipping when voice + BGM + SFX + screen audio stack)
    master_limiter = config.get("master_limiter", -1.5)
    master_fx_attr = ""
    if master_limiter is not False and master_limiter is not None:
        ceiling = -1.5 if master_limiter is True else float(master_limiter)
        ceiling = max(-12.0, min(0.0, ceiling))
        fx_chain = {
            "version": 1,
            "nodes": [
                {
                    "type": "truepeak",
                    "id": "m1",
                    "label": "Master Ceiling",
                    "params": {"ceiling": ceiling, "lookahead": 3, "release": 80},
                }
            ],
        }
        master_fx_attr = f' data-fx-chain="{escape(json.dumps(fx_chain, separators=(",", ":")), quote=True)}"'

    theme_css = "\n".join(f"  --theme-{k.replace('_', '-')}: {v};" for k, v in theme.items())
    values = {
        "TITLE": escape(config.get("title", "数字人口播")),
        "GSAP": scriptsrc,
        "WIDTH": str(width),
        "HEIGHT": str(height),
        "DURATION": f"{seconds:.6f}",
        "ORIENTATION": "portrait" if portrait else "landscape",
        "MASTER_FX_ATTR": master_fx_attr,
        "THEME_CSS": theme_css,
        "VIDEOS": "\n".join(videos),
        "AUDIOS": "\n".join(audios + extra_audios_html),
        "CARDS": "\n".join(cards_html),
        "BEATS": "\n".join(beats_html),
        "CALLOUTS": "\n".join(callouts_html),
        "SPEAKERS": "\n".join(speakers_html),
        "SUBTITLES": "\n".join(subtitles_html),
        "TIMINGS": json.dumps(windows, ensure_ascii=False),
        "BEAT_TIMINGS": json.dumps(beats, ensure_ascii=False),
        "CALLOUT_TIMINGS": json.dumps(callouts, ensure_ascii=False),
        "SPEAKER_TIMINGS": json.dumps(speaker_plates, ensure_ascii=False),
        "SEG_MOTIONS": json.dumps(seg_motions, ensure_ascii=False),
    }
    template = Path(__file__).resolve().parent.parent / "assets" / "index.html"
    html = template.read_text(encoding="utf-8")
    html = re.sub(r"@@([A-Z0-9_]+)@@", lambda match: values[match[1]], html)
    (root / "index.html").write_text(html, encoding="utf-8")
    print(root / "index.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--gsap", type=Path, help="Use a local gsap.min.js for offline rendering")
    parser.add_argument("--export-cues", type=Path, help="Export directly runnable Seed Audio 1.5 cue prompt from timeline")
    args = parser.parse_args()
    try:
        build(args.plan, args.output, args.gsap, args.export_cues)
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
