from __future__ import annotations

from app.utils.file_utils import list_video_files


def test_list_video_files_ignores_hidden_and_appledouble(tmp_path) -> None:
    (tmp_path / "clip.mp4").write_bytes(b"video")
    (tmp_path / ".hidden.mp4").write_bytes(b"hidden")
    (tmp_path / "._clip.mp4").write_bytes(b"meta")

    files = list_video_files(tmp_path)

    assert [path.name for path in files] == ["clip.mp4"]
