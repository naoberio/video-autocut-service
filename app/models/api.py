from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field

from app.models.schemas import TimelineSchema


class ProjectState(BaseModel):
    project_id: str
    access_token: Optional[str] = None
    project_dir: str
    music_dir: str
    videos_dir: str
    output_dir: str
    debug_dir: str
    music_path: Optional[str] = None
    music_object_key: Optional[str] = None
    music_trim_start_sec: Optional[float] = None
    music_trim_end_sec: Optional[float] = None
    music_volume: float = 1.0
    latest_output_path: Optional[str] = None
    latest_output_object_key: Optional[str] = None
    latest_preview_path: Optional[str] = None
    latest_preview_object_key: Optional[str] = None
    latest_debug_json_path: Optional[str] = None
    latest_debug_json_object_key: Optional[str] = None
    latest_timeline_path: Optional[str] = None
    latest_timeline_object_key: Optional[str] = None
    latest_report_path: Optional[str] = None
    latest_report_object_key: Optional[str] = None
    export_status: Optional[str] = None
    export_progress: Optional[float] = None
    export_step: Optional[str] = None
    export_message: Optional[str] = None
    music_fetch_status: Optional[str] = None
    music_fetch_progress: Optional[float] = None
    music_fetch_step: Optional[str] = None
    music_fetch_message: Optional[str] = None
    video_prefetch_status: Optional[str] = None
    video_prefetch_progress: Optional[float] = None
    video_prefetch_step: Optional[str] = None
    video_prefetch_message: Optional[str] = None
    uploaded_videos: List["ProjectVideoEntry"] = Field(default_factory=list)


class ProjectVideoEntry(BaseModel):
    file_name: str
    object_key: Optional[str] = None
    duration_sec: Optional[float] = None


class CreateProjectRequest(BaseModel):
    project_id: Optional[str] = None


class MusicFetchRequest(BaseModel):
    url: str
    output_name: Optional[str] = None


class MusicRangeRequest(BaseModel):
    trim_start_sec: Optional[float] = None
    trim_end_sec: Optional[float] = None
    music_volume: Optional[float] = None


class MusicInfoResponse(BaseModel):
    project_id: str
    audio_url: str
    file_name: str
    trim_start_sec: float = 0.0
    trim_end_sec: Optional[float] = None
    duration_sec: Optional[float] = None
    music_volume: float = 1.0


class AutoEditRequest(BaseModel):
    config_path: str = "config.yaml"
    output_name: str = "edited.mp4"
    aspect_mode: Optional[str] = None


class TimelineRenderRequest(BaseModel):
    config_path: str = "config.yaml"
    output_name: str = "edited.mp4"
    aspect_mode: Optional[str] = None
    music_path: Optional[str] = None


class SaveTimelineRequest(BaseModel):
    timeline: TimelineSchema
    file_name: str = "timeline.json"


class VideoUploadResult(BaseModel):
    file_name: str
    saved_path: str


class ProjectVideoAsset(BaseModel):
    file_name: str
    path: str
    file_url: str
    duration_sec: Optional[float] = None


class ProjectResponse(BaseModel):
    project: ProjectState


class AutoEditResponse(BaseModel):
    project: ProjectState
    timeline: TimelineSchema
    warnings: List[str] = Field(default_factory=list)


class TimelineResponse(BaseModel):
    project: ProjectState
    timeline: TimelineSchema


class UploadVideosResponse(BaseModel):
    project: ProjectState
    files: List[VideoUploadResult] = Field(default_factory=list)


class ProjectVideosResponse(BaseModel):
    project: ProjectState
    videos: List[ProjectVideoAsset] = Field(default_factory=list)
