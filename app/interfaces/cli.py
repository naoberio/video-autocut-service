from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from app.config import load_config, resolve_path
from app.core.engine import render_from_timeline, run_pipeline
from app.core.music_fetcher import MusicFetchError, fetch_music_from_url
from app.utils.logger import configure_logging


app = typer.Typer(add_completion=False, help="動画自動カット編集 MVP (ローカルCLI)")


@app.command()
def render(
    config: Path = typer.Option(Path("config.yaml"), "--config", "-c", exists=True, dir_okay=False),
    output_name: str = typer.Option("edited.mp4", "--output-name", "-o"),
    aspect_mode: Optional[str] = typer.Option(None, "--aspect-mode", help="horizontal / vertical"),
    music_path: Optional[str] = typer.Option(None, "--music", help="config.yaml の input_music_path を上書き"),
    music_url: Optional[str] = typer.Option(None, "--music-url", help="YouTube URL から音源を取得して利用"),
    music_start: Optional[float] = typer.Option(None, "--music-start", help="使用する音源の開始秒"),
    music_end: Optional[float] = typer.Option(None, "--music-end", help="使用する音源の終了秒"),
    videos_dir: Optional[str] = typer.Option(None, "--videos", help="config.yaml の input_videos_dir を上書き"),
    log_level: Optional[str] = typer.Option(None, "--log-level", help="INFO/DEBUG など"),
):
    """音楽と動画素材から、自動編集済みファイルを生成します。"""
    cfg = load_config(config)
    if log_level:
        cfg.log_level = log_level

    configure_logging(level=cfg.log_level)
    project_root = Path(".").resolve()
    if music_path and music_url:
        typer.echo("Error: --music と --music-url は同時に指定できません。")
        raise typer.Exit(code=1)
    if aspect_mode is not None and aspect_mode not in {"horizontal", "vertical"}:
        typer.echo("Error: --aspect-mode は horizontal または vertical を指定してください。")
        raise typer.Exit(code=1)
    if music_start is not None and music_start < 0:
        typer.echo("Error: --music-start は 0 以上で指定してください。")
        raise typer.Exit(code=1)
    if music_end is not None and music_end <= 0:
        typer.echo("Error: --music-end は 0 より大きい値で指定してください。")
        raise typer.Exit(code=1)
    if music_start is not None and music_end is not None and music_end <= music_start:
        typer.echo("Error: --music-end は --music-start より大きくしてください。")
        raise typer.Exit(code=1)
    if music_url:
        download_dir = resolve_path(project_root, cfg.music_download_dir)
        try:
            downloaded = fetch_music_from_url(url=music_url, download_dir=download_dir, output_name=output_name)
        except MusicFetchError as e:
            typer.echo(f"Error: {e}")
            raise typer.Exit(code=1)
        cfg.input_music_path = downloaded.as_posix()
        typer.echo(f"Fetched: {downloaded.as_posix()}")
    elif music_path:
        cfg.input_music_path = music_path
    if videos_dir:
        cfg.input_videos_dir = videos_dir
    if aspect_mode is not None:
        cfg.export.aspect_mode = aspect_mode
    if music_start is not None:
        cfg.audio.trim_start_sec = music_start
    if music_end is not None:
        cfg.audio.trim_end_sec = music_end

    rendered, debug_json, timeline_json, cut_report = run_pipeline(
        cfg=cfg,
        cfg_path=config.resolve(),
        project_root=project_root,
        output_name=output_name,
    )

    typer.echo(f"Output: {rendered.as_posix()}")
    typer.echo(f"Debug : {debug_json.as_posix()}")
    typer.echo(f"Timeline: {timeline_json.as_posix()}")
    typer.echo(f"Report: {cut_report.as_posix()}")


@app.command("fetch-music")
def fetch_music(
    url: str = typer.Option(..., "--url", help="YouTube URL"),
    config: Path = typer.Option(Path("config.yaml"), "--config", "-c", exists=True, dir_okay=False),
    output_name: Optional[str] = typer.Option(None, "--output-name", "-o", help="保存名のベース"),
    log_level: Optional[str] = typer.Option(None, "--log-level", help="INFO/DEBUG など"),
):
    """YouTube URL から音源を取得して downloads/music に保存します。"""
    cfg = load_config(config)
    if log_level:
        cfg.log_level = log_level

    configure_logging(level=cfg.log_level)
    project_root = Path(".").resolve()
    download_dir = resolve_path(project_root, cfg.music_download_dir)

    try:
        downloaded = fetch_music_from_url(url=url, download_dir=download_dir, output_name=output_name)
    except MusicFetchError as e:
        typer.echo(f"Error: {e}")
        raise typer.Exit(code=1)

    typer.echo(f"Downloaded: {downloaded.as_posix()}")


@app.command("render-from-timeline")
def render_from_timeline_command(
    timeline: Path = typer.Option(..., "--timeline", exists=True, dir_okay=False, help="timeline.json のパス"),
    config: Path = typer.Option(Path("config.yaml"), "--config", "-c", exists=True, dir_okay=False),
    output_name: str = typer.Option("edited.mp4", "--output-name", "-o"),
    aspect_mode: Optional[str] = typer.Option(None, "--aspect-mode", help="horizontal / vertical"),
    music_path: Optional[str] = typer.Option(None, "--music", help="config.yaml の input_music_path を上書き"),
    log_level: Optional[str] = typer.Option(None, "--log-level", help="INFO/DEBUG など"),
):
    """保存済み timeline.json を使って再レンダリングします。"""
    cfg = load_config(config)
    if log_level:
        cfg.log_level = log_level
    if aspect_mode is not None and aspect_mode not in {"horizontal", "vertical"}:
        typer.echo("Error: --aspect-mode は horizontal または vertical を指定してください。")
        raise typer.Exit(code=1)

    configure_logging(level=cfg.log_level)
    project_root = Path(".").resolve()
    if aspect_mode is not None:
        cfg.export.aspect_mode = aspect_mode

    rendered, saved_timeline = render_from_timeline(
        cfg=cfg,
        project_root=project_root,
        timeline_path=timeline.resolve(),
        output_name=output_name,
        music_path_override=music_path,
    )

    typer.echo(f"Output: {rendered.as_posix()}")
    typer.echo(f"Timeline: {saved_timeline.as_posix()}")


def run() -> None:
    app()
