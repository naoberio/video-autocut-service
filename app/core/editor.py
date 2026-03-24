from __future__ import annotations

import random
from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np

from app.config import EditorConfig
from app.models.schemas import AudioAnalysisResult, EditDecision, SegmentScore, VideoSegment
from app.utils.logger import get_logger


log = get_logger(__name__)


@dataclass(frozen=True)
class _BeatPlanItem:
    start_sec: float
    end_sec: float
    intensity: float  # 0..1


def _nearest_onset_time(
    target: float,
    *,
    onset_peak_times: List[float],
    window_sec: float,
    lower_bound: float,
    upper_bound: float,
) -> float:
    candidates = [
        onset_time
        for onset_time in onset_peak_times
        if abs(onset_time - target) <= window_sec and lower_bound <= onset_time <= upper_bound
    ]
    if not candidates:
        return target
    return min(candidates, key=lambda onset_time: abs(onset_time - target))


def _snap_plan_to_onsets(plan: List[_BeatPlanItem], onset_peak_times: List[float], cfg: EditorConfig) -> List[_BeatPlanItem]:
    if not plan or not onset_peak_times:
        return plan

    snapped: List[_BeatPlanItem] = []
    window_sec = 0.12
    for idx, item in enumerate(plan):
        prev_end = snapped[-1].end_sec if snapped else 0.0
        next_end_limit = plan[idx + 1].end_sec if idx + 1 < len(plan) else cfg.target_duration_sec

        snapped_start = _nearest_onset_time(
            item.start_sec,
            onset_peak_times=onset_peak_times,
            window_sec=window_sec,
            lower_bound=prev_end,
            upper_bound=max(prev_end, item.end_sec - cfg.min_segment_sec),
        )
        snapped_end = _nearest_onset_time(
            item.end_sec,
            onset_peak_times=onset_peak_times,
            window_sec=window_sec,
            lower_bound=snapped_start + cfg.min_segment_sec,
            upper_bound=max(snapped_start + cfg.min_segment_sec, next_end_limit),
        )

        if snapped_end - snapped_start < cfg.min_segment_sec:
            snapped_start = item.start_sec
            snapped_end = item.end_sec

        snapped.append(_BeatPlanItem(start_sec=snapped_start, end_sec=snapped_end, intensity=item.intensity))

    return snapped


def _build_beat_plan(audio: AudioAnalysisResult, cfg: EditorConfig) -> List[_BeatPlanItem]:
    beats = audio.beat_times
    excite = audio.excitement
    if len(beats) < 2:
        # dummy: 0.5s beats
        beats = list(np.arange(0.0, audio.duration_sec, 0.5).astype(float))
        excite = list(np.linspace(0.2, 1.0, len(beats)).astype(float))

    items: List[_BeatPlanItem] = []
    beat_step = max(1, int(cfg.beats_per_cut))
    i = 0
    while i + beat_step < len(beats):
        st = float(beats[i])
        if st >= cfg.target_duration_sec:
            break

        j = i + beat_step
        ed = min(float(beats[j]), cfg.target_duration_sec)
        slot_len = ed - st
        if slot_len < cfg.min_segment_sec:
            i += beat_step
            continue

        intensity_samples = []
        if excite:
            for excite_idx in range(i, min(j, len(excite))):
                intensity_samples.append(float(excite[excite_idx]))
        intensity = float(np.clip(np.mean(intensity_samples) if intensity_samples else 0.5, 0.0, 1.0))
        items.append(_BeatPlanItem(start_sec=st, end_sec=ed, intensity=intensity))
        i += beat_step

    # Ensure we have enough to cover target
    if not items:
        t = 0.0
        while t < cfg.target_duration_sec - 1e-6:
            items.append(_BeatPlanItem(start_sec=t, end_sec=min(cfg.target_duration_sec, t + 1.0), intensity=0.5))
            t += 1.0
    onset_peak_times = [float(t) for t in audio.meta.get("onset_peak_times", []) if isinstance(t, (int, float))]
    return _snap_plan_to_onsets(items, onset_peak_times, cfg)


def build_beat_plan(audio: AudioAnalysisResult, cfg: EditorConfig) -> List[tuple[float, float, float]]:
    return [(item.start_sec, item.end_sec, item.intensity) for item in _build_beat_plan(audio, cfg)]


def _rank_candidates(
    scores: List[SegmentScore],
    *,
    target_duration: float,
    desired_intensity: float,
    last_source: Optional[str],
    source_progress: dict[str, float],
    recent_sources: List[str],
    cfg: EditorConfig,
) -> List[Tuple[float, SegmentScore]]:
    # Intensity mapping: in hype sections, favor higher total_score.
    # In calm sections, allow mid-score segments too (to avoid monotony).
    if desired_intensity >= 0.66:
        base = [(s.total_score, s) for s in scores]
    elif desired_intensity <= 0.33:
        base = [(1.0 - abs(s.total_score - 0.55), s) for s in scores]
    else:
        base = [(1.0 - abs(s.total_score - 0.75), s) for s in scores]

    ranked: List[Tuple[float, SegmentScore]] = []
    for b, s in base:
        seg = s.segment
        if s.features.reject_reason is not None:
            continue
        max_available = max(0.0, seg.source_duration_sec - seg.start_sec)
        if max_available + 1e-6 < target_duration:
            continue
        v = float(b)
        start_position_score = float(np.clip(1.0 - (seg.start_sec / max(seg.source_duration_sec, 1e-6)), 0.0, 1.0))
        v *= 0.9 + 0.1 * start_position_score
        duration_gap = abs(seg.duration_sec - target_duration)
        duration_score = float(np.clip(1.0 - (duration_gap / max(target_duration, cfg.max_segment_sec, 1e-6)), 0.0, 1.0))
        v *= 0.7 + 0.3 * duration_score
        availability_ratio = max_available / max(target_duration, 1e-6)
        availability_score = float(np.clip(availability_ratio / max(1, cfg.max_blocks_per_source), 0.0, 1.0))
        v *= 0.85 + 0.15 * availability_score

        # Penalty: same source back-to-back or too frequent
        if last_source is not None and seg.source_path == last_source:
            v *= float(max(0.0, 1.0 - cfg.consecutive_same_source_penalty))
        if seg.source_path in recent_sources:
            v *= 0.85

        # Same source should preferably move forward in time to avoid loop-like jumps.
        last_end = source_progress.get(seg.source_path)
        if last_end is not None:
            if seg.start_sec + 1e-6 < last_end:
                v *= 0.35
            elif seg.start_sec <= last_end + cfg.max_segment_sec:
                v *= 1.05

        ranked.append((v, s))

    ranked.sort(key=lambda x: x[0], reverse=True)
    return ranked


def _fit_segment_to_slot(segment: VideoSegment, slot: _BeatPlanItem, cfg: EditorConfig) -> VideoSegment:
    target_duration = max(float(slot.end_sec - slot.start_sec), cfg.min_segment_sec)
    max_available = max(0.0, segment.source_duration_sec - segment.start_sec)
    if max_available + 1e-6 < target_duration:
        raise ValueError("segment does not have enough remaining duration for the beat slot")
    fitted_duration = target_duration
    fitted_end = min(segment.start_sec + fitted_duration, segment.source_duration_sec)
    return segment.model_copy(update={"end_sec": fitted_end})


def _dedupe_source_candidates(scores: List[SegmentScore], cfg: EditorConfig) -> List[SegmentScore]:
    deduped: List[SegmentScore] = []
    kept_by_source: dict[str, List[SegmentScore]] = {}

    for score in sorted(scores, key=lambda item: item.total_score, reverse=True):
        source_scores = kept_by_source.setdefault(score.segment.source_path, [])
        if any(
            abs(score.segment.start_sec - kept.segment.start_sec) < cfg.source_candidate_min_spacing_sec
            for kept in source_scores
        ):
            continue
        source_scores.append(score)
        deduped.append(score)

    return deduped


def select_timeline(audio: AudioAnalysisResult, scores: List[SegmentScore], cfg: EditorConfig) -> EditDecision:
    # Keep the user's target duration as the primary constraint.
    # `suggested_end_sec` is useful as a warning/debug hint, but should not silently
    # shrink the edit target and produce unexpectedly short outputs.
    effective_cfg = cfg

    plan = _build_beat_plan(audio, effective_cfg)
    if not scores:
        return EditDecision(timeline=[], chosen_scores=[], target_duration_sec=effective_cfg.target_duration_sec)

    # Pre-filter: keep top-N to speed up
    usable = [s for s in scores if s.total_score > 0.0 and s.features.reject_reason is None]
    usable.sort(key=lambda s: s.total_score, reverse=True)
    usable = _dedupe_source_candidates(usable, effective_cfg)
    usable = usable[: max(100, min(2000, len(usable)))]

    rng = random.Random(42)
    timeline: List[VideoSegment] = []
    chosen: List[SegmentScore] = []

    last_source: Optional[str] = None
    recent_sources: List[str] = []
    used_segment_ids = set()
    source_progress: dict[str, float] = {}

    i = 0
    while i < len(plan):
        item = plan[i]
        if item.end_sec > effective_cfg.target_duration_sec + 1e-6:
            break

        available = [s for s in usable if s.segment.segment_id not in used_segment_ids]
        if not available:
            break

        ranked = _rank_candidates(
            available,
            target_duration=item.end_sec - item.start_sec,
            desired_intensity=item.intensity,
            last_source=last_source,
            source_progress=source_progress,
            recent_sources=recent_sources[-effective_cfg.recent_window :],
            cfg=effective_cfg,
        )
        if not ranked:
            break

        # Keep slight variation, but only among near-best candidates.
        best_value = ranked[0][0]
        candidate_pool = [item for item in ranked[:5] if item[0] >= best_value * 0.995]
        if not candidate_pool:
            candidate_pool = [ranked[0]]
        _, picked = candidate_pool[0] if len(candidate_pool) == 1 else candidate_pool[rng.randint(0, len(candidate_pool) - 1)]
        try:
            fitted_segment = _fit_segment_to_slot(picked.segment, item, effective_cfg)
        except ValueError:
            break
        fitted_score = picked.model_copy(update={"segment": fitted_segment})

        timeline.append(fitted_segment)
        chosen.append(fitted_score)
        used_segment_ids.add(picked.segment.segment_id)

        last_source = picked.segment.source_path
        source_progress[picked.segment.source_path] = fitted_segment.end_sec
        recent_sources.append(picked.segment.source_path)
        if len(recent_sources) > max(10, effective_cfg.recent_window * 3):
            recent_sources = recent_sources[-max(10, effective_cfg.recent_window * 3) :]
        i += 1

    if not timeline:
        # Fallback: just take the best segment
        valid_scores = [
            s
            for s in scores
            if s.features.reject_reason is None and s.segment.source_duration_sec >= effective_cfg.min_segment_sec
        ]
        if valid_scores:
            best = max(valid_scores, key=lambda s: s.total_score)
            timeline = [best.segment]
            chosen = [best]

    if timeline:
        last_seg = timeline[-1]
        available_tail = max(0.0, last_seg.source_duration_sec - last_seg.end_sec)
        extra_hold = min(effective_cfg.end_hold_sec, available_tail)
        if extra_hold > 0:
            extended_seg = last_seg.model_copy(update={"end_sec": last_seg.end_sec + extra_hold})
            timeline[-1] = extended_seg
            if chosen:
                chosen[-1] = chosen[-1].model_copy(update={"segment": extended_seg})

    log.info("timeline: segments=%s approx_duration=%.2fs", len(timeline), sum(s.duration_sec for s in timeline))
    return EditDecision(timeline=timeline, chosen_scores=chosen, target_duration_sec=effective_cfg.target_duration_sec)
