export interface ProjectState {
  project_id: string;
  access_token?: string | null;
  project_dir: string;
  music_dir: string;
  videos_dir: string;
  output_dir: string;
  debug_dir: string;
  music_path?: string;
  music_trim_start_sec?: number;
  music_trim_end_sec?: number;
  music_volume?: number;
  latest_output_path?: string;
  latest_preview_path?: string;
  latest_debug_json_path?: string;
  latest_timeline_path?: string;
  latest_report_path?: string;
  export_status?: string;
  export_progress?: number | null;
  export_step?: string | null;
  export_message?: string | null;
  music_fetch_status?: string | null;
  music_fetch_progress?: number | null;
  music_fetch_step?: string | null;
  music_fetch_message?: string | null;
  video_prefetch_status?: string | null;
  video_prefetch_progress?: number | null;
  video_prefetch_step?: string | null;
  video_prefetch_message?: string | null;
}

export interface CreateProjectRequest {
  project_id?: string;
}

export interface MusicFetchRequest {
  url: string;
  output_name?: string;
}

export interface MusicRangeRequest {
  trim_start_sec?: number;
  trim_end_sec?: number;
  music_volume?: number;
}

export interface AutoEditRequest {
  config_path?: string;
  output_name?: string;
  aspect_mode?: string;
}

export interface TimelineRenderRequest {
  config_path?: string;
  output_name?: string;
  aspect_mode?: string;
  music_path?: string;
}

export interface SaveTimelineRequest {
  timeline: TimelineSchema;
  file_name?: string;
}

export interface VideoUploadResult {
  file_name: string;
  saved_path: string;
}

export interface ProjectResponse {
  project: ProjectState;
}

export interface AutoEditResponse {
  project: ProjectState;
  timeline: TimelineSchema;
  warnings: string[];
}

export interface TimelineResponse {
  project: ProjectState;
  timeline: TimelineSchema;
}

export interface UploadVideosResponse {
  project: ProjectState;
  files: VideoUploadResult[];
}

export interface ProjectVideoAsset {
  file_name: string;
  path: string;
  file_url: string;
  duration_sec?: number | null;
}

export interface ProjectVideosResponse {
  project: ProjectState;
  videos: ProjectVideoAsset[];
}

export interface MusicInfoResponse {
  project_id: string;
  audio_url: string;
  file_name: string;
  trim_start_sec: number;
  trim_end_sec: number | null;
  duration_sec: number;
  music_volume: number;
}

export interface AudioAnalysisResult {
  music_path: string;
  sample_rate: number;
  duration_sec: number;
  bpm: number;
  beat_times: number[];
  excitement: number[];
  meta: Record<string, unknown>;
}

export interface VideoSegment {
  segment_id: string;
  source_path: string;
  start_sec: number;
  end_sec: number;
  source_duration_sec: number;
}

export interface SegmentFeatures {
  motion_score: number;
  face_score: number;
  brightness_score: number;
  sharpness_score: number;
  stability_score: number;
  contrast_score: number;
  exposure_score: number;
  shake_score: number;
  transition_score: number;
  black_ratio: number;
  white_ratio: number;
  reject_reason?: string;
}

export interface SegmentScore {
  segment: VideoSegment;
  features: SegmentFeatures;
  total_score: number;
}

export interface EditDecision {
  timeline: VideoSegment[];
  chosen_scores: SegmentScore[];
  target_duration_sec: number;
}

export interface TimelineClip {
  clip_id: string;
  source_segment_id: string;
  source_path: string;
  source_start_sec: number;
  source_end_sec: number;
  source_duration_sec: number;
  timeline_start_sec: number;
  timeline_end_sec: number;
  duration_sec: number;
  auto_selected: boolean;
}

export interface TimelineSchema {
  target_duration_sec: number;
  actual_duration_sec: number;
  clips: TimelineClip[];
}

export interface DebugBundle {
  config_path: string;
  audio: AudioAnalysisResult;
  segments: VideoSegment[];
  scores: SegmentScore[];
  decision: EditDecision;
  output_path: string;
  mode: "full" | "dummy";
}
