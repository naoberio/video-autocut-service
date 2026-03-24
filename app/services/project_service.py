from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Iterable, List, Optional

from app.models.api import ProjectState, ProjectVideoAsset, ProjectVideoEntry, VideoUploadResult
from app.services.storage_service import (
    StorageObjectNotFound,
    build_project_object_key,
    download_file,
    is_r2_enabled,
    upload_file,
)
from app.utils.ffmpeg_utils import probe_duration_seconds
from app.utils.file_utils import ensure_dir, list_video_files


PROJECTS_ROOT = Path(os.getenv("PROJECTS_ROOT", "workspace/projects"))
PROJECT_STATE_FILE = "project.json"


def get_projects_root(project_root: Path) -> Path:
    return ensure_dir((project_root / PROJECTS_ROOT).resolve())


def _project_dir(project_root: Path, project_id: str) -> Path:
    return get_projects_root(project_root) / project_id


def _state_path(project_root: Path, project_id: str) -> Path:
    return _project_dir(project_root, project_id) / PROJECT_STATE_FILE


def _state_object_key(project_id: str) -> str:
    return f"projects/{project_id}/{PROJECT_STATE_FILE}"


def _sync_file_to_storage(project_id: str, category: str, local_path: Path) -> Optional[str]:
    if not is_r2_enabled():
        return None
    return upload_file(local_path, build_project_object_key(project_id, category, local_path.name))


def _restore_from_storage(local_path: Path, object_key: Optional[str]) -> Optional[Path]:
    if local_path.exists():
        return local_path
    if not object_key or not is_r2_enabled():
        return None
    try:
        return download_file(object_key, local_path)
    except StorageObjectNotFound:
        return None


def create_project(project_root: Path, project_id: Optional[str] = None) -> ProjectState:
    project_id = project_id or f"proj_{uuid.uuid4().hex[:12]}"
    project_dir = ensure_dir(_project_dir(project_root, project_id))
    music_dir = ensure_dir(project_dir / "music")
    videos_dir = ensure_dir(project_dir / "videos")
    output_dir = ensure_dir(project_dir / "output")
    debug_dir = ensure_dir(project_dir / "debug")
    ensure_dir(project_dir / "timeline")

    state = ProjectState(
        project_id=project_id,
        access_token=uuid.uuid4().hex,
        project_dir=project_dir.as_posix(),
        music_dir=music_dir.as_posix(),
        videos_dir=videos_dir.as_posix(),
        output_dir=output_dir.as_posix(),
        debug_dir=debug_dir.as_posix(),
    )
    save_project_state(project_root, state)
    return state


def load_project_state(project_root: Path, project_id: str) -> ProjectState:
    state_path = _state_path(project_root, project_id)
    if not state_path.exists():
        if is_r2_enabled():
            restored = _restore_from_storage(state_path, _state_object_key(project_id))
            if restored is None:
                raise FileNotFoundError(f"project not found: {project_id}")
        else:
            raise FileNotFoundError(f"project not found: {project_id}")
    payload = json.loads(state_path.read_text(encoding="utf-8"))
    return ProjectState.model_validate(payload)


def save_project_state(project_root: Path, state: ProjectState) -> ProjectState:
    state_path = _state_path(project_root, state.project_id)
    ensure_dir(state_path.parent)
    state_path.write_text(
        json.dumps(state.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    if is_r2_enabled():
        upload_file(state_path, _state_object_key(state.project_id))
    return state


def update_music_settings(
    project_root: Path,
    project_id: str,
    *,
    music_path: Optional[Path] = None,
    trim_start_sec: Optional[float] = None,
    trim_end_sec: Optional[float] = None,
    music_volume: Optional[float] = None,
) -> ProjectState:
    state = load_project_state(project_root, project_id)
    if music_path is not None:
        state.music_path = music_path.as_posix()
        state.music_object_key = _sync_file_to_storage(project_id, "music", music_path)
    if trim_start_sec is not None:
        state.music_trim_start_sec = trim_start_sec
    if trim_end_sec is not None:
        state.music_trim_end_sec = trim_end_sec
    if music_volume is not None:
        state.music_volume = music_volume
    return save_project_state(project_root, state)


def update_project_artifacts(
    project_root: Path,
    project_id: str,
    *,
    output_path: Optional[Path] = None,
    preview_path: Optional[Path] = None,
    debug_json_path: Optional[Path] = None,
    timeline_path: Optional[Path] = None,
    report_path: Optional[Path] = None,
) -> ProjectState:
    state = load_project_state(project_root, project_id)
    if output_path is not None:
        state.latest_output_path = output_path.as_posix()
        state.latest_output_object_key = _sync_file_to_storage(project_id, "output", output_path)
    if preview_path is not None:
        state.latest_preview_path = preview_path.as_posix()
        state.latest_preview_object_key = _sync_file_to_storage(project_id, "preview", preview_path)
    if debug_json_path is not None:
        state.latest_debug_json_path = debug_json_path.as_posix()
        state.latest_debug_json_object_key = _sync_file_to_storage(project_id, "debug", debug_json_path)
    if timeline_path is not None:
        state.latest_timeline_path = timeline_path.as_posix()
        state.latest_timeline_object_key = _sync_file_to_storage(project_id, "timeline", timeline_path)
    if report_path is not None:
        state.latest_report_path = report_path.as_posix()
        state.latest_report_object_key = _sync_file_to_storage(project_id, "reports", report_path)
    return save_project_state(project_root, state)


def update_project_export_status(
    project_root: Path,
    project_id: str,
    *,
    status: Optional[str] = None,
    progress: Optional[float] = None,
    step: Optional[str] = None,
    message: Optional[str] = None,
) -> ProjectState:
    state = load_project_state(project_root, project_id)
    state.export_status = status
    state.export_progress = progress
    state.export_step = step
    state.export_message = message
    return save_project_state(project_root, state)


def update_project_music_fetch_status(
    project_root: Path,
    project_id: str,
    *,
    status: Optional[str] = None,
    progress: Optional[float] = None,
    step: Optional[str] = None,
    message: Optional[str] = None,
) -> ProjectState:
    state = load_project_state(project_root, project_id)
    state.music_fetch_status = status
    state.music_fetch_progress = progress
    state.music_fetch_step = step
    state.music_fetch_message = message
    return save_project_state(project_root, state)


def update_project_video_prefetch_status(
    project_root: Path,
    project_id: str,
    *,
    status: Optional[str] = None,
    progress: Optional[float] = None,
    step: Optional[str] = None,
    message: Optional[str] = None,
) -> ProjectState:
    state = load_project_state(project_root, project_id)
    state.video_prefetch_status = status
    state.video_prefetch_progress = progress
    state.video_prefetch_step = step
    state.video_prefetch_message = message
    return save_project_state(project_root, state)


def save_uploaded_videos(
    project_root: Path,
    project_id: str,
    files: Iterable[tuple[str, bytes]],
) -> List[VideoUploadResult]:
    state = load_project_state(project_root, project_id)
    videos_dir = Path(state.videos_dir)
    ensure_dir(videos_dir)

    saved: List[VideoUploadResult] = []
    for file_name, content in files:
        target = videos_dir / Path(file_name).name
        target.write_bytes(content)
        object_key = _sync_file_to_storage(project_id, "videos", target)
        duration_sec = probe_duration_seconds(target)
        state.uploaded_videos = [entry for entry in state.uploaded_videos if entry.file_name != target.name]
        state.uploaded_videos.append(
            ProjectVideoEntry(file_name=target.name, object_key=object_key, duration_sec=duration_sec)
        )
        saved.append(VideoUploadResult(file_name=target.name, saved_path=target.as_posix()))
    save_project_state(project_root, state)
    return saved


def save_project_timeline_file(project_root: Path, project_id: str, file_name: str, payload: str) -> Path:
    state = load_project_state(project_root, project_id)
    timeline_dir = ensure_dir(Path(state.project_dir) / "timeline")
    out_path = timeline_dir / Path(file_name).name
    out_path.write_text(payload, encoding="utf-8")
    update_project_artifacts(project_root, project_id, timeline_path=out_path)
    return out_path


def get_project_music_file(project_root: Path, project_id: str) -> Path:
    state = load_project_state(project_root, project_id)
    if not state.music_path:
        raise FileNotFoundError(f"music not set for project: {project_id}")

    music_path = Path(state.music_path)
    restored = _restore_from_storage(music_path, state.music_object_key)
    if restored is None:
        raise FileNotFoundError(f"music file not found for project: {project_id}")
    if not music_path.is_file():
        raise FileNotFoundError(f"music path is not a file for project: {project_id}")
    return music_path


def get_project_output_file(project_root: Path, project_id: str) -> Path:
    state = load_project_state(project_root, project_id)
    if not state.latest_output_path:
        raise FileNotFoundError(f"output not set for project: {project_id}")

    output_path = Path(state.latest_output_path)
    restored = _restore_from_storage(output_path, state.latest_output_object_key)
    if restored is None:
        raise FileNotFoundError(f"output file not found for project: {project_id}")
    if not output_path.is_file():
        raise FileNotFoundError(f"output path is not a file for project: {project_id}")
    return output_path


def get_project_preview_file(project_root: Path, project_id: str) -> Path:
    state = load_project_state(project_root, project_id)
    if not state.latest_preview_path:
        raise FileNotFoundError(f"preview not set for project: {project_id}")

    preview_path = Path(state.latest_preview_path)
    restored = _restore_from_storage(preview_path, state.latest_preview_object_key)
    if restored is None:
        raise FileNotFoundError(f"preview file not found for project: {project_id}")
    if not preview_path.is_file():
        raise FileNotFoundError(f"preview path is not a file for project: {project_id}")
    return preview_path


def get_project_video_file(project_root: Path, project_id: str, file_name: str) -> Path:
    state = load_project_state(project_root, project_id)
    safe_name = Path(file_name).name
    target = Path(state.videos_dir) / safe_name
    entry = next((item for item in state.uploaded_videos if item.file_name == safe_name), None)
    restored = _restore_from_storage(target, entry.object_key if entry else None)
    if restored is None and not target.exists():
        raise FileNotFoundError(f"video file not found for project: {project_id}/{safe_name}")
    if not target.is_file():
        raise FileNotFoundError(f"video path is not a file for project: {project_id}/{safe_name}")
    return target


def list_project_videos(project_root: Path, project_id: str) -> List[ProjectVideoAsset]:
    state = load_project_state(project_root, project_id)
    videos_dir = Path(state.videos_dir)
    assets: List[ProjectVideoAsset] = []
    if state.uploaded_videos:
        for entry in state.uploaded_videos:
            video_path = videos_dir / entry.file_name
            assets.append(
                ProjectVideoAsset(
                    file_name=entry.file_name,
                    path=video_path.as_posix(),
                    file_url=f"/api/projects/{project_id}/videos/{entry.file_name}/file",
                    duration_sec=entry.duration_sec,
                )
            )
        return assets

    for video_path in list_video_files(videos_dir):
        assets.append(
            ProjectVideoAsset(
                file_name=video_path.name,
                path=video_path.as_posix(),
                file_url=f"/api/projects/{project_id}/videos/{video_path.name}/file",
                duration_sec=probe_duration_seconds(video_path),
            )
        )
    return assets


def get_project_timeline_file(project_root: Path, project_id: str) -> Path:
    state = load_project_state(project_root, project_id)
    if not state.latest_timeline_path:
        raise FileNotFoundError(f"timeline not found for project: {project_id}")
    timeline_path = Path(state.latest_timeline_path)
    restored = _restore_from_storage(timeline_path, state.latest_timeline_object_key)
    if restored is None:
        raise FileNotFoundError(f"timeline file not found for project: {project_id}")
    return timeline_path


def ensure_project_media_local(project_root: Path, project_id: str) -> None:
    state = load_project_state(project_root, project_id)
    if state.music_path:
        get_project_music_file(project_root, project_id)
    for entry in state.uploaded_videos:
        get_project_video_file(project_root, project_id, entry.file_name)
