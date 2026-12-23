"""The only place that starts FFmpeg."""
import subprocess
from pathlib import Path
from typing import Callable

import imageio_ffmpeg

EXE = imageio_ffmpeg.get_ffmpeg_exe()

# While a job runs, the pipeline sets this to a check that is true once the user has pressed Stop.
# Every FFmpeg it starts, from any thread, is then ended within a moment.
should_stop: Callable[[], bool] | None = None


class FFmpegError(RuntimeError):
    pass


class Stopped(Exception):
    """The user stopped the job."""


def run(args: list, cwd: Path | None = None, stoppable: bool = True) -> str:
    """Run FFmpeg and return what it printed to standard output."""
    cmd = [EXE, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *map(str, args)]
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    while True:
        try:
            out, err = p.communicate(timeout=0.3)
            break
        except subprocess.TimeoutExpired:
            check = should_stop
            if stoppable and check is not None and check():
                p.kill()
                p.communicate()
                raise Stopped()
    if p.returncode:
        raise FFmpegError(err.strip()[-1500:] or "FFmpeg failed without a message")
    return out
