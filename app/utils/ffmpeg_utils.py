from __future__ import annotations

import json
import shlex
import subprocess
from pathlib import Path
from typing import List, Optional

from app.utils.logger import get_logger


log = get_logger(__name__)


class FFmpegNotFound(RuntimeError):
    pass


class FFmpegCommandError(RuntimeError):
    pass


def _run(cmd: List[str]) -> subprocess.CompletedProcess[str]:
    log.debug("ffmpeg_cmd=%s", " ".join(shlex.quote(c) for c in cmd))
    return subprocess.run(cmd, check=False, text=True, capture_output=True)


def ensure_ffmpeg() -> None:
    # ffmpeg の存在チェック。無ければ FFmpegNotFound を投げて、上位でダミー出力にフォールバックさせる。
    try:
        proc = _run(["ffmpeg", "-version"])
    except FileNotFoundError:
        raise FFmpegNotFound(
            "ffmpeg が見つかりません。インストールされていない環境なので、本来は mp4 を出力できません。"
        )
    if proc.returncode != 0:
        raise FFmpegNotFound(
            "ffmpeg が見つかりません。インストールされていない環境なので、本来は mp4 を出力できません。"
        )

    # ffprobe は無くても動くようにしているので、ここでは存在チェックしない。


def probe_duration_seconds(video_path: Path) -> Optional[float]:
    try:
        proc = _run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "json",
                video_path.as_posix(),
            ]
        )
    except FileNotFoundError:
        # ffprobe 自体が存在しない場合は、呼び出し側でダミー尺にフォールバックする
        log.warning("ffprobe not found -> falling back to dummy duration for %s", video_path.name)
        return None
    if proc.returncode != 0:
        log.warning("ffprobe failed: %s", proc.stderr.strip())
        return None
    try:
        payload = json.loads(proc.stdout)
        dur = float(payload["format"]["duration"])
        if dur > 0:
            return dur
    except Exception:
        return None
    return None


def can_read_media_file(media_path: Path) -> bool:
    try:
        proc = _run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "json",
                media_path.as_posix(),
            ]
        )
    except FileNotFoundError:
        return True
    if proc.returncode != 0:
        log.warning("ffprobe rejected media file %s: %s", media_path.name, proc.stderr.strip())
        return False
    return True


def build_normalize_video_filter(*, aspect_mode: str, output_fps: float) -> str:
    if aspect_mode == "vertical":
        width, height = 1080, 1920
    else:
        width, height = 1920, 1080
    fps_expr = f"{output_fps:.6f}".rstrip("0").rstrip(".")
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,"
        f"fps={fps_expr},setsar=1,"
        "colorspace=all=bt709:iall=bt709:fast=1,"
        "format=yuv420p"
    )


def cut_clip(
    input_path: Path,
    start_sec: float,
    duration_sec: float,
    output_path: Path,
    *,
    reencode: bool = False,
    aspect_mode: str = "horizontal",
    output_fps: float = 30000 / 1001,
) -> None:
    # Fast path: stream copy (keyframe accuracy is not guaranteed but OK for MVP).
    if not reencode:
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start_sec:.3f}",
            "-t",
            f"{duration_sec:.3f}",
            "-i",
            input_path.as_posix(),
            "-map",
            "0:v:0",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-dn",
            "-sn",
            "-an",
            "-c",
            "copy",
            output_path.as_posix(),
        ]
    else:
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            input_path.as_posix(),
            "-ss",
            f"{start_sec:.3f}",
            "-t",
            f"{duration_sec:.3f}",
            "-map",
            "0:v:0",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-dn",
            "-sn",
            "-an",
            "-vf",
            build_normalize_video_filter(aspect_mode=aspect_mode, output_fps=output_fps),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-color_range",
            "tv",
            "-movflags",
            "+faststart",
            output_path.as_posix(),
        ]

    proc = _run(cmd)
    if proc.returncode != 0:
        raise FFmpegCommandError(f"ffmpeg cut failed: {proc.stderr.strip()}")


def concat_clips(inputs: List[Path], output_path: Path, *, work_dir: Path, reencode: bool = False) -> None:
    # concat demuxer requires a list file
    list_path = work_dir / "concat_list.txt"
    lines = []
    for p in inputs:
        # Needs escaping for quotes; simplest is absolute POSIX path + single quotes.
        path_txt = p.as_posix()
        path_txt = path_txt.replace("'", "'\\''")
        lines.append(f"file '{path_txt}'")
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if not reencode:
        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            list_path.as_posix(),
            "-map",
            "0:v:0",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-dn",
            "-sn",
            "-an",
            "-c",
            "copy",
            output_path.as_posix(),
        ]
    else:
        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            list_path.as_posix(),
            "-map",
            "0:v:0",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-dn",
            "-sn",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-color_range",
            "tv",
            "-movflags",
            "+faststart",
            output_path.as_posix(),
        ]

    proc = _run(cmd)
    if proc.returncode != 0:
        raise FFmpegCommandError(f"ffmpeg concat failed: {proc.stderr.strip()}")


def add_music_track(
    video_path: Path,
    music_path: Path,
    output_path: Path,
    *,
    reencode: bool = False,
    audio_fade_out_sec: float = 0.0,
    music_volume: float = 1.0,
    trim_start_sec: float = 0.0,
    trim_end_sec: Optional[float] = None,
) -> None:
    video_duration = probe_duration_seconds(video_path)
    trim_start_sec = max(0.0, float(trim_start_sec))
    trimmed_duration: Optional[float] = None
    if trim_end_sec is not None:
        trimmed_duration = max(0.0, float(trim_end_sec) - trim_start_sec)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        video_path.as_posix(),
        "-stream_loop",
        "-1",
    ]

    if trim_start_sec > 0:
        cmd.extend(["-ss", f"{trim_start_sec:.3f}"])
    if trimmed_duration is not None and trimmed_duration > 0:
        cmd.extend(["-t", f"{trimmed_duration:.3f}"])

    cmd.extend(
        [
        "-i",
        music_path.as_posix(),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-shortest",
        "-map_metadata",
        "-1",
        "-map_chapters",
        "-1",
        "-dn",
        "-sn",
        ]
    )

    audio_filters: list[str] = []
    if music_volume != 1.0:
        audio_filters.append(f"volume={max(0.0, float(music_volume)):.3f}")
    if audio_fade_out_sec > 0 and video_duration and video_duration > audio_fade_out_sec:
        fade_start = max(0.0, video_duration - audio_fade_out_sec)
        audio_filters.append(f"afade=t=out:st={fade_start:.3f}:d={audio_fade_out_sec:.3f}")
    if audio_filters:
        cmd.extend(["-af", ",".join(audio_filters)])

    if reencode:
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "20",
                "-pix_fmt",
                "yuv420p",
                "-colorspace",
                "bt709",
                "-color_primaries",
                "bt709",
                "-color_trc",
                "bt709",
                "-color_range",
                "tv",
            ]
        )
    else:
        cmd.extend(["-c:v", "copy"])

    cmd.extend(
        [
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            output_path.as_posix(),
        ]
    )

    proc = _run(cmd)
    if proc.returncode != 0:
        raise FFmpegCommandError(f"ffmpeg add music failed: {proc.stderr.strip()}")


def make_preview_video(
    input_path: Path,
    output_path: Path,
    *,
    width: int = 540,
    video_bitrate: str = "900k",
    audio_bitrate: str = "96k",
) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        input_path.as_posix(),
        "-vf",
        f"scale='min({width},iw)':'-2':flags=lanczos",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "28",
        "-maxrate",
        video_bitrate,
        "-bufsize",
        "1800k",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        audio_bitrate,
        "-movflags",
        "+faststart",
        output_path.as_posix(),
    ]

    proc = _run(cmd)
    if proc.returncode != 0:
        raise FFmpegCommandError(f"ffmpeg preview render failed: {proc.stderr.strip()}")
