from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Tuple

from app.config import AppConfig, resolve_path
from app.core.audio_analysis import analyze_audio, load_cached_audio_analysis, save_cached_audio_analysis
from app.core.editor import build_beat_plan, select_timeline
from app.core.exporter import ExportError, dummy_export, export_mp4
from app.core.scoring import score_segments
from app.core.timeline_schema import to_edit_decision, to_timeline_schema
from app.core.video_analysis import compute_segment_features, split_into_segments
from app.models.schemas import DebugBundle, TimelineSchema, path_str
from app.utils.ffmpeg_utils import can_read_media_file
from app.utils.file_utils import ensure_dir, list_video_files
from app.utils.logger import get_logger


log = get_logger(__name__)


class PipelineError(RuntimeError):
    pass


def _load_videos(videos_dir: Path) -> List[Path]:
    vids = list_video_files(videos_dir)
    if not vids:
        raise PipelineError(f"動画素材が見つかりません: {videos_dir.as_posix()}")
    readable_vids = [video_path for video_path in vids if can_read_media_file(video_path)]
    skipped = [video_path.name for video_path in vids if video_path not in readable_vids]
    for name in skipped:
        log.warning("skipping unreadable video file: %s", name)
    if not readable_vids:
        raise PipelineError(f"有効な動画素材が見つかりません: {videos_dir.as_posix()}")
    return readable_vids


def _make_segments(video_paths: List[Path], cfg: AppConfig) -> List:
    all_segments = []
    for vp in video_paths:
        segs = split_into_segments(vp, cfg.video)
        all_segments.extend(segs)
    if not all_segments:
        raise PipelineError("動画区間を生成できませんでした")
    return all_segments


def _save_debug_json(bundle: DebugBundle, debug_dir: Path) -> Path:
    ensure_dir(debug_dir)
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    out = debug_dir / f"debug_{run_id}.json"
    payload = bundle.model_dump(mode="json")
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def _save_timeline_json(*, decision, output_path: Path) -> Path:
    timeline = to_timeline_schema(decision)
    out = output_path.with_name(f"{output_path.stem}_timeline.json")
    out.write_text(json.dumps(timeline.model_dump(mode="json"), indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def _load_timeline_json(timeline_path: Path) -> TimelineSchema:
    payload = json.loads(timeline_path.read_text(encoding="utf-8"))
    return TimelineSchema.model_validate(payload)


def _save_cut_report(
    *,
    audio,
    decision,
    cfg: AppConfig,
    mode: str,
    output_path: Path,
    debug_dir: Path,
) -> Path:
    ensure_dir(debug_dir)
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    out = debug_dir / f"cut_report_{run_id}.txt"
    beat_plan = build_beat_plan(audio, cfg.editor)

    lines = [
        "CUT REPORT",
        f"mode: {mode}",
        f"audio_backend: {audio.meta.get('backend', 'unknown')}",
        f"bpm: {audio.bpm:.3f}",
        f"beat_grid_start_sec: {audio.meta.get('beat_grid_start_sec', 'n/a')}",
        f"selected_onset_profile: {audio.meta.get('selected_onset_profile', 'n/a')}",
        f"suggested_end_sec: {audio.meta.get('suggested_end_sec', 'n/a')}",
        f"beats_per_cut: {cfg.editor.beats_per_cut}",
        f"output: {output_path.as_posix()}",
        "",
        "[beat_times]",
    ]
    for idx, beat_time in enumerate(audio.beat_times[:64]):
        lines.append(f"{idx:03d}: {beat_time:.3f}")
    if len(audio.beat_times) > 64:
        lines.append(f"... total_beats={len(audio.beat_times)}")

    lines.append("")
    lines.append("[onset_peak_times]")
    onset_peak_times = [float(t) for t in audio.meta.get("onset_peak_times", []) if isinstance(t, (int, float))]
    for idx, onset_time in enumerate(onset_peak_times[:64]):
        lines.append(f"{idx:03d}: {onset_time:.3f}")
    if len(onset_peak_times) > 64:
        lines.append(f"... total_onset_peaks={len(onset_peak_times)}")

    onset_profile_reports = audio.meta.get("onset_profile_reports", [])
    if isinstance(onset_profile_reports, list) and onset_profile_reports:
        lines.append("")
        lines.append("[onset_profiles]")
        for item in onset_profile_reports:
            if not isinstance(item, dict):
                continue
            lines.append(
                "name={name} profile_score={profile_score} onset_count={onset_count} bpm={bpm} "
                "grid_start_sec={grid_start_sec} grid_source={grid_source}".format(
                    name=item.get("name", "unknown"),
                    profile_score=item.get("profile_score", "n/a"),
                    onset_count=item.get("onset_count", "n/a"),
                    bpm=item.get("bpm", "n/a"),
                    grid_start_sec=item.get("grid_start_sec", "n/a"),
                    grid_source=item.get("grid_source", "n/a"),
                )
            )

    lines.append("")
    lines.append("[planned_cuts]")
    for idx, (start_sec, end_sec, intensity) in enumerate(beat_plan):
        lines.append(
            f"{idx:03d}: timeline={start_sec:.3f}-{end_sec:.3f} "
            f"duration={end_sec - start_sec:.3f} intensity={intensity:.3f}"
        )

    lines.append("")
    lines.append("[selected_segments]")
    timeline_cursor = 0.0
    for idx, seg in enumerate(decision.timeline):
        planned = beat_plan[idx] if idx < len(beat_plan) else None
        if planned is None:
            planned_txt = "planned=n/a"
            delta_txt = ""
        else:
            planned_txt = f"planned={planned[0]:.3f}-{planned[1]:.3f}"
            delta_txt = f" delta={(seg.duration_sec - (planned[1] - planned[0])):.3f}"
        lines.append(
            f"{idx:03d}: timeline_start={timeline_cursor:.3f} {planned_txt} "
            f"actual_duration={seg.duration_sec:.3f}{delta_txt} "
            f"source={Path(seg.source_path).name} source_range={seg.start_sec:.3f}-{seg.end_sec:.3f}"
        )
        timeline_cursor += seg.duration_sec

    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def _build_output_path(output_dir: Path, output_name: str) -> Path:
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = ensure_dir(output_dir / run_id)

    raw_name = Path(output_name).name
    raw_path = Path(raw_name)
    suffix = raw_path.suffix or ".mp4"
    stem = raw_path.stem if raw_path.stem else "edited"
    file_name = f"{stem}_{run_id}{suffix}"
    return run_dir / file_name


def run_pipeline(
    *,
    cfg: AppConfig,
    cfg_path: Path,
    project_root: Path,
    output_name: str = "edited.mp4",
    progress_cb: Callable[[float, str, str], None] | None = None,
) -> Tuple[Path, Path, Path, Path]:
    music_path = resolve_path(project_root, cfg.input_music_path)
    videos_dir = resolve_path(project_root, cfg.input_videos_dir)
    output_dir = resolve_path(project_root, cfg.output_dir)
    debug_dir = resolve_path(project_root, cfg.debug_dir)

    ensure_dir(output_dir)
    ensure_dir(debug_dir)

    log.info("music=%s", music_path.name)
    log.info("videos_dir=%s", videos_dir.as_posix())

    # 1-3 audio
    if progress_cb:
        progress_cb(8.0, "audio_analysis", "音源を解析しています")
    audio_cache_dir = debug_dir / "audio_analysis_cache"
    audio = load_cached_audio_analysis(music_path, cfg.audio, cache_dir=audio_cache_dir)
    if audio is None:
        audio = analyze_audio(music_path, cfg.audio)
        save_cached_audio_analysis(music_path, cfg.audio, audio, cache_dir=audio_cache_dir)

    # 4 video -> segments
    if progress_cb:
        progress_cb(22.0, "video_loading", "動画素材を読み込んでいます")
    video_paths = _load_videos(videos_dir)
    segments = _make_segments(video_paths, cfg)

    # 5 features + score
    if progress_cb:
        progress_cb(40.0, "video_analysis", "動画素材を解析しています")
    feature_cache_dir = debug_dir / "video_feature_cache"
    features_by_id = compute_segment_features(
        segments,
        cfg.video,
        cache_dir=feature_cache_dir,
        progress_cb=(
            None
            if progress_cb is None
            else lambda progress, step, message: progress_cb(
                40.0 + (progress * 0.22),
                step,
                message,
            )
        ),
    )
    scores = score_segments(segments, features_by_id, cfg.scoring_weights)

    # 6 selection
    if progress_cb:
        progress_cb(62.0, "timeline_selection", "カットを選定しています")
    decision = select_timeline(audio, scores, cfg.editor)

    # 7 export
    if progress_cb:
        progress_cb(76.0, "exporting", "動画を書き出しています")
    out_path = _build_output_path(output_dir, output_name)
    mode = "full"
    try:
        rendered = export_mp4(
            decision,
            out_path,
            music_path=music_path,
            music_trim_start_sec=cfg.audio.trim_start_sec,
            music_trim_end_sec=cfg.audio.trim_end_sec,
            debug_dir=debug_dir,
            export_cfg=cfg.export,
            progress_cb=progress_cb,
        )
    except ExportError as e:
        log.warning("export failed -> dummy output: %s", e)
        mode = "dummy"
        rendered = dummy_export(decision, out_path, reason=str(e))

    # 8 debug json
    if progress_cb:
        progress_cb(96.0, "finalizing", "結果を保存しています")
    bundle = DebugBundle(
        config_path=cfg_path.as_posix(),
        audio=audio,
        segments=segments,
        scores=scores,
        decision=decision,
        output_path=rendered.as_posix(),
        mode=mode,
    )
    debug_json = _save_debug_json(bundle, debug_dir=debug_dir)
    timeline_json = _save_timeline_json(decision=decision, output_path=rendered)
    cut_report = _save_cut_report(
        audio=audio,
        decision=decision,
        cfg=cfg,
        mode=mode,
        output_path=rendered,
        debug_dir=debug_dir,
    )

    log.info(
        "done: output=%s debug=%s timeline=%s report=%s",
        rendered.as_posix(),
        debug_json.as_posix(),
        timeline_json.as_posix(),
        cut_report.as_posix(),
    )
    return rendered, debug_json, timeline_json, cut_report


def render_from_timeline(
    *,
    cfg: AppConfig,
    project_root: Path,
    timeline_path: Path,
    output_name: str = "edited.mp4",
    music_path_override: str | None = None,
    progress_cb: Callable[[float, str, str], None] | None = None,
) -> tuple[Path, Path]:
    music_path = (
        resolve_path(project_root, music_path_override) if music_path_override else resolve_path(project_root, cfg.input_music_path)
    )
    output_dir = resolve_path(project_root, cfg.output_dir)
    debug_dir = resolve_path(project_root, cfg.debug_dir)

    ensure_dir(output_dir)
    ensure_dir(debug_dir)

    timeline_schema = _load_timeline_json(timeline_path)
    decision = to_edit_decision(timeline_schema)
    if timeline_schema.actual_duration_sec + 1e-6 < timeline_schema.target_duration_sec:
        log.warning(
            "timeline shorter than target: actual=%.3fs target=%.3fs",
            timeline_schema.actual_duration_sec,
            timeline_schema.target_duration_sec,
        )

    out_path = _build_output_path(output_dir, output_name)
    try:
        rendered = export_mp4(
            decision,
            out_path,
            music_path=music_path,
            music_trim_start_sec=cfg.audio.trim_start_sec,
            music_trim_end_sec=cfg.audio.trim_end_sec,
            debug_dir=debug_dir,
            export_cfg=cfg.export,
            progress_cb=progress_cb,
        )
    except ExportError as e:
        log.warning("render-from-timeline export failed -> dummy output: %s", e)
        rendered = dummy_export(decision, out_path, reason=str(e))

    saved_timeline_path = _save_timeline_json(decision=decision, output_path=rendered)
    log.info(
        "done: output=%s timeline=%s",
        rendered.as_posix(),
        saved_timeline_path.as_posix(),
    )
    return rendered, saved_timeline_path
