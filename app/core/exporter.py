from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional

from app.config import ExportConfig
from app.models.schemas import EditDecision, VideoSegment
from app.utils.ffmpeg_utils import FFmpegCommandError, FFmpegNotFound, add_music_track, concat_clips, cut_clip, ensure_ffmpeg
from app.utils.file_utils import ensure_dir
from app.utils.logger import get_logger


log = get_logger(__name__)

ProgressCallback = Callable[[float, str, str], None]


class ExportError(RuntimeError):
    pass


def _cut_all(
    decision: EditDecision,
    *,
    work_dir: Path,
    export_cfg: ExportConfig,
    progress_cb: Optional[ProgressCallback] = None,
) -> List[Path]:
    out_paths: List[Path] = []
    total = max(1, len(decision.timeline))
    for i, seg in enumerate(decision.timeline):
        if progress_cb:
            progress_cb(10.0 + (i / total) * 55.0, "cutting", f"クリップを書き出しています ({i + 1}/{total})")
        out_p = work_dir / f"cut_{i:04d}.mp4"
        cut_clip(
            Path(seg.source_path),
            start_sec=seg.start_sec,
            duration_sec=max(0.01, seg.duration_sec),
            output_path=out_p,
            reencode=export_cfg.reencode,
            aspect_mode=export_cfg.aspect_mode,
            output_fps=export_cfg.output_fps,
        )
        out_paths.append(out_p)
    if progress_cb:
        progress_cb(65.0, "cutting", "クリップ書き出しが完了しました")
    return out_paths


def _render_with_mode(
    decision: EditDecision,
    *,
    work_dir: Path,
    output_path: Path,
    music_path: Path,
    music_trim_start_sec: float,
    music_trim_end_sec: float | None,
    export_cfg: ExportConfig,
    progress_cb: Optional[ProgressCallback] = None,
) -> Path:
    effective_cfg = ExportConfig(
        reencode=export_cfg.reencode,
        audio_fade_out_sec=export_cfg.audio_fade_out_sec,
        music_volume=export_cfg.music_volume,
        aspect_mode=export_cfg.aspect_mode,
        output_fps=export_cfg.output_fps,
    )
    # When clips are already normalized during cutting, concat can safely stream-copy them.
    concat_reencode = False if effective_cfg.reencode else effective_cfg.reencode
    log.info("export: cutting %s segments (reencode=%s)", len(decision.timeline), effective_cfg.reencode)
    if progress_cb:
        progress_cb(5.0, "preparing", "書き出しの準備をしています")
    cuts = _cut_all(decision, work_dir=work_dir, export_cfg=effective_cfg, progress_cb=progress_cb)

    concat_path = work_dir / "concat_video.mp4"
    log.info("export: concatenating -> %s (reencode=%s)", concat_path.name, concat_reencode)
    if progress_cb:
        progress_cb(72.0, "concatenating", "動画を連結しています")
    concat_clips(cuts, output_path=concat_path, work_dir=work_dir, reencode=concat_reencode)

    log.info("export: adding music -> %s", output_path.name)
    if progress_cb:
        progress_cb(86.0, "muxing", "音声を合成しています")
    add_music_track(
        video_path=concat_path,
        music_path=music_path,
        output_path=output_path,
        reencode=effective_cfg.reencode,
        audio_fade_out_sec=effective_cfg.audio_fade_out_sec,
        music_volume=effective_cfg.music_volume,
        trim_start_sec=music_trim_start_sec,
        trim_end_sec=music_trim_end_sec,
    )
    if progress_cb:
        progress_cb(98.0, "finalizing", "保存の準備をしています")
    return output_path


def export_mp4(
    decision: EditDecision,
    output_path: Path,
    *,
    music_path: Path,
    music_trim_start_sec: float = 0.0,
    music_trim_end_sec: float | None = None,
    debug_dir: Path,
    export_cfg: ExportConfig,
    progress_cb: Optional[ProgressCallback] = None,
) -> Path:
    ensure_dir(output_path.parent)
    ensure_dir(debug_dir)

    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    work_dir = ensure_dir(debug_dir / f"render_{run_id}")

    try:
        ensure_ffmpeg()
    except FFmpegNotFound as e:
        raise ExportError(str(e)) from e

    if not decision.timeline:
        raise ExportError("timeline が空です（選択された区間がありません）")

    try:
        return _render_with_mode(
            decision,
            work_dir=work_dir,
            output_path=output_path,
            music_path=music_path,
            music_trim_start_sec=music_trim_start_sec,
            music_trim_end_sec=music_trim_end_sec,
            export_cfg=export_cfg,
            progress_cb=progress_cb,
        )
    except FFmpegCommandError as e:
        if export_cfg.reencode:
            raise ExportError(str(e)) from e

        log.warning("export with stream copy failed, retrying with reencode: %s", e)
        try:
            return _render_with_mode(
                decision,
                work_dir=work_dir,
                output_path=output_path,
                music_path=music_path,
                music_trim_start_sec=music_trim_start_sec,
                music_trim_end_sec=music_trim_end_sec,
                export_cfg=ExportConfig(
                    reencode=True,
                    audio_fade_out_sec=export_cfg.audio_fade_out_sec,
                    music_volume=export_cfg.music_volume,
                    aspect_mode=export_cfg.aspect_mode,
                    output_fps=export_cfg.output_fps,
                ),
                progress_cb=progress_cb,
            )
        except FFmpegCommandError as retry_error:
            raise ExportError(str(retry_error)) from retry_error


def dummy_export(decision: EditDecision, output_path: Path, *, reason: str = "export unavailable") -> Path:
    ensure_dir(output_path.parent)
    txt = output_path.with_suffix(".txt")
    lines = [f"DUMMY EXPORT ({reason})", f"target={decision.target_duration_sec}"]
    for i, seg in enumerate(decision.timeline):
        lines.append(f"{i:04d} {seg.source_path} {seg.start_sec:.3f}-{seg.end_sec:.3f}")
    txt.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return txt
