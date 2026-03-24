from __future__ import annotations

from pathlib import Path

from app.config import load_config


def test_load_config_smoke(tmp_path: Path) -> None:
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
                "  target_duration_sec: 12.0",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)
    assert cfg.editor.target_duration_sec == 12.0


def test_load_config_accepts_export_aspect_mode(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "log_level: INFO",
                "input_videos_dir: input/videos",
                "input_music_path: input/music/music.mp3",
                "output_dir: output",
                "debug_dir: debug",
                "export:",
                "  aspect_mode: vertical",
                "  output_fps: 30.0",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    cfg = load_config(cfg_path)

    assert cfg.export.aspect_mode == "vertical"
    assert cfg.export.output_fps == 30.0
