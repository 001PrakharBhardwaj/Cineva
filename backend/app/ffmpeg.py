"""The only place that starts FFmpeg."""
import subprocess
from pathlib import Path

import imageio_ffmpeg

EXE = imageio_ffmpeg.get_ffmpeg_exe()


class FFmpegError(RuntimeError):
    pass


def run(args: list, cwd: Path | None = None) -> str:
    """Run FFmpeg and return what it printed to standard output."""
    cmd = [EXE, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *map(str, args)]
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        raise FFmpegError(p.stderr.strip()[-1500:] or "FFmpeg failed without a message")
    return p.stdout
