from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from app.interfaces.cli import app


runner = CliRunner()


def test_render_rejects_music_and_music_url_together() -> None:
    result = runner.invoke(
        app,
        [
            "render",
            "--config",
            "config.yaml",
            "--music",
            "input/music/music.mp3",
            "--music-url",
            "https://example.com/song",
        ],
    )

    assert result.exit_code == 1
    assert "--music と --music-url" in result.stdout


def test_render_music_url_fetches_then_runs_pipeline(monkeypatch, tmp_path: Path) -> None:
    downloaded = tmp_path / "downloaded.mp3"
    downloaded.write_text("dummy", encoding="utf-8")
    captured = {}

    def fake_fetch_music_from_url(*, url: str, download_dir: Path, output_name: str | None = None) -> Path:
        captured["url"] = url
        captured["download_dir"] = download_dir
        captured["output_name"] = output_name
        return downloaded

    def fake_run_pipeline(*, cfg, cfg_path, project_root, output_name):
        captured["music_path"] = cfg.input_music_path
        captured["cfg_path"] = cfg_path
        captured["project_root"] = project_root
        captured["render_output_name"] = output_name
        return tmp_path / "out.mp4", tmp_path / "debug.json", tmp_path / "timeline.json", tmp_path / "report.txt"

    monkeypatch.setattr("app.interfaces.cli.fetch_music_from_url", fake_fetch_music_from_url)
    monkeypatch.setattr("app.interfaces.cli.run_pipeline", fake_run_pipeline)

    result = runner.invoke(
        app,
        [
            "render",
            "--config",
            "config.yaml",
            "--music-url",
            "https://example.com/song",
            "--output-name",
            "movie.mp4",
        ],
    )

    assert result.exit_code == 0
    assert "Fetched:" in result.stdout
    assert captured["url"] == "https://example.com/song"
    assert captured["music_path"] == downloaded.as_posix()
    assert captured["render_output_name"] == "movie.mp4"


def test_render_accepts_music_trim_range(monkeypatch, tmp_path: Path) -> None:
    captured = {}

    def fake_run_pipeline(*, cfg, cfg_path, project_root, output_name):
        captured["trim_start_sec"] = cfg.audio.trim_start_sec
        captured["trim_end_sec"] = cfg.audio.trim_end_sec
        return tmp_path / "out.mp4", tmp_path / "debug.json", tmp_path / "timeline.json", tmp_path / "report.txt"

    monkeypatch.setattr("app.interfaces.cli.run_pipeline", fake_run_pipeline)

    result = runner.invoke(
        app,
        [
            "render",
            "--config",
            "config.yaml",
            "--music-start",
            "12.5",
            "--music-end",
            "38.0",
        ],
    )

    assert result.exit_code == 0
    assert captured["trim_start_sec"] == 12.5
    assert captured["trim_end_sec"] == 38.0


def test_render_accepts_aspect_mode_override(monkeypatch, tmp_path: Path) -> None:
    captured = {}

    def fake_run_pipeline(*, cfg, cfg_path, project_root, output_name):
        captured["aspect_mode"] = cfg.export.aspect_mode
        return tmp_path / "out.mp4", tmp_path / "debug.json", tmp_path / "timeline.json", tmp_path / "report.txt"

    monkeypatch.setattr("app.interfaces.cli.run_pipeline", fake_run_pipeline)

    result = runner.invoke(
        app,
        [
            "render",
            "--config",
            "config.yaml",
            "--aspect-mode",
            "vertical",
        ],
    )

    assert result.exit_code == 0
    assert captured["aspect_mode"] == "vertical"


def test_render_from_timeline_runs_manual_render(monkeypatch, tmp_path: Path) -> None:
    timeline_path = tmp_path / "timeline.json"
    timeline_path.write_text("{}", encoding="utf-8")
    captured = {}

    def fake_render_from_timeline(*, cfg, project_root, timeline_path, output_name, music_path_override):
        captured["project_root"] = project_root
        captured["timeline_path"] = timeline_path
        captured["output_name"] = output_name
        captured["music_path_override"] = music_path_override
        return tmp_path / "out.mp4", tmp_path / "saved_timeline.json"

    monkeypatch.setattr("app.interfaces.cli.render_from_timeline", fake_render_from_timeline)

    result = runner.invoke(
        app,
        [
            "render-from-timeline",
            "--config",
            "config.yaml",
            "--timeline",
            timeline_path.as_posix(),
            "--music",
            "input/music/music.mp3",
            "--output-name",
            "manual.mp4",
        ],
    )

    assert result.exit_code == 0
    assert captured["timeline_path"] == timeline_path.resolve()
    assert captured["output_name"] == "manual.mp4"
    assert captured["music_path_override"] == "input/music/music.mp3"
    assert "Output:" in result.stdout


def test_render_rejects_invalid_aspect_mode() -> None:
    result = runner.invoke(
        app,
        [
            "render",
            "--config",
            "config.yaml",
            "--aspect-mode",
            "square",
        ],
    )

    assert result.exit_code == 1
    assert "--aspect-mode" in result.stdout
