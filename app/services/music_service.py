from __future__ import annotations

from pathlib import Path

from app.core.music_fetcher import fetch_music_from_url
from app.services.project_service import (
    load_project_state,
    update_music_settings,
    update_project_music_fetch_status,
)


def fetch_project_music(
    project_root: Path,
    project_id: str,
    *,
    url: str,
    output_name: str | None = None,
):
    state = load_project_state(project_root, project_id)
    download_dir = Path(state.music_dir)
    update_project_music_fetch_status(
        project_root,
        project_id,
        status="running",
        progress=2.0,
        step="preparing",
        message="音源取得を開始しています",
    )
    try:
        downloaded = fetch_music_from_url(
            url=url,
            download_dir=download_dir,
            output_name=output_name,
            progress_cb=lambda progress, step, message: update_project_music_fetch_status(
                project_root,
                project_id,
                status="running",
                progress=progress,
                step=step,
                message=message,
            ),
        )
    except Exception as exc:
        update_project_music_fetch_status(
            project_root,
            project_id,
            status="failed",
            progress=None,
            step="failed",
            message=str(exc),
        )
        raise

    update_music_settings(project_root, project_id, music_path=downloaded)
    return update_project_music_fetch_status(
        project_root,
        project_id,
        status="completed",
        progress=100.0,
        step="completed",
        message="音源の保存が完了しました",
    )
