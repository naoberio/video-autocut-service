from __future__ import annotations

import mimetypes
import os
from pathlib import Path
from typing import List, Optional

from fastapi import BackgroundTasks, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.core.music_fetcher import MusicFetchError
from app.models.api import MusicInfoResponse
from app.models.api import (
    AutoEditRequest,
    AutoEditResponse,
    CreateProjectRequest,
    ProjectVideosResponse,
    MusicFetchRequest,
    MusicRangeRequest,
    ProjectResponse,
    SaveTimelineRequest,
    TimelineRenderRequest,
    TimelineResponse,
    UploadVideosResponse,
)
from app.utils.ffmpeg_utils import probe_duration_seconds
from app.services.editing_service import auto_edit_project, render_project_from_saved_timeline, save_manual_timeline
from app.services.audio_analysis_service import precompute_project_audio_analysis
from app.services.music_service import fetch_project_music
from app.services.video_analysis_service import precompute_project_video_features
from app.services.project_service import (
    create_project,
    get_project_music_file,
    get_project_output_file,
    get_project_preview_file,
    get_project_video_file,
    list_project_videos,
    load_project_state,
    save_uploaded_videos,
    update_music_settings,
    update_project_export_status,
)
from app.services.timeline_service import load_project_timeline


def _raise_api_error(error: Exception) -> None:
    if isinstance(error, MusicFetchError):
        raise HTTPException(status_code=error.status_code, detail=error.to_response_detail()) from error
    if isinstance(error, FileNotFoundError):
        raise HTTPException(status_code=404, detail={"error": "not_found", "message": str(error)}) from error
    raise HTTPException(status_code=500, detail={"error": "internal_error", "message": str(error)}) from error


def _is_disallowed_video_upload_name(file_name: str) -> bool:
    return Path(file_name).name.lower().startswith("edited_") and Path(file_name).suffix.lower() == ".mp4"


def _cors_allow_origins() -> List[str]:
    raw = os.getenv("ALLOWED_ORIGINS", "")
    configured = [origin.strip() for origin in raw.split(",") if origin.strip()]
    defaults = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    return list(dict.fromkeys([*defaults, *configured]))


def _cors_allow_origin_regex() -> str:
    configured = os.getenv("ALLOWED_ORIGIN_REGEX", "").strip()
    if configured:
        return configured
    return (
        r"^https?://("
        r"(10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[0-1])(?:\.\d{1,3}){2})"
        r"|([a-z0-9-]+\.trycloudflare\.com)"
        r"|([a-z0-9-]+\.vercel\.app)"
        r")(:\d+)?$"
    )


def create_api_app() -> FastAPI:
    app = FastAPI(title="video_autocut_service API", version="0.1.0")

    # Add CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_allow_origins(),
        allow_origin_regex=_cors_allow_origin_regex(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def project_root() -> Path:
        return Path(".").resolve()

    def authorize_project(project_id: str, project_token: Optional[str]) -> None:
        try:
            state = load_project_state(project_root(), project_id)
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        if state.access_token and project_token != state.access_token:
            raise HTTPException(
                status_code=403,
                detail={"error": "forbidden", "message": "このプロジェクトへアクセスできません"},
            )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/projects", response_model=ProjectResponse)
    def create_project_endpoint(request: CreateProjectRequest) -> ProjectResponse:
        state = create_project(project_root(), project_id=request.project_id)
        return ProjectResponse(project=state)

    @app.get("/api/projects/{project_id}", response_model=ProjectResponse)
    def get_project_endpoint(project_id: str, x_project_token: Optional[str] = Header(default=None)) -> ProjectResponse:
        authorize_project(project_id, x_project_token)
        try:
            state = load_project_state(project_root(), project_id)
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        return ProjectResponse(project=state)

    @app.post("/api/projects/{project_id}/music/fetch", response_model=ProjectResponse)
    def fetch_music_endpoint(
        project_id: str,
        request: MusicFetchRequest,
        x_project_token: Optional[str] = Header(default=None),
    ) -> ProjectResponse:
        authorize_project(project_id, x_project_token)
        try:
            state = fetch_project_music(project_root(), project_id, url=request.url, output_name=request.output_name)
        except Exception as e:
            _raise_api_error(e)
        return ProjectResponse(project=state)

    @app.patch("/api/projects/{project_id}/music-range", response_model=ProjectResponse)
    def update_music_range_endpoint(
        project_id: str,
        request: MusicRangeRequest,
        background_tasks: BackgroundTasks,
        x_project_token: Optional[str] = Header(default=None),
    ) -> ProjectResponse:
        authorize_project(project_id, x_project_token)
        trim_start_sec = request.trim_start_sec
        if trim_start_sec is None:
            try:
                current_state = load_project_state(project_root(), project_id)
                trim_start_sec = current_state.music_trim_start_sec or 0.0
            except FileNotFoundError as e:
                raise HTTPException(status_code=404, detail=str(e)) from e

        if request.trim_end_sec is not None and request.trim_end_sec <= trim_start_sec:
            raise HTTPException(status_code=400, detail="trim_end_sec must be greater than trim_start_sec")
        if request.music_volume is not None and request.music_volume < 0:
            raise HTTPException(status_code=400, detail="music_volume must be greater than or equal to 0")
        try:
            state = update_music_settings(
                project_root(),
                project_id,
                trim_start_sec=request.trim_start_sec,
                trim_end_sec=request.trim_end_sec,
                music_volume=request.music_volume,
            )
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        background_tasks.add_task(precompute_project_audio_analysis, project_root(), project_id)
        return ProjectResponse(project=state)

    @app.get("/api/projects/{project_id}/music/file")
    def get_music_file_endpoint(
        project_id: str,
        x_project_token: Optional[str] = Header(default=None),
        project_token: Optional[str] = None,
    ) -> FileResponse:
        authorize_project(project_id, x_project_token or project_token)
        try:
            music_path = get_project_music_file(project_root(), project_id)
        except FileNotFoundError as e:
            message = str(e)
            if "music not set" in message:
                raise HTTPException(
                    status_code=404,
                    detail={"error": "music_not_set", "message": message},
                ) from e
            raise HTTPException(
                status_code=404,
                detail={"error": "music_file_not_found", "message": message},
            ) from e
        except Exception as e:
            _raise_api_error(e)

        return FileResponse(
            path=music_path,
            media_type=mimetypes.guess_type(music_path.name)[0] or "application/octet-stream",
            filename=music_path.name,
        )

    @app.get("/api/projects/{project_id}/output/file")
    def get_output_file_endpoint(
        project_id: str,
        x_project_token: Optional[str] = Header(default=None),
        project_token: Optional[str] = None,
    ) -> FileResponse:
        authorize_project(project_id, x_project_token or project_token)
        try:
            output_path = get_project_output_file(project_root(), project_id)
        except FileNotFoundError as e:
            message = str(e)
            if "output not set" in message:
                raise HTTPException(
                    status_code=404,
                    detail={"error": "output_not_set", "message": message},
                ) from e
            raise HTTPException(
                status_code=404,
                detail={"error": "output_file_not_found", "message": message},
            ) from e
        except Exception as e:
            _raise_api_error(e)

        return FileResponse(
            path=output_path,
            media_type="video/mp4",
            filename=output_path.name,
        )

    @app.get("/api/projects/{project_id}/preview/file")
    def get_preview_file_endpoint(
        project_id: str,
        x_project_token: Optional[str] = Header(default=None),
        project_token: Optional[str] = None,
    ) -> FileResponse:
        authorize_project(project_id, x_project_token or project_token)
        try:
            preview_path = get_project_preview_file(project_root(), project_id)
        except FileNotFoundError as e:
            message = str(e)
            if "preview not set" in message:
                raise HTTPException(
                    status_code=404,
                    detail={"error": "preview_not_set", "message": message},
                ) from e
            raise HTTPException(
                status_code=404,
                detail={"error": "preview_file_not_found", "message": message},
            ) from e
        except Exception as e:
            _raise_api_error(e)

        return FileResponse(
            path=preview_path,
            media_type="video/mp4",
            filename=preview_path.name,
        )

    @app.get("/api/projects/{project_id}/music", response_model=MusicInfoResponse)
    def get_music_info_endpoint(project_id: str, x_project_token: Optional[str] = Header(default=None)) -> MusicInfoResponse:
        authorize_project(project_id, x_project_token)
        try:
            state = load_project_state(project_root(), project_id)
            music_path = get_project_music_file(project_root(), project_id)
        except FileNotFoundError as e:
            message = str(e)
            if "music not set" in message:
                raise HTTPException(
                    status_code=404,
                    detail={"error": "music_not_set", "message": message},
                ) from e
            raise HTTPException(
                status_code=404,
                detail={"error": "music_file_not_found", "message": message},
            ) from e
        except Exception as e:
            _raise_api_error(e)

        return MusicInfoResponse(
            project_id=project_id,
            audio_url=f"/api/projects/{project_id}/music/file",
            file_name=music_path.name,
            trim_start_sec=state.music_trim_start_sec or 0.0,
            trim_end_sec=state.music_trim_end_sec,
            duration_sec=probe_duration_seconds(music_path),
            music_volume=state.music_volume,
        )

    @app.post("/api/projects/{project_id}/videos", response_model=UploadVideosResponse)
    async def upload_videos_endpoint(
        project_id: str,
        background_tasks: BackgroundTasks,
        files: List[UploadFile] = File(...),
        x_project_token: Optional[str] = Header(default=None),
    ) -> UploadVideosResponse:
        authorize_project(project_id, x_project_token)
        blocked_names = [file.filename or "upload.bin" for file in files if _is_disallowed_video_upload_name(file.filename or "upload.bin")]
        if blocked_names:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "invalid_upload",
                    "message": "このアプリで書き出した動画は素材として追加できません",
                    "detail": ", ".join(blocked_names),
                },
            )
        try:
            payloads = [(file.filename or "upload.bin", await file.read()) for file in files]
            saved = save_uploaded_videos(project_root(), project_id, payloads)
            state = load_project_state(project_root(), project_id)
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        background_tasks.add_task(precompute_project_video_features, project_root(), project_id)
        return UploadVideosResponse(project=state, files=saved)

    @app.get("/api/projects/{project_id}/videos", response_model=ProjectVideosResponse)
    def get_project_videos_endpoint(project_id: str, x_project_token: Optional[str] = Header(default=None)) -> ProjectVideosResponse:
        authorize_project(project_id, x_project_token)
        try:
            state = load_project_state(project_root(), project_id)
            videos = list_project_videos(project_root(), project_id)
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        return ProjectVideosResponse(project=state, videos=videos)

    @app.get("/api/projects/{project_id}/videos/{file_name}/file")
    def get_project_video_file_endpoint(
        project_id: str,
        file_name: str,
        x_project_token: Optional[str] = Header(default=None),
        project_token: Optional[str] = None,
    ) -> FileResponse:
        authorize_project(project_id, x_project_token or project_token)
        try:
            video_path = get_project_video_file(project_root(), project_id, file_name)
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        return FileResponse(
            path=video_path,
            media_type="video/mp4",
            filename=video_path.name,
        )

    @app.post("/api/projects/{project_id}/auto-edit", response_model=AutoEditResponse)
    def auto_edit_endpoint(
        project_id: str,
        request: AutoEditRequest,
        x_project_token: Optional[str] = Header(default=None),
    ) -> AutoEditResponse:
        authorize_project(project_id, x_project_token)
        try:
            return auto_edit_project(
                project_root(),
                project_id,
                config_path=Path(request.config_path),
                output_name=request.output_name,
                aspect_mode=request.aspect_mode,
            )
        except Exception as e:
            _raise_api_error(e)

    @app.get("/api/projects/{project_id}/timeline", response_model=TimelineResponse)
    def get_timeline_endpoint(project_id: str, x_project_token: Optional[str] = Header(default=None)) -> TimelineResponse:
        authorize_project(project_id, x_project_token)
        try:
            state = load_project_state(project_root(), project_id)
            timeline = load_project_timeline(project_root(), project_id)
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        return TimelineResponse(project=state, timeline=timeline)

    @app.put("/api/projects/{project_id}/timeline", response_model=TimelineResponse)
    def save_timeline_endpoint(
        project_id: str,
        request: SaveTimelineRequest,
        x_project_token: Optional[str] = Header(default=None),
    ) -> TimelineResponse:
        authorize_project(project_id, x_project_token)
        try:
            state = save_manual_timeline(
                project_root(),
                project_id,
                timeline=request.timeline,
                file_name=request.file_name,
            )
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        return TimelineResponse(project=state, timeline=request.timeline)

    @app.post("/api/projects/{project_id}/timeline/render", response_model=AutoEditResponse)
    def render_from_timeline_endpoint(
        project_id: str,
        request: TimelineRenderRequest,
        x_project_token: Optional[str] = Header(default=None),
    ) -> AutoEditResponse:
        authorize_project(project_id, x_project_token)
        try:
            return render_project_from_saved_timeline(
                project_root(),
                project_id,
                config_path=Path(request.config_path),
                output_name=request.output_name,
                aspect_mode=request.aspect_mode,
                music_path=request.music_path,
            )
        except Exception as e:
            _raise_api_error(e)

    @app.post("/api/projects/{project_id}/timeline/render/start", response_model=ProjectResponse)
    def start_render_from_timeline_endpoint(
        project_id: str,
        request: TimelineRenderRequest,
        background_tasks: BackgroundTasks,
        x_project_token: Optional[str] = Header(default=None),
    ) -> ProjectResponse:
        authorize_project(project_id, x_project_token)
        state = update_project_export_status(
            project_root(),
            project_id,
            status="running",
            progress=2.0,
            step="preparing",
            message="書き出しの準備をしています",
        )
        background_tasks.add_task(
            render_project_from_saved_timeline,
            project_root(),
            project_id,
            config_path=Path(request.config_path),
            output_name=request.output_name,
            aspect_mode=request.aspect_mode,
            music_path=request.music_path,
        )
        return ProjectResponse(project=state)

    return app


app = create_api_app()
