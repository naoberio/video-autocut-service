from __future__ import annotations

from fastapi.testclient import TestClient

from app.interfaces.api import create_api_app
from app.models.api import ProjectState


def test_health_endpoint() -> None:
    client = TestClient(create_api_app())

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_project_endpoint(monkeypatch) -> None:
    client = TestClient(create_api_app())

    monkeypatch.setattr(
        "app.interfaces.api.create_project",
        lambda root, project_id=None: ProjectState(
            project_id="proj_123",
            project_dir="/tmp/proj",
            music_dir="/tmp/proj/music",
            videos_dir="/tmp/proj/videos",
            output_dir="/tmp/proj/output",
            debug_dir="/tmp/proj/debug",
        ),
    )

    response = client.post("/api/projects", json={})

    assert response.status_code == 200
    assert response.json()["project"]["project_id"] == "proj_123"


def test_get_music_file_endpoint_returns_file(monkeypatch, tmp_path) -> None:
    client = TestClient(create_api_app())
    music_path = tmp_path / "song.mp3"
    music_path.write_bytes(b"dummy-mp3")

    monkeypatch.setattr("app.interfaces.api.get_project_music_file", lambda root, project_id: music_path)

    response = client.get("/api/projects/proj_123/music/file")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("audio/mpeg")
    assert response.content == b"dummy-mp3"


def test_get_music_file_endpoint_returns_404_when_music_not_set(monkeypatch) -> None:
    client = TestClient(create_api_app())

    def fake_get_project_music_file(root, project_id):
        raise FileNotFoundError(f"music not set for project: {project_id}")

    monkeypatch.setattr("app.interfaces.api.get_project_music_file", fake_get_project_music_file)

    response = client.get("/api/projects/proj_123/music/file")

    assert response.status_code == 404
    assert response.json()["detail"]["error"] == "music_not_set"


def test_get_music_file_endpoint_returns_404_when_file_missing(monkeypatch) -> None:
    client = TestClient(create_api_app())

    def fake_get_project_music_file(root, project_id):
        raise FileNotFoundError(f"music file not found for project: {project_id}")

    monkeypatch.setattr("app.interfaces.api.get_project_music_file", fake_get_project_music_file)

    response = client.get("/api/projects/proj_123/music/file")

    assert response.status_code == 404
    assert response.json()["detail"]["error"] == "music_file_not_found"


def test_get_music_info_endpoint_returns_metadata(monkeypatch, tmp_path) -> None:
    client = TestClient(create_api_app())
    music_path = tmp_path / "song.mp3"
    music_path.write_bytes(b"dummy-mp3")

    monkeypatch.setattr(
        "app.interfaces.api.load_project_state",
        lambda root, project_id: ProjectState(
            project_id=project_id,
            project_dir="/tmp/proj",
            music_dir="/tmp/proj/music",
            videos_dir="/tmp/proj/videos",
            output_dir="/tmp/proj/output",
            debug_dir="/tmp/proj/debug",
            music_path=music_path.as_posix(),
            music_trim_start_sec=12.5,
            music_trim_end_sec=38.0,
        ),
    )
    monkeypatch.setattr("app.interfaces.api.get_project_music_file", lambda root, project_id: music_path)
    monkeypatch.setattr("app.interfaces.api.probe_duration_seconds", lambda path: 183.42)

    response = client.get("/api/projects/proj_123/music")

    assert response.status_code == 200
    assert response.json() == {
        "project_id": "proj_123",
        "audio_url": "/api/projects/proj_123/music/file",
        "file_name": "song.mp3",
        "trim_start_sec": 12.5,
        "trim_end_sec": 38.0,
        "duration_sec": 183.42,
    }


def test_get_output_file_endpoint_returns_file(monkeypatch, tmp_path) -> None:
    client = TestClient(create_api_app())
    output_path = tmp_path / "edited.mp4"
    output_path.write_bytes(b"dummy-mp4")

    monkeypatch.setattr("app.interfaces.api.get_project_output_file", lambda root, project_id: output_path)

    response = client.get("/api/projects/proj_123/output/file")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("video/mp4")
    assert response.content == b"dummy-mp4"


def test_get_output_file_endpoint_returns_404_when_output_not_set(monkeypatch) -> None:
    client = TestClient(create_api_app())

    def fake_get_project_output_file(root, project_id):
        raise FileNotFoundError(f"output not set for project: {project_id}")

    monkeypatch.setattr("app.interfaces.api.get_project_output_file", fake_get_project_output_file)

    response = client.get("/api/projects/proj_123/output/file")

    assert response.status_code == 404
    assert response.json()["detail"]["error"] == "output_not_set"
