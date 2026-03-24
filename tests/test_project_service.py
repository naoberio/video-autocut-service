from __future__ import annotations

from pathlib import Path

from app.services.project_service import (
    create_project,
    get_project_music_file,
    get_project_output_file,
    load_project_state,
    save_uploaded_videos,
    update_music_settings,
    update_project_artifacts,
)


def test_create_project_creates_expected_directories(tmp_path: Path) -> None:
    state = create_project(tmp_path, project_id="proj_test")

    assert state.project_id == "proj_test"
    assert Path(state.project_dir).exists()
    assert Path(state.music_dir).exists()
    assert Path(state.videos_dir).exists()
    assert Path(state.output_dir).exists()
    assert Path(state.debug_dir).exists()


def test_save_uploaded_videos_persists_files(tmp_path: Path) -> None:
    create_project(tmp_path, project_id="proj_test")

    saved = save_uploaded_videos(tmp_path, "proj_test", [("clip.mp4", b"video-bytes")])

    assert len(saved) == 1
    assert Path(saved[0].saved_path).read_bytes() == b"video-bytes"


def test_update_music_settings_persists_state(tmp_path: Path) -> None:
    create_project(tmp_path, project_id="proj_test")
    music_path = tmp_path / "song.mp3"
    music_path.write_bytes(b"music")

    update_music_settings(
        tmp_path,
        "proj_test",
        music_path=music_path,
        trim_start_sec=12.5,
        trim_end_sec=38.0,
    )
    state = load_project_state(tmp_path, "proj_test")

    assert state.music_path == music_path.as_posix()
    assert state.music_trim_start_sec == 12.5
    assert state.music_trim_end_sec == 38.0


def test_get_project_music_file_returns_existing_file(tmp_path: Path) -> None:
    create_project(tmp_path, project_id="proj_test")
    music_path = tmp_path / "song.mp3"
    music_path.write_bytes(b"music")
    update_music_settings(tmp_path, "proj_test", music_path=music_path)

    resolved = get_project_music_file(tmp_path, "proj_test")

    assert resolved == music_path


def test_get_project_output_file_returns_existing_file(tmp_path: Path) -> None:
    create_project(tmp_path, project_id="proj_test")
    output_path = tmp_path / "edited.mp4"
    output_path.write_bytes(b"video")
    update_project_artifacts(tmp_path, "proj_test", output_path=output_path)

    resolved = get_project_output_file(tmp_path, "proj_test")

    assert resolved == output_path
