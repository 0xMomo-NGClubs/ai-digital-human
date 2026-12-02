#!/usr/bin/env python3
"""Retime picture to match verified speech anchors — manually via anchors.json or automatically via --audio DTW."""
import argparse
import array
import json
import math
import os
from pathlib import Path
import re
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


def extract_features(media_path, sr=8000, hop_sec=0.02):
    """Extract 50Hz [log_rms, zcr, delta_rms] acoustic features via FFmpeg + stdlib only."""
    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(media_path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
    )
    samples = array.array("h")
    samples.frombytes(raw)
    hop = max(1, int(round(sr * hop_sec)))
    n_frames = len(samples) // hop
    if n_frames < 5:
        raise ValueError(f"音频过短或无有效音轨：{media_path.name}")

    rms_list = []
    zcr_list = []
    for i in range(n_frames):
        base = i * hop
        sq = 0.0
        zc = 0
        prev = samples[base]
        for j in range(hop):
            v = samples[base + j]
            sq += v * v
            if (v >= 0) != (prev >= 0):
                zc += 1
            prev = v
        rms_list.append(math.sqrt(sq / hop))
        zcr_list.append(zc / hop)

    log_rms = [math.log1p(r / 40.0) for r in rms_list]
    delta = [0.0] + [log_rms[i] - log_rms[i - 1] for i in range(1, n_frames)]

    def znorm(seq):
        mean = sum(seq) / len(seq)
        var = sum((x - mean) ** 2 for x in seq) / len(seq)
        std = math.sqrt(var) or 1.0
        return [(x - mean) / std for x in seq]

    return rms_list, znorm(log_rms), znorm(zcr_list), znorm(delta), hop_sec


def active_speech_bounds(rms_list, hop_sec, threshold_ratio=0.06, pad_sec=0.06):
    """Find [start_sec, end_sec] of active speech based on RMS energy."""
    peak = max(rms_list) if rms_list else 0.0
    if peak <= 1e-6:
        return 0.0, len(rms_list) * hop_sec
    thresh = max(peak * threshold_ratio, 80.0)
    # Require >= 2 consecutive active frames (40ms) to avoid single-click noise
    active = [i for i in range(len(rms_list) - 1) if rms_list[i] >= thresh and rms_list[i + 1] >= thresh]
    if not active:
        return 0.0, len(rms_list) * hop_sec
    total = len(rms_list) * hop_sec
    start = max(0.0, active[0] * hop_sec - pad_sec)
    end = min(total, (active[-1] + 2) * hop_sec + pad_sec)
    return start, end


def slope_constrained_dtw(src_feats, tgt_feats):
    """Pure-Python slope-constrained DTW enforcing local warp slope within [0.5, 2.0]."""
    n = len(src_feats)
    m = len(tgt_feats)
    if n < 4 or m < 4:
        return [(0, 0), (n - 1, m - 1)]

    # Precompute frame distance function
    def dist(i, j):
        a0, a1, a2 = src_feats[i]
        b0, b1, b2 = tgt_feats[j]
        return abs(a0 - b0) + 0.45 * abs(a1 - b1) + 0.35 * abs(a2 - b2)

    inf = 1e18
    dp = [[inf] * m for _ in range(n)]
    bt = [[0] * m for _ in range(n)]  # 1:(i-1,j-1), 2:(i-2,j-1), 3:(i-1,j-2)
    dp[0][0] = dist(0, 0)
    # Band constraint around the diagonal so alignment stays globally monotonic and fast
    ratio = n / m
    band = max(40, int(max(n, m) * 0.30))

    for i in range(n):
        j_center = int(i / ratio)
        j_lo = max(0, j_center - band)
        j_hi = min(m - 1, j_center + band)
        for j in range(j_lo, j_hi + 1):
            if i == 0 and j == 0:
                continue
            d_ij = dist(i, j)
            best = inf
            move = 0
            # (i-1, j-1): speed 1.0x
            if i >= 1 and j >= 1 and dp[i - 1][j - 1] < inf:
                c = dp[i - 1][j - 1] + 2.0 * d_ij
                if c < best:
                    best, move = c, 1
            # (i-2, j-1): 2 src frames per 1 tgt frame (compress src 0.5x)
            if i >= 2 and j >= 1 and dp[i - 2][j - 1] < inf:
                c = dp[i - 2][j - 1] + 2.0 * dist(i - 1, j) + d_ij + 0.08
                if c < best:
                    best, move = c, 2
            # (i-1, j-2): 1 src frame per 2 tgt frames (stretch src 2.0x)
            if i >= 1 and j >= 2 and dp[i - 1][j - 2] < inf:
                c = dp[i - 1][j - 2] + 2.0 * dist(i, j - 1) + d_ij + 0.08
                if c < best:
                    best, move = c, 3
            dp[i][j] = best
            bt[i][j] = move

    # Backtrack from (n-1, m-1); if unreachable (extreme length ratio), pick best near end
    i, j = n - 1, m - 1
    if dp[i][j] >= inf * 0.5:
        best_end = inf
        for ci in range(max(0, n - 25), n):
            if dp[ci][m - 1] < best_end:
                best_end, i, j = dp[ci][m - 1], ci, m - 1
        for cj in range(max(0, m - 25), m):
            if dp[n - 1][cj] < best_end:
                best_end, i, j = dp[n - 1][cj], n - 1, cj

    path = [(i, j)]
    while i > 0 or j > 0:
        mv = bt[i][j]
        if mv == 1:
            i -= 1
            j -= 1
        elif mv == 2:
            i -= 2
            j -= 1
        elif mv == 3:
            i -= 1
            j -= 2
        else:
            if i > 0:
                i -= 1
            if j > 0:
                j -= 1
        path.append((i, j))
    path.reverse()
    return path


def compute_auto_plan(source, target_audio, hold_to=None, step_sec=0.95):
    """Automatically derive piecewise-smooth [src_sec, tgt_sec] anchors by aligning H3 audio to target audio."""
    src_vid_dur = duration(source, "v:0")
    tgt_aud_dur = duration(target_audio, "a:0")
    s_rms, s_lr, s_zcr, s_d, hop = extract_features(source)
    t_rms, t_lr, t_zcr, t_d, _ = extract_features(target_audio)

    s_start, s_end = active_speech_bounds(s_rms, hop)
    t_start, t_end = active_speech_bounds(t_rms, hop)
    s_end = min(s_end, src_vid_dur - 0.02)

    si0, si1 = int(round(s_start / hop)), min(len(s_lr), int(round(s_end / hop)))
    ti0, ti1 = int(round(t_start / hop)), min(len(t_lr), int(round(t_end / hop)))
    src_feats = list(zip(s_lr[si0:si1], s_zcr[si0:si1], s_d[si0:si1]))
    tgt_feats = list(zip(t_lr[ti0:ti1], t_zcr[ti0:ti1], t_d[ti0:ti1]))

    path = slope_constrained_dtw(src_feats, tgt_feats)
    # Build mapping tgt_time -> averaged src_time from DTW path
    by_j = {}
    for pi, pj in path:
        by_j.setdefault(pj, []).append(pi)
    tgt_pts = sorted(by_j.keys())
    mapped = [(s_start + (sum(by_j[pj]) / len(by_j[pj])) * hop, t_start + pj * hop) for pj in tgt_pts]

    # Sample smooth anchors every ~step_sec (keeps motion fluid and avoids frame jitter)
    span_t = max(0.2, t_end - t_start)
    n_segs = max(1, int(round(span_t / step_sec)))
    anchors = []

    if t_start >= 0.08:
        # Both have leading room: map 0 -> 0 cleanly
        anchors.append([0.0, 0.0])
        if s_start >= 0.06:
            anchors.append([round(s_start, 4), round(t_start, 4)])
        else:
            # Skip redundant near-zero anchor; start DTW right from 0
            pass
    else:
        # Target starts immediately at 0.0s; trim any H3 leading silence directly!
        anchors.append([round(s_start, 4), 0.0])

    for k in range(1, n_segs + 1):
        target_t = t_start + (span_t * k) / n_segs
        # Pick closest mapped point
        src_t, real_t = min(mapped, key=lambda pair: abs(pair[1] - target_t))
        if k == n_segs:
            src_t, real_t = s_end, t_end
        src_t = min(src_t, src_vid_dur - 0.01)
        prev_s, prev_t = anchors[-1]
        ds = src_t - prev_s
        dt = real_t - prev_t
        if ds > 0.05 and dt > 0.05:
            speed = dt / ds
            # Clamp extreme local speed to keep face motion completely natural
            if 0.52 <= speed <= 1.95:
                anchors.append([round(src_t, 4), round(real_t, 4)])

    # Ensure final speech end anchor is included cleanly
    if abs(anchors[-1][1] - t_end) > 0.08 and s_end > anchors[-1][0] + 0.05 and t_end > anchors[-1][1] + 0.05:
        anchors.append([round(s_end, 4), round(t_end, 4)])

    final_hold = float(hold_to) if hold_to is not None else max(tgt_aud_dur, anchors[-1][1])
    # If H3 still has natural post-speech breathing frames, play them at 1.0x instead of freezing!
    tail_need = final_hold - anchors[-1][1]
    tail_avail = (src_vid_dur - 0.01) - anchors[-1][0]
    if tail_need > 0.08 and tail_avail > 0.08:
        natural_tail = min(tail_need, tail_avail)
        anchors.append([round(anchors[-1][0] + natural_tail, 4), round(anchors[-1][1] + natural_tail, 4)])

    return {
        "anchors": anchors,
        "hold_to": round(max(final_hold, anchors[-1][1]), 4),
        "meta": {
            "source_video": str(source),
            "target_audio": str(target_audio),
            "src_speech": [round(s_start, 3), round(s_end, 3)],
            "tgt_speech": [round(t_start, 3), round(t_end, 3)],
        },
    }


def align(source, config, out, fps=None):
    if out.exists():
        raise ValueError("请选择新的输出路径。")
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
    speeds = []
    if len(intervals) > 1:
        graph.append(f"[0:v]split={len(intervals)}" + "".join(f"[s{i}]" for i in range(len(intervals))))
    for index, ((start, _), (end, _)) in enumerate(intervals):
        count = frames[index + 1] - frames[index]
        if end <= start or count < 1:
            raise ValueError("源视频锚点和目标帧必须依次前进。")
        span = count / fps
        speed = span / (end - start)
        speeds.append(speed)
        if not 0.45 <= speed <= 2.3:
            raise ValueError(f"第 {index + 1} 段变速幅度过大（{speed:.2f}x）。请先核对锚点或重做短片。")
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
    print(f"{out} (anchors={len(anchors)}, speed={min(speeds):.2f}x..{max(speeds):.2f}x, hold_to={hold_to:.2f}s)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="H3 生成的源视频（含内嵌参考音轨）")
    parser.add_argument("plan_or_output", type=Path, help="手动模式为 anchors.json，自动模式（带 --audio）为输出视频路径")
    parser.add_argument("output", nargs="?", type=Path, help="手动模式时的输出视频路径")
    parser.add_argument("--audio", type=Path, help="目标外部配音文件；传入后自动比对 H3 原音与目标配音做 DTW 口型对齐")
    parser.add_argument("--hold-to", type=float, help="可选对齐后视频目标总时长（秒），默认取外部配音时长")
    parser.add_argument("--step-sec", type=float, default=0.95, help="自动模式锚点间隔秒数（默认 0.95）")
    parser.add_argument("--save-anchors", type=Path, help="自动模式时将算出的 anchors.json 保存到此路径便于复查")
    parser.add_argument("--fps", type=float, help="可选输出帧率，默认自动读取源视频帧率")
    args = parser.parse_args()

    if args.audio:
        out_path = args.output or args.plan_or_output
        if args.output is not None:
            raise ValueError("使用 --audio 自动模式时，只需传 <源视频> <输出视频>，无需再传 anchors.json。")
        config = compute_auto_plan(args.source, args.audio, hold_to=args.hold_to, step_sec=args.step_sec)
        if args.save_anchors:
            args.save_anchors.parent.mkdir(parents=True, exist_ok=True)
            args.save_anchors.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        align(args.source, config, out_path, args.fps)
    else:
        if args.output is None:
            raise ValueError("请提供 <源视频> <anchors.json> <输出视频>，或使用 --audio 自动对齐。")
        config = json.loads(args.plan_or_output.read_text(encoding="utf-8"))
        align(args.source, config, args.output, args.fps)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"{error}")
