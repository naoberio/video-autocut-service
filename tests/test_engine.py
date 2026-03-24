from __future__ import annotations

import json
from pathlib import Path

from app.config import AppConfig
from app.models.schemas import EditDecision, VideoSegment
from app.core.engine import _build_output_path, _load_timeline_json, _save_timeline_json, render_from_timeline


def test_build_output_path_creates_timestamped_directory_and_file(tmp_path: Path) -> None:
    output_path = _build_output_path(tmp_path, "edited.mp4")

    assert output_path.parent.parent == tmp_path
    assert output_path.parent.name
    assert output_path.name.startswith("edited_")
    assert output_path.suffix == ".mp4"


def test_build_output_path_preserves_custom_stem_and_defaults_extension(tmp_path: Path) -> None:
    output_path = _build_output_path(tmp_path, "travel_cut")

    assert output_path.name.startswith("travel_cut_")
    assert output_path.suffix == ".mp4"


def test_save_timeline_json_writes_ui_timeline_schema(tmp_path: Path) -> None:
    output_path = tmp_path / "edited_20260311_120000.mp4"
    decision = EditDecision(
        timeline=[
            VideoSegment(
                segment_id="seg_0",
                source_path="clip.mp4",
                start_sec=1.0,
                end_sec=2.5,
                source_duration_sec=9.0,
            )
        ],
        chosen_scores=[],
        target_duration_sec=30.0,
    )

    timeline_path = _save_timeline_json(decision=decision, output_path=output_path)
    payload = json.loads(timeline_path.read_text(encoding="utf-8"))

    assert timeline_path.name == "edited_20260311_120000_timeline.json"
    assert payload["target_duration_sec"] == 30.0
    assert payload["actual_duration_sec"] == 1.5
    assert payload["clips"][0]["clip_id"] == "clip_0000"
    assert payload["clips"][0]["source_path"] == "clip.mp4"


def test_load_timeline_json_round_trips_saved_payload(tmp_path: Path) -> None:
    output_path = tmp_path / "edited.mp4"
    decision = EditDecision(
        timeline=[
            VideoSegment(
                segment_id="seg_0",
                source_path="clip.mp4",
                start_sec=1.0,
                end_sec=2.5,
                source_duration_sec=9.0,
            )
        ],
        chosen_scores=[],
        target_duration_sec=30.0,
    )
    timeline_path = _save_timeline_json(decision=decision, output_path=output_path)

    timeline = _load_timeline_json(timeline_path)

    assert timeline.clips[0].source_segment_id == "seg_0"
    assert timeline.clips[0].timeline_end_sec == 1.5


def test_render_from_timeline_passes_loaded_decision_to_export(monkeypatch, tmp_path: Path) -> None:
    timeline_path = tmp_path / "manual_timeline.json"
    timeline_path.write_text(
        json.dumps(
            {
                "target_duration_sec": 24.0,
                "actual_duration_sec": 1.5,
                "clips": [
                    {
                        "clip_id": "clip_0000",
                        "source_segment_id": "seg_0",
                        "source_path": "clip.mp4",
                        "source_start_sec": 1.0,
                        "source_end_sec": 2.5,
                        "source_duration_sec": 9.0,
                        "timeline_start_sec": 0.0,
                        "timeline_end_sec": 1.5,
                        "duration_sec": 1.5,
                        "auto_selected": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    captured = {}

    def fake_export_mp4(decision, output_path, *, music_path, debug_dir, export_cfg):
        captured["segment_id"] = decision.timeline[0].segment_id
        captured["music_path"] = music_path
        output_path.write_text("video", encoding="utf-8")
        return output_path

    monkeypatch.setattr("app.core.engine.export_mp4", fake_export_mp4)

    rendered, saved_timeline = render_from_timeline(
        cfg=AppConfig(input_music_path="input/music/music.mp3", output_dir=tmp_path.as_posix(), debug_dir=tmp_path.as_posix()),
        project_root=Path("/Volumes/Extreme SSD 1/プログラミング制作/video_autocut_service"),
        timeline_path=timeline_path,
        output_name="manual.mp4",
    )

    assert captured["segment_id"] == "seg_0"
    assert rendered.name.startswith("manual_")
    assert saved_timeline.name.endswith("_timeline.json")
