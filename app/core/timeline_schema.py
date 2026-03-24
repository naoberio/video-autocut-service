from __future__ import annotations

from app.models.schemas import EditDecision, TimelineClip, TimelineSchema, VideoSegment


def to_timeline_schema(decision: EditDecision) -> TimelineSchema:
    clips: list[TimelineClip] = []
    timeline_cursor = 0.0

    for idx, seg in enumerate(decision.timeline):
        duration_sec = seg.duration_sec
        clip = TimelineClip(
            clip_id=f"clip_{idx:04d}",
            source_segment_id=seg.segment_id,
            source_path=seg.source_path,
            source_start_sec=seg.start_sec,
            source_end_sec=seg.end_sec,
            source_duration_sec=seg.source_duration_sec,
            timeline_start_sec=timeline_cursor,
            timeline_end_sec=timeline_cursor + duration_sec,
            duration_sec=duration_sec,
            auto_selected=True,
        )
        clips.append(clip)
        timeline_cursor += duration_sec

    return TimelineSchema(
        target_duration_sec=decision.target_duration_sec,
        actual_duration_sec=timeline_cursor,
        clips=clips,
    )


def to_edit_decision(timeline: TimelineSchema) -> EditDecision:
    segments: list[VideoSegment] = []
    for clip in timeline.clips:
        segments.append(
            VideoSegment(
                segment_id=clip.source_segment_id,
                source_path=clip.source_path,
                start_sec=clip.source_start_sec,
                end_sec=clip.source_end_sec,
                source_duration_sec=clip.source_duration_sec,
            )
        )
    return EditDecision(
        timeline=segments,
        chosen_scores=[],
        target_duration_sec=timeline.target_duration_sec,
    )
