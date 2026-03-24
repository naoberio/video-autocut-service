from __future__ import annotations

import json
from pathlib import Path

from app.models.schemas import TimelineSchema
from app.services.project_service import (
    get_project_timeline_file,
    load_project_state,
    save_project_timeline_file,
    update_project_artifacts,
)


def load_project_timeline(project_root: Path, project_id: str) -> TimelineSchema:
    state = load_project_state(project_root, project_id)
    if not state.latest_timeline_path:
        raise FileNotFoundError(f"timeline not found for project: {project_id}")
    timeline_path = get_project_timeline_file(project_root, project_id)
    payload = json.loads(timeline_path.read_text(encoding="utf-8"))
    return TimelineSchema.model_validate(payload)


def save_project_timeline(project_root: Path, project_id: str, timeline: TimelineSchema, *, file_name: str) -> Path:
    payload = json.dumps(timeline.model_dump(mode="json"), indent=2, ensure_ascii=False)
    out_path = save_project_timeline_file(project_root, project_id, file_name, payload)
    update_project_artifacts(project_root, project_id, timeline_path=out_path)
    return out_path
