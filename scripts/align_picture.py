#!/usr/bin/env python3
"""Retime only the picture between verified speech anchors."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from compose import duration


def probe_fps(source, fallback=30.0):
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=avg_frame_rate,r_frame_rate", "-of", "json", str(source)],
            text=True,
        )
        stream = (json.loads(out).get("streams") or [{}])[0]
        rate = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or ""
        if "/" in rate:
            num, den = rate.split("/", 1)
            val = float(num) / float(den)
            if 10.0 <= val <= 120.0:
                return round(val, 3)
    except Exception:
        pass
    return fallback


def align(source, plan, out, fps=None):
    if out.exists():
        raise ValueError("请选择新的输出路径。")
    config = json.loads(plan.read_text(encoding="utf-8"))
    anchors = [[float(pair[0]), float(pair[1])] for pair in config["anchors"]]
    fps = float(fps or config.get("fps") or probe_fps(source, 30.0))
    if not 10.0 <= fps <= 120.0:
        raise ValueError("fps 须介于 10 到 120 之间。")
    if len(anchors) < 2 or anchors[0][1] != 0:
        raise ValueError("至少需要两组 [源视频秒, 目标秒]，目标从 0 开始。")
    if any(not math.isfinite(t) or t < 0 for pair in anchors for t in pair):
        raise ValueError("锚点时间必须为非负数。")
    if max(pair[0] for pair in anchors) > duration(source, "v:0") + 0.001:
        raise ValueError("源视频锚点超出视频时长。")
    frames = [round(pair[1] * fps) for pair in anchors]
    hold_to = float(config.get("hold_to", anchors[-1][1]))
    if not math.isfinite(hold_to) or hold_to < anchors[-1][1]:
        raise ValueError("定格终点须大于或等于最后一个口型锚点。")
    intervals = list(zip(anchors, anchors[1:]))
    graph = []
    outputs = []
    if len(intervals) > 1:
        graph.append(f"[0:v]split={len(intervals)}" + "".join(f"[s{i}]" for i in range(len(intervals))))
    for index, ((start, _), (end, _)) in enumerate(intervals):
        count = frames[index + 1] - frames[index]
        if end <= start or count < 1:
            raise ValueError("源视频锚点和目标帧必须依次前进。")
        span = count / fps
        speed = span / (end - start)
        if not 0.45 <= speed <= 2.3:
            raise ValueError("某段变速幅度过大。请先核对锚点或重做短片。")
        clip = "[0:v]" if len(intervals) == 1 else f"[s{index}]"
        pad_frames = count
        if index == len(intervals) - 1:
            pad_frames += round(hold_to * fps) - frames[-1]
        output = f"[v{index}]"
        graph.append(f"{clip}trim=start={start}:end={end},setpts=(PTS-STARTPTS)*{speed},"
                     f"fps={fps},tpad=stop_mode=clone:stop={pad_frames},"
                     f"trim=end_frame={pad_frames},setpts=PTS-STARTPTS{output}")
        outputs.append(output)
    graph.append(f"{''.join(outputs)}concat=n={len(intervals)}:v=1:a=0[v]")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as scratch:
        temp = Path(scratch) / out.name
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-xerror", "-i", str(source),
             "-filter_complex", ";".join(graph), "-map", "[v]", "-an", "-c:v", "libx264",
             "-crf", "17", "-preset", "fast", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
             "-abort_on", "empty_output", str(temp)],
            check=True,
        )
        os.link(temp, out)
    print(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fps", type=float, help="可选输出帧率，默认自动读取源视频帧率")
    args = parser.parse_args()
    try:
        align(args.source, args.plan, args.output, args.fps)
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
