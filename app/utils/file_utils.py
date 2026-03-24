from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Sequence


VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".mkv"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def list_files(dir_path: Path, exts: Sequence[str]) -> List[Path]:
    if not dir_path.exists():
        return []
    exts_set = {e.lower() for e in exts}
    return sorted(
        [
            p
            for p in dir_path.iterdir()
            if p.is_file()
            and not p.name.startswith(".")
            and not p.name.startswith("._")
            and p.suffix.lower() in exts_set
        ]
    )


def list_video_files(dir_path: Path) -> List[Path]:
    return list_files(dir_path, sorted(VIDEO_EXTS))


def list_audio_files(dir_path: Path) -> List[Path]:
    return list_files(dir_path, sorted(AUDIO_EXTS))


def as_posix_strs(paths: Iterable[Path]) -> List[str]:
    return [p.as_posix() for p in paths]
