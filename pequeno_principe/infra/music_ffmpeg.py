import shutil

import imageio_ffmpeg


def ffmpeg_executable() -> str:
    return shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()


def ffmpeg_options(*, bitrate: int, volume: int, seek: float = 0) -> tuple[list[str], list[str]]:
    if bitrate <= 0 or not 0 <= volume <= 100 or seek < 0:
        raise ValueError("opções de áudio inválidas")
    before = ["-nostdin", "-threads", "1"]
    if seek:
        before += ["-ss", str(seek)]
    options = [
        "-vn",
        "-threads",
        "1",
        "-filter:a",
        f"volume={volume / 100:.2f}",
        "-c:a",
        "libopus",
        "-b:a",
        str(min(bitrate, 128_000)),
    ]
    return before, options
