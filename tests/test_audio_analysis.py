from __future__ import annotations

from app.config import AudioAnalysisConfig
from app.core.audio_analysis import (
    _apply_end_floor,
    _build_regular_beat_grid,
    _estimate_natural_end,
    _estimate_bpm_candidates_from_onsets,
    _generate_bpm_candidates,
    _select_bpm_and_grid,
)
import numpy as np


def test_estimate_natural_end_returns_drop_after_peak() -> None:
    beat_times = [i * 0.5 for i in range(20)]
    excitement = [0.2, 0.3, 0.5, 0.8, 0.85, 0.82, 0.6, 0.4, 0.25, 0.2, 0.18, 0.15, 0.14, 0.13, 0.12, 0.11]

    natural_end = _estimate_natural_end(beat_times, excitement, duration_sec=10.0)

    assert natural_end is not None
    assert natural_end >= 4.0


def test_apply_end_floor_preserves_minimum_target_length() -> None:
    adjusted_end = _apply_end_floor(3.0, duration_sec=30.0, cfg=AudioAnalysisConfig(min_suggested_end_sec=24.0))

    assert adjusted_end == 24.0


def test_build_regular_beat_grid_uses_even_spacing_from_first_onset() -> None:
    beat_times, grid_start_sec, grid_source = _build_regular_beat_grid(
        bpm=120.0,
        duration_sec=2.1,
        grid_start_sec=0.12,
    )

    assert grid_source == "candidate_phase"
    assert abs(grid_start_sec - beat_times[0]) < 1e-9
    assert len(beat_times) >= 4
    spacings = [round(beat_times[idx + 1] - beat_times[idx], 3) for idx in range(3)]
    assert spacings == [0.5, 0.5, 0.5]


def test_generate_bpm_candidates_includes_common_ambiguity_ratios() -> None:
    candidates = _generate_bpm_candidates(base_bpm=89.0, local_tempi=np.asarray([89.0, 90.0, 134.0]))

    assert 89.0 in candidates
    assert 133.5 in candidates
    assert 134.0 in candidates


def test_estimate_bpm_candidates_from_onsets_includes_regular_spacing() -> None:
    candidates = _estimate_bpm_candidates_from_onsets([0.10, 0.28, 0.46, 0.64, 0.82, 1.00])

    assert any(abs(candidate - 166.667) < 0.5 for candidate in candidates)


def test_select_bpm_and_grid_prefers_candidate_that_matches_onset_spacing() -> None:
    bpm, beat_times, grid_start_sec, grid_source, scored = _select_bpm_and_grid(
        base_bpm=89.0,
        local_tempi=np.asarray([89.0, 89.0, 134.0, 134.0]),
        duration_sec=3.0,
        onset_peak_times=[0.10, 0.55, 0.99, 1.44, 1.89, 2.33, 2.78],
        raw_beat_times=[0.10, 0.77, 1.44, 2.11, 2.78],
    )

    assert abs(bpm - 134.0) < 1.0
    assert abs(grid_start_sec - 0.10) < 1e-6
    assert grid_source in {"onset", "onset_near_raw_beat", "raw_beat"}
    assert len(beat_times) >= 5
    assert any(abs(float(item["bpm"]) - 133.5) < 1.0 for item in scored)
