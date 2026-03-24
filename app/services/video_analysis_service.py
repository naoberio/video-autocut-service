from __future__ import annotations

from pathlib import Path

from app.config import load_config
from app.core.video_analysis import compute_segment_features, split_into_segments
from app.services.project_service import list_project_videos
from app.services.project_service import update_project_video_prefetch_status
from app.utils.logger import get_logger


log = get_logger(__name__)


def precompute_project_video_features(
    project_root: Path,
    project_id: str,
    *,
    config_path: str = "config.yaml",
) -> None:
    try:
        update_project_video_prefetch_status(
            project_root,
            project_id,
            status="running",
            progress=0.0,
            step="video_analysis",
            message="動画素材を解析しています",
        )
        cfg = load_config((project_root / config_path).resolve())
        assets = list_project_videos(project_root, project_id)
        if not assets:
            update_project_video_prefetch_status(
                project_root,
                project_id,
                status="completed",
                progress=100.0,
                step="completed",
                message="解析対象の動画がありません",
            )
            return

        segments = []
        for asset in assets:
            segments.extend(split_into_segments(Path(asset.path), cfg.video))

        if not segments:
            update_project_video_prefetch_status(
                project_root,
                project_id,
                status="completed",
                progress=100.0,
                step="completed",
                message="解析対象の動画がありません",
            )
            return

        cache_dir = project_root / "workspace" / "projects" / project_id / "debug" / "video_feature_cache"
        compute_segment_features(
            segments,
            cfg.video,
            cache_dir=cache_dir,
            progress_cb=lambda progress, step, message: update_project_video_prefetch_status(
                project_root,
                project_id,
                status="running",
                progress=progress,
                step=step,
                message=message,
            ),
        )
        update_project_video_prefetch_status(
            project_root,
            project_id,
            status="completed",
            progress=100.0,
            step="completed",
            message="動画素材の先行解析が完了しました",
        )
        log.info("video_analysis: precomputed feature cache for %s", project_id)
    except Exception as exc:
        update_project_video_prefetch_status(
            project_root,
            project_id,
            status="completed",
            progress=100.0,
            step="completed",
            message="一部素材の先行解析をスキップしました",
        )
        log.warning("video_analysis precompute failed for %s: %s", project_id, exc)
