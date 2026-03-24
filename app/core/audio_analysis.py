from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from app.config import AudioAnalysisConfig
from app.models.schemas import AudioAnalysisResult
from app.utils.logger import get_logger


log = get_logger(__name__)


def _audio_cache_key(music_path: Path, cfg: AudioAnalysisConfig) -> str:
    stat = music_path.stat()
    raw = "|".join(
        [
            music_path.resolve().as_posix(),
            str(int(stat.st_mtime_ns)),
            str(stat.st_size),
            str(int(cfg.sample_rate)),
            str(int(cfg.hop_length)),
            f"{float(cfg.trim_start_sec):.4f}",
            f"{float(cfg.trim_end_sec):.4f}" if cfg.trim_end_sec is not None else "none",
            f"{float(cfg.min_suggested_end_sec):.4f}",
            str(bool(cfg.enable_onset_profile_selection)),
        ]
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def load_cached_audio_analysis(
    music_path: Path,
    cfg: AudioAnalysisConfig,
    *,
    cache_dir: Optional[Path] = None,
) -> Optional[AudioAnalysisResult]:
    if cache_dir is None:
        return None

    cache_path = cache_dir / f"{_audio_cache_key(music_path, cfg)}.json"
    if not cache_path.exists():
        return None

    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        log.info("audio_analysis: cache hit (%s)", music_path.name)
        return AudioAnalysisResult.model_validate(payload)
    except Exception as exc:
        log.warning("audio analysis cache load failed for %s: %s", music_path.name, exc)
        return None


def save_cached_audio_analysis(
    music_path: Path,
    cfg: AudioAnalysisConfig,
    result: AudioAnalysisResult,
    *,
    cache_dir: Optional[Path] = None,
) -> None:
    if cache_dir is None:
        return

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / f"{_audio_cache_key(music_path, cfg)}.json"
    cache_path.write_text(
        json.dumps(result.model_dump(mode="json"), ensure_ascii=False),
        encoding="utf-8",
    )


@dataclass(frozen=True)
class _LibrosaBackend:
    librosa: object


@dataclass(frozen=True)
class _OnsetProfile:
    name: str
    pre_max: int
    post_max: int
    pre_avg: int
    post_avg: int
    delta: float
    wait: int
    backtrack: bool = False


def _try_import_librosa() -> Optional[_LibrosaBackend]:
    try:
        import librosa  # type: ignore

        return _LibrosaBackend(librosa=librosa)
    except Exception as e:
        log.warning("librosa import failed -> dummy audio analysis: %s", e)
        return None


def _dummy_beats(duration_sec: float, bpm: float = 120.0) -> Tuple[float, List[float], List[float]]:
    beat_interval = 60.0 / max(1e-6, bpm)
    beats = list(np.arange(0.0, max(0.0, duration_sec), beat_interval).astype(float))
    # Excitement: a gentle ramp + periodic accents
    if len(beats) == 0:
        return bpm, [], []
    t = np.linspace(0.0, 1.0, len(beats))
    excite = (0.3 + 0.7 * t + 0.2 * np.sin(2 * np.pi * 4 * t)).clip(0.0, 1.0)
    return bpm, beats, excite.astype(float).tolist()


def _nearest_time(target: float, candidates: List[float], *, window_sec: float) -> Optional[float]:
    matched = [candidate for candidate in candidates if abs(candidate - target) <= window_sec]
    if not matched:
        return None
    return min(matched, key=lambda candidate: abs(candidate - target))


def _build_regular_beat_grid(
    *,
    bpm: float,
    duration_sec: float,
    grid_start_sec: float,
) -> Tuple[List[float], float, str]:
    if bpm <= 0:
        bpm = 120.0
    beat_interval_sec = 60.0 / bpm
    if beat_interval_sec <= 0:
        beat_interval_sec = 0.5

    beat_times: List[float] = []
    current = grid_start_sec
    while current <= duration_sec + 1e-6:
        beat_times.append(float(current))
        current += beat_interval_sec

    if len(beat_times) < 2:
        beat_times = [0.0, min(duration_sec, beat_interval_sec)]
        return beat_times, 0.0, "fallback_grid"

    return beat_times, grid_start_sec, "candidate_phase"


def _generate_bpm_candidates(*, base_bpm: float, local_tempi: np.ndarray) -> List[float]:
    candidates: set[float] = set()

    def add_candidate(value: float) -> None:
        if 40.0 <= value <= 240.0:
            candidates.add(round(float(value), 3))

    if base_bpm > 0:
        for ratio in (0.5, 2.0 / 3.0, 0.75, 1.0, 4.0 / 3.0, 1.5, 2.0):
            add_candidate(base_bpm * ratio)

    if local_tempi.size > 0:
        finite_tempi = local_tempi[np.isfinite(local_tempi)]
        if finite_tempi.size > 0:
            for percentile in (10, 25, 50, 75, 90):
                add_candidate(float(np.percentile(finite_tempi, percentile)))

            rounded = np.round(finite_tempi).astype(int)
            values, counts = np.unique(rounded, return_counts=True)
            order = np.argsort(counts)[::-1]
            for idx in order[:5]:
                add_candidate(float(values[idx]))

    if not candidates:
        candidates.add(120.0)
    return sorted(candidates)


def _estimate_bpm_candidates_from_onsets(onset_peak_times: List[float]) -> List[float]:
    if len(onset_peak_times) < 4:
        return []

    onset_times = np.asarray(onset_peak_times, dtype=float)
    deltas = np.diff(onset_times)
    deltas = deltas[np.isfinite(deltas)]
    deltas = deltas[(deltas >= 0.08) & (deltas <= 1.5)]
    if deltas.size == 0:
        return []

    candidates: set[float] = set()

    def add_candidate(value: float) -> None:
        if 40.0 <= value <= 240.0:
            candidates.add(round(float(value), 3))

    for percentile in (10, 25, 50, 75, 90):
        base_delta = float(np.percentile(deltas, percentile))
        for multiple in (1.0, 2.0, 4.0):
            beat_delta = base_delta * multiple
            if beat_delta <= 0:
                continue
            add_candidate(60.0 / beat_delta)

    rounded = np.round(deltas, 3)
    values, counts = np.unique(rounded, return_counts=True)
    order = np.argsort(counts)[::-1]
    for idx in order[:5]:
        delta = float(values[idx])
        for multiple in (1.0, 2.0, 4.0):
            beat_delta = delta * multiple
            if beat_delta <= 0:
                continue
            add_candidate(60.0 / beat_delta)

    return sorted(candidates)


def _expand_bpm_neighborhood(seed_candidates: List[float]) -> List[float]:
    expanded: set[float] = set()
    for bpm in seed_candidates:
        for ratio in (0.97, 0.98, 0.99, 1.0, 1.01, 1.02, 1.03):
            value = bpm * ratio
            if 40.0 <= value <= 240.0:
                expanded.add(round(float(value), 3))
        for offset in (-3.0, -2.0, -1.0, -0.5, 0.5, 1.0, 2.0, 3.0):
            value = bpm + offset
            if 40.0 <= value <= 240.0:
                expanded.add(round(float(value), 3))
    return sorted(expanded)


def _get_onset_profiles() -> List[_OnsetProfile]:
    return [
        _OnsetProfile("balanced", 3, 3, 3, 5, 0.22, 3, False),
        _OnsetProfile("backtracked", 3, 3, 3, 5, 0.20, 3, True),
        _OnsetProfile("strict", 4, 4, 4, 6, 0.28, 4, False),
        _OnsetProfile("sensitive", 2, 2, 2, 4, 0.16, 2, True),
    ]


def _detect_onset_peaks(
    librosa: object,
    *,
    onset_env: np.ndarray,
    sr: int,
    hop_length: int,
    profile: _OnsetProfile,
) -> Tuple[List[float], List[float]]:
    onset_peak_frames = librosa.onset.onset_detect(
        onset_envelope=onset_env,
        sr=sr,
        hop_length=hop_length,
        units="frames",
        pre_max=profile.pre_max,
        post_max=profile.post_max,
        pre_avg=profile.pre_avg,
        post_avg=profile.post_avg,
        delta=profile.delta,
        wait=profile.wait,
        backtrack=profile.backtrack,
        normalize=True,
    )
    onset_peak_frames = np.asarray(onset_peak_frames, dtype=int)
    if onset_peak_frames.size == 0:
        return [], []
    onset_peak_times = librosa.frames_to_time(onset_peak_frames, sr=sr, hop_length=hop_length).astype(float).tolist()
    safe_frames = np.clip(onset_peak_frames, 0, max(0, len(onset_env) - 1))
    onset_strengths = onset_env[safe_frames].astype(float).tolist()
    return onset_peak_times, onset_strengths


def _score_bpm_candidate(
    *,
    bpm: float,
    duration_sec: float,
    onset_peak_times: List[float],
    raw_beat_times: List[float],
) -> Tuple[float, float, str]:
    beat_interval_sec = 60.0 / max(1e-6, bpm)
    phase_candidates: List[tuple[float, str]] = []
    scoring_onsets = onset_peak_times[: min(48, len(onset_peak_times))]
    first_onset = float(scoring_onsets[0]) if scoring_onsets else 0.0

    for onset_time in scoring_onsets[: min(12, len(scoring_onsets))]:
        phase_candidates.append((float(onset_time), "onset"))
    for beat_time in raw_beat_times[: min(8, len(raw_beat_times))]:
        snapped = _nearest_time(
            float(beat_time),
            onset_peak_times,
            window_sec=min(0.18, beat_interval_sec * 0.35),
        )
        if snapped is not None:
            phase_candidates.append((float(snapped), "onset_near_raw_beat"))
        phase_candidates.append((float(beat_time), "raw_beat"))

    if not phase_candidates:
        phase_candidates.append((0.0, "zero"))

    best_score = float("-inf")
    best_start = 0.0
    best_source = "zero"
    window_sec = min(0.12, beat_interval_sec * 0.3)

    for phase_start, phase_source in phase_candidates:
        grid, _, _ = _build_regular_beat_grid(
            bpm=bpm,
            duration_sec=duration_sec,
            grid_start_sec=phase_start,
        )
        if not grid:
            continue

        matched_count = 0
        distance_sum = 0.0
        for beat_time in grid:
            nearest = _nearest_time(beat_time, onset_peak_times, window_sec=window_sec)
            if nearest is None:
                continue
            matched_count += 1
            distance_sum += abs(nearest - beat_time)

        onset_matched_count = 0
        onset_distance_sum = 0.0
        strong_bar_hits = 0
        strong_bar_opportunities = 0
        for onset_time in scoring_onsets:
            beat_index = round((onset_time - phase_start) / beat_interval_sec)
            nearest_beat = phase_start + beat_index * beat_interval_sec
            if nearest_beat < phase_start - 1e-6:
                continue
            distance = abs(onset_time - nearest_beat)
            if distance <= window_sec:
                onset_matched_count += 1
                onset_distance_sum += distance
                if beat_index % 4 == 0:
                    strong_bar_hits += 1
            if beat_index % 4 == 0:
                strong_bar_opportunities += 1

        coverage = matched_count / max(1, len(grid))
        average_distance = distance_sum / max(1, matched_count)
        onset_coverage = onset_matched_count / max(1, len(scoring_onsets))
        onset_average_distance = onset_distance_sum / max(1, onset_matched_count)
        bar_alignment = strong_bar_hits / max(1, strong_bar_opportunities)
        phase_penalty = phase_start / max(duration_sec, 1e-6)
        ignored_early_onsets = sum(1 for onset_time in scoring_onsets[:8] if onset_time + window_sec < phase_start)
        late_start_penalty = max(0.0, phase_start - first_onset - beat_interval_sec * 1.5)
        score = (
            coverage * 3.0
            + onset_coverage * 3.5
            + bar_alignment * 1.5
            - average_distance * 10.0
            - onset_average_distance * 8.0
            - phase_penalty * 0.25
            - ignored_early_onsets * 0.18
            - late_start_penalty * 1.6
        )

        if score > best_score:
            best_score = score
            best_start = phase_start
            best_source = phase_source

    return best_score, best_start, best_source


def _select_bpm_and_grid(
    *,
    base_bpm: float,
    local_tempi: np.ndarray,
    duration_sec: float,
    onset_peak_times: List[float],
    raw_beat_times: List[float],
) -> Tuple[float, List[float], float, str, List[dict[str, float | str]]]:
    base_candidates = _generate_bpm_candidates(base_bpm=base_bpm, local_tempi=local_tempi)
    onset_candidates = _estimate_bpm_candidates_from_onsets(onset_peak_times)
    candidates = sorted(
        {
            *base_candidates,
            *onset_candidates,
            *_expand_bpm_neighborhood(base_candidates[:12] + onset_candidates[:12]),
        }
    )
    finite_tempi = local_tempi[np.isfinite(local_tempi)] if local_tempi.size > 0 else np.asarray([], dtype=float)
    scored_candidates: List[dict[str, float | str]] = []
    best_bpm = base_bpm if base_bpm > 0 else 120.0
    best_start = 0.0
    best_source = "zero"
    best_score = float("-inf")

    for candidate_bpm in candidates:
        score, grid_start_sec, grid_source = _score_bpm_candidate(
            bpm=candidate_bpm,
            duration_sec=duration_sec,
            onset_peak_times=onset_peak_times,
            raw_beat_times=raw_beat_times,
        )
        support_score = 0.0
        if finite_tempi.size > 0:
            relative_distance = np.abs(finite_tempi - candidate_bpm) / max(candidate_bpm, 1e-6)
            support_score = float(np.mean(np.exp(-(relative_distance**2) / 0.02)))
            score += support_score * 1.25
        scored_candidates.append(
            {
                "bpm": candidate_bpm,
                "score": round(score, 6),
                "support_score": round(support_score, 6),
                "grid_start_sec": round(grid_start_sec, 6),
                "grid_source": grid_source,
            }
        )
        if score > best_score:
            best_score = score
            best_bpm = candidate_bpm
            best_start = grid_start_sec
            best_source = grid_source

    beat_times, _, _ = _build_regular_beat_grid(
        bpm=best_bpm,
        duration_sec=duration_sec,
        grid_start_sec=best_start,
    )
    return best_bpm, beat_times, best_start, best_source, scored_candidates


def _select_onset_profile(
    *,
    librosa: object,
    onset_env: np.ndarray,
    sr: int,
    hop_length: int,
    duration_sec: float,
    base_bpm: float,
    local_tempi: np.ndarray,
    raw_beat_times: List[float],
    enable_profile_selection: bool,
) -> Tuple[List[float], List[float], str, List[dict[str, float | str]], float, List[float], float, str, List[dict[str, float | str]]]:
    profiles = _get_onset_profiles()
    if not enable_profile_selection:
        profiles = profiles[:1]

    profile_reports: List[dict[str, float | str]] = []
    best_profile_score = float("-inf")
    best_onset_times: List[float] = []
    best_onset_strengths: List[float] = []
    best_profile_name = profiles[0].name
    best_bpm = base_bpm
    best_beat_times: List[float] = []
    best_grid_start = 0.0
    best_grid_source = "zero"
    best_bpm_candidates: List[dict[str, float | str]] = []

    for profile in profiles:
        onset_peak_times, onset_peak_strengths = _detect_onset_peaks(
            librosa,
            onset_env=onset_env,
            sr=sr,
            hop_length=hop_length,
            profile=profile,
        )
        if len(onset_peak_times) < 4:
            profile_reports.append(
                {
                    "name": profile.name,
                    "profile_score": -999.0,
                    "onset_count": len(onset_peak_times),
                    "bpm": round(float(base_bpm), 3),
                    "grid_start_sec": 0.0,
                }
            )
            continue

        bpm, beat_times, grid_start_sec, grid_source, bpm_candidates = _select_bpm_and_grid(
            base_bpm=base_bpm,
            local_tempi=local_tempi,
            duration_sec=duration_sec,
            onset_peak_times=onset_peak_times,
            raw_beat_times=raw_beat_times,
        )
        top_candidate_score = max((float(item["score"]) for item in bpm_candidates), default=float("-inf"))
        mean_strength = float(np.mean(onset_peak_strengths)) if onset_peak_strengths else 0.0
        first_onset_sec = float(onset_peak_times[0])
        early_start_bonus = max(0.0, 0.75 - first_onset_sec)
        profile_score = top_candidate_score + mean_strength * 0.25 + early_start_bonus * 0.35
        profile_reports.append(
            {
                "name": profile.name,
                "profile_score": round(profile_score, 6),
                "onset_count": len(onset_peak_times),
                "bpm": round(float(bpm), 3),
                "grid_start_sec": round(grid_start_sec, 6),
                "grid_source": grid_source,
            }
        )
        if profile_score > best_profile_score:
            best_profile_score = profile_score
            best_onset_times = onset_peak_times
            best_onset_strengths = onset_peak_strengths
            best_profile_name = profile.name
            best_bpm = bpm
            best_beat_times = beat_times
            best_grid_start = grid_start_sec
            best_grid_source = grid_source
            best_bpm_candidates = bpm_candidates

    return (
        best_onset_times,
        best_onset_strengths,
        best_profile_name,
        profile_reports,
        best_bpm,
        best_beat_times,
        best_grid_start,
        best_grid_source,
        best_bpm_candidates,
    )


def _estimate_natural_end(beat_times: List[float], excitement: List[float], duration_sec: float) -> Optional[float]:
    if len(beat_times) < 8 or len(excitement) < 4:
        return None

    beats_per_block = 4
    block_scores: List[float] = []
    block_ends: List[float] = []
    max_block_idx = min(len(excitement), len(beat_times) - 1)
    for start_idx in range(0, max_block_idx, beats_per_block):
        end_idx = min(start_idx + beats_per_block, max_block_idx)
        if end_idx <= start_idx:
            continue
        block_scores.append(float(np.mean(excitement[start_idx:end_idx])))
        block_ends.append(float(beat_times[end_idx]))

    if len(block_scores) < 3:
        return None

    focus_count = max(2, min(len(block_scores), 8))
    peak_block_idx = int(np.argmax(block_scores[:focus_count]))
    peak_score = block_scores[peak_block_idx]

    for idx in range(peak_block_idx + 1, len(block_scores)):
        drop = peak_score - block_scores[idx]
        if drop >= 0.18 or block_scores[idx] <= peak_score * 0.72:
            candidate = block_ends[idx]
            if candidate >= block_ends[min(peak_block_idx + 1, len(block_ends) - 1)]:
                return min(candidate, duration_sec)

    fallback_idx = min(len(block_ends) - 1, peak_block_idx + 2)
    return min(block_ends[fallback_idx], duration_sec)


def _apply_end_floor(suggested_end_sec: Optional[float], duration_sec: float, cfg: AudioAnalysisConfig) -> Optional[float]:
    if suggested_end_sec is None:
        return None
    min_end = max(0.0, float(cfg.min_suggested_end_sec))
    floored_end = max(float(suggested_end_sec), min_end)
    return min(floored_end, duration_sec)


def analyze_audio(music_path: Path, cfg: AudioAnalysisConfig) -> AudioAnalysisResult:
    backend = _try_import_librosa()

    # Fallback duration if we can't decode.
    duration_sec = 60.0
    sample_rate = cfg.sample_rate

    if backend is None:
        bpm, beat_times, excitement = _dummy_beats(duration_sec=duration_sec, bpm=120.0)
        trim_start = max(0.0, float(cfg.trim_start_sec))
        trim_end = float(cfg.trim_end_sec) if cfg.trim_end_sec is not None else duration_sec
        trim_end = max(trim_start, min(duration_sec, trim_end))
        trimmed_duration = max(0.0, trim_end - trim_start)
        beat_times = [t - trim_start for t in beat_times if trim_start <= t <= trim_end]
        if excitement and beat_times:
            excitement = excitement[: len(beat_times)]
        duration_sec = trimmed_duration
        natural_end_sec = _apply_end_floor(_estimate_natural_end(beat_times, excitement, duration_sec), duration_sec, cfg)
        return AudioAnalysisResult(
            music_path=music_path.as_posix(),
            sample_rate=sample_rate,
            duration_sec=duration_sec,
            bpm=bpm,
            beat_times=beat_times,
            excitement=excitement,
            meta={"backend": "dummy", "suggested_end_sec": natural_end_sec},
        )

    librosa = backend.librosa
    try:
        y, sr = librosa.load(music_path.as_posix(), sr=cfg.sample_rate, mono=True)
        sample_rate = int(sr)
        full_duration_sec = float(librosa.get_duration(y=y, sr=sr))

        trim_start = max(0.0, float(cfg.trim_start_sec))
        trim_end = float(cfg.trim_end_sec) if cfg.trim_end_sec is not None else full_duration_sec
        trim_end = max(trim_start, min(full_duration_sec, trim_end))
        start_sample = int(trim_start * sr)
        end_sample = int(trim_end * sr)
        if end_sample > start_sample:
            y = y[start_sample:end_sample]
        else:
            y = np.asarray([], dtype=np.float32)
        duration_sec = float(librosa.get_duration(y=y, sr=sr))

        # Separate rhythmic transients from harmonic content before beat tracking.
        _, y_percussive = librosa.effects.hpss(y)

        # Beat tracking
        tempo, beat_frames = librosa.beat.beat_track(y=y_percussive, sr=sr, hop_length=cfg.hop_length)
        raw_beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=cfg.hop_length).astype(float).tolist()
        raw_beat_times = [float(t) for t in raw_beat_times if 0.0 <= float(t) <= duration_sec]

        # Excitement estimation from rhythmic energy on the percussive component.
        onset_env = librosa.onset.onset_strength(y=y_percussive, sr=sr, hop_length=cfg.hop_length)
        rms = librosa.feature.rms(y=y_percussive, hop_length=cfg.hop_length)[0]
        local_tempi = librosa.feature.tempo(
            onset_envelope=onset_env,
            sr=sr,
            hop_length=cfg.hop_length,
            aggregate=None,
        )
        tempo_arr = np.asarray(tempo).reshape(-1)
        tempo_value = float(tempo_arr[0]) if tempo_arr.size > 0 else 0.0
        base_bpm = tempo_value if tempo_value > 0 else 120.0

        (
            onset_peak_times,
            onset_peak_strengths,
            onset_profile_name,
            onset_profile_reports,
            bpm,
            beat_times,
            grid_start_sec,
            grid_source,
            bpm_candidates,
        ) = _select_onset_profile(
            librosa=librosa,
            onset_env=onset_env,
            sr=sr,
            hop_length=cfg.hop_length,
            duration_sec=duration_sec,
            base_bpm=base_bpm,
            local_tempi=np.asarray(local_tempi).reshape(-1),
            raw_beat_times=raw_beat_times,
            enable_profile_selection=cfg.enable_onset_profile_selection,
        )

        # Align excitement to the regular beat grid by sampling nearest frame.
        frames_limit = min(len(onset_env), len(rms)) - 1
        if frames_limit < 0 or not beat_times:
            frames_at_beats = np.asarray([], dtype=int)
        else:
            frames_at_beats = librosa.time_to_frames(beat_times, sr=sr, hop_length=cfg.hop_length)
            frames_at_beats = np.clip(frames_at_beats, 0, frames_limit)

        raw = 0.6 * onset_env[frames_at_beats] + 0.4 * rms[frames_at_beats]
        raw = np.nan_to_num(raw, nan=0.0, posinf=0.0, neginf=0.0)
        if raw.size == 0:
            excitement: List[float] = []
        else:
            mn, mx = float(raw.min()), float(raw.max())
            excitement = ((raw - mn) / (mx - mn + 1e-9)).clip(0.0, 1.0).astype(float).tolist()

        if len(beat_times) < 2:
            bpm, beat_times, excitement = _dummy_beats(duration_sec=duration_sec, bpm=bpm)
            backend_name = "dummy_after_sparse_beats"
        else:
            backend_name = "librosa_hpss_candidate_grid"
        natural_end_sec = _apply_end_floor(_estimate_natural_end(beat_times, excitement, duration_sec), duration_sec, cfg)

        meta = {
            "backend": backend_name,
            "hop_length": cfg.hop_length,
            "beat_signal": "percussive_hpss",
            "raw_tempo_bpm": tempo_value,
            "bpm_candidates": bpm_candidates,
            "onset_strength_len": int(len(onset_env)),
            "onset_peak_strengths": onset_peak_strengths,
            "selected_onset_profile": onset_profile_name,
            "onset_profile_reports": onset_profile_reports,
            "beat_count": int(len(beat_times)),
            "raw_beat_count": int(len(raw_beat_times)),
            "raw_beat_times": raw_beat_times,
            "onset_peak_times": onset_peak_times,
            "beat_grid_interval_sec": beat_times[1] - beat_times[0] if len(beat_times) >= 2 else None,
            "beat_grid_start_sec": grid_start_sec,
            "beat_grid_source": grid_source,
            "suggested_end_sec": natural_end_sec,
        }
        return AudioAnalysisResult(
            music_path=music_path.as_posix(),
            sample_rate=sample_rate,
            duration_sec=duration_sec,
            bpm=bpm,
            beat_times=beat_times,
            excitement=excitement,
            meta=meta,
        )
    except Exception as e:
        log.exception("audio analysis failed -> dummy fallback: %s", e)
        bpm, beat_times, excitement = _dummy_beats(duration_sec=duration_sec, bpm=120.0)
        natural_end_sec = _apply_end_floor(_estimate_natural_end(beat_times, excitement, duration_sec), duration_sec, cfg)
        return AudioAnalysisResult(
            music_path=music_path.as_posix(),
            sample_rate=sample_rate,
            duration_sec=duration_sec,
            bpm=bpm,
            beat_times=beat_times,
            excitement=excitement,
            meta={"backend": "dummy_after_error", "error": str(e), "suggested_end_sec": natural_end_sec},
        )
