from __future__ import annotations

from pathlib import Path

from app.core.music_fetcher import build_download_base_path


def test_build_download_base_path_uses_download_dir_and_stem(tmp_path: Path) -> None:
    output = build_download_base_path(tmp_path, output_name="trip_song.mp3")

    assert output.parent == tmp_path
    assert output.name.startswith("trip_song_")


def test_build_download_base_path_falls_back_to_default_name(tmp_path: Path) -> None:
    output = build_download_base_path(tmp_path)

    assert output.parent == tmp_path
    assert output.name.startswith("youtube_music_")
