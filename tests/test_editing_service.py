from __future__ import annotations

from pathlib import Path

from app.models.api import ProjectState
from app.services import editing_service


def test_build_project_config_uses_trim_range_for_target_duration(monkeypatch, tmp_path: Path) -> None:
    music_path = tmp_path / "song.mp3"
    music_path.write_bytes(b"music")
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "log_level: INFO",
                "input_videos_dir: input/videos",
                "input_music_path: input/music/music.mp3",
                "output_dir: output",
                "debug_dir: debug",
                "editor:",
                "  target_duration_sec: 30.0",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        editing_service,
        "load_project_state",
        lambda root, project_id: ProjectState(
            project_id=project_id,
            project_dir="/tmp/proj",
            music_dir="/tmp/proj/music",
            videos_dir="/tmp/proj/videos",
            output_dir="/tmp/proj/output",
            debug_dir="/tmp/proj/debug",
            music_path=music_path.as_posix(),
            music_trim_start_sec=12.5,
            music_trim_end_sec=72.5,
        ),
    )

    cfg = editing_service._build_project_config(tmp_path, "proj_test", config_path=cfg_path)

    assert cfg.editor.target_duration_sec == 60.0


def test_build_project_config_uses_full_music_duration_when_trim_end_is_unset(monkeypatch, tmp_path: Path) -> None:
    music_path = tmp_path / "song.mp3"
    music_path.write_bytes(b"music")
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "log_level: INFO",
                "input_videos_dir: input/videos",
                "input_music_path: input/music/music.mp3",
                "output_dir: output",
                "debug_dir: debug",
                "editor:",
                "  target_duration_sec: 30.0",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        editing_service,
        "load_project_state",
        lambda root, project_id: ProjectState(
            project_id=project_id,
            project_dir="/tmp/proj",
            music_dir="/tmp/proj/music",
            videos_dir="/tmp/proj/videos",
            output_dir="/tmp/proj/output",
            debug_dir="/tmp/proj/debug",
            music_path=music_path.as_posix(),
            music_trim_start_sec=5.0,
            music_trim_end_sec=None,
        ),
    )
    monkeypatch.setattr(editing_service, "probe_duration_seconds", lambda path: 65.0)

    cfg = editing_service._build_project_config(tmp_path, "proj_test", config_path=cfg_path)

    assert cfg.editor.target_duration_sec == 60.0
