"""超长视频：下载后按固定时长切段，交给 Gemini 文件接口逐段直读。"""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path

logger = logging.getLogger("ytdigest")


def download_and_split(
    url: str,
    work_dir: Path,
    segment_minutes: int = 30,
    max_segments: int = 8,
    proxy: str | None = None,
    height: int = 480,
) -> tuple[list[Path], int]:
    """下载视频并切段，返回 (分段文件列表, 视频总秒数)。"""
    import yt_dlp  # 延迟导入：未安装 yt-dlp 时不影响其余功能

    work_dir.mkdir(parents=True, exist_ok=True)
    opts = {
        "outtmpl": str(work_dir / "long-%(id)s.%(ext)s"),
        "format": f"bv*[height<={height}]+ba/b[height<={height}]/b",
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "merge_output_format": "mp4",
        "retries": 2,
    }
    if proxy:
        opts["proxy"] = proxy
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        src = Path(ydl.prepare_filename(info))
    if not src.exists():
        candidates = sorted(work_dir.glob("long-*.mp4"))
        if not candidates:
            raise RuntimeError("下载失败：未找到视频文件")
        src = candidates[0]

    duration = int(float(info.get("duration") or 0))
    seg_sec = max(60, segment_minutes * 60)
    if duration:
        total = max(1, (duration + seg_sec - 1) // seg_sec)
    else:
        total = max_segments
    total = min(total, max_segments)
    if duration and duration > seg_sec * max_segments:
        logger.info(
            "    视频 %d 分钟，超过 %d 段上限，仅处理前 %d 分钟",
            duration // 60, max_segments, max_segments * segment_minutes,
        )

    segments: list[Path] = []
    try:
        for stale in work_dir.glob("seg-*.mp4"):
            stale.unlink(missing_ok=True)
        for i in range(total):
            seg = work_dir / f"seg-{i:02d}.mp4"
            cmd = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-ss", str(i * seg_sec), "-i", str(src), "-t", str(seg_sec),
                "-c", "copy", "-avoid_negative_ts", "make_zero", str(seg),
            ]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0 or not seg.exists():
                raise RuntimeError(f"切段失败：{result.stderr[-200:]}")
            segments.append(seg)
    finally:
        src.unlink(missing_ok=True)
    return segments, duration
