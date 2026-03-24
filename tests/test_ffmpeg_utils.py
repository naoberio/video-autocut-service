from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from app.utils.ffmpeg_utils import build_normalize_video_filter
from app.utils.ffmpeg_utils import add_music_track, concat_clips, cut_clip


def test_build_normalize_video_filter_horizontal() -> None:
    filt = build_normalize_video_filter(aspect_mode="horizontal", output_fps=29.97)

    assert "scale=1920:1080" in filt
    assert "pad=1920:1080" in filt
    assert "fps=29.97" in filt


def test_build_normalize_video_filter_vertical() -> None:
    filt = build_normalize_video_filter(aspect_mode="vertical", output_fps=30.0)

    assert "scale=1080:1920" in filt
    assert "pad=1080:1920" in filt
    assert "fps=30" in filt


def test_export_pipeline_optimized_stages_keep_browser_playable_mp4(monkeypatch, tmp_path: Path) -> None:
    from app.config import ExportConfig
    from app.core.exporter import _render_with_mode
    from app.models.schemas import EditDecision, VideoSegment

    calls = {"concat_reencode": None, "add_music_reencode": None}

    def fake_cut_clip(*args, **kwargs):
        output_path = kwargs["output_path"]
        output_path.write_text("cut", encoding="utf-8")

    def fake_concat_clips(inputs, output_path, *, work_dir, reencode=False):
        calls["concat_reencode"] = reencode
        output_path.write_text("concat", encoding="utf-8")

    def fake_add_music_track(video_path, music_path, output_path, *, reencode=False, **kwargs):
        calls["add_music_reencode"] = reencode
        output_path.write_text("final", encoding="utf-8")

    monkeypatch.setattr("app.core.exporter.cut_clip", fake_cut_clip)
    monkeypatch.setattr("app.core.exporter.concat_clips", fake_concat_clips)
    monkeypatch.setattr("app.core.exporter.add_music_track", fake_add_music_track)

    decision = EditDecision(
        timeline=[
            VideoSegment(
                segment_id="seg_0",
                source_path="clip.mp4",
                start_sec=0.0,
                end_sec=1.0,
                source_duration_sec=2.0,
            )
        ],
        chosen_scores=[],
        target_duration_sec=1.0,
    )

    output_path = tmp_path / "final.mp4"
    result = _render_with_mode(
        decision,
        work_dir=tmp_path,
        output_path=output_path,
        music_path=tmp_path / "music.mp3",
        music_trim_start_sec=0.0,
        music_trim_end_sec=None,
        export_cfg=ExportConfig(reencode=True),
    )

    assert result == output_path
    assert calls["concat_reencode"] is False
    assert calls["add_music_reencode"] is False


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None, reason="ffmpeg required")
def test_export_pipeline_outputs_browser_playable_mp4_without_data_streams(tmp_path: Path) -> None:
    source_path = tmp_path / "source.mp4"
    music_path = tmp_path / "music.m4a"
    cut_a = tmp_path / "cut_a.mp4"
    cut_b = tmp_path / "cut_b.mp4"
    concat_path = tmp_path / "concat.mp4"
    final_path = tmp_path / "final.mp4"

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=640x360:rate=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=880:sample_rate=48000",
            "-t",
            "3",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            source_path.as_posix(),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000",
            "-t",
            "2",
            "-c:a",
            "aac",
            music_path.as_posix(),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    cut_clip(source_path, start_sec=0.0, duration_sec=1.0, output_path=cut_a, reencode=True)
    cut_clip(source_path, start_sec=1.0, duration_sec=1.0, output_path=cut_b, reencode=True)
    concat_clips([cut_a, cut_b], output_path=concat_path, work_dir=tmp_path, reencode=True)
    add_music_track(concat_path, music_path, output_path=final_path, reencode=True)

    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type:format=duration",
            "-of",
            "json",
            final_path.as_posix(),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    payload = probe.stdout
    assert '"codec_type": "data"' not in payload
    assert '"codec_type": "video"' in payload
    assert '"codec_type": "audio"' in payload
