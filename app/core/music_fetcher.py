from __future__ import annotations

import re
import shlex
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qs, urlparse

from app.utils.ffmpeg_utils import FFmpegNotFound, ensure_ffmpeg
from app.utils.file_utils import ensure_dir
from app.utils.logger import get_logger


log = get_logger(__name__)


class MusicFetchError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        code: str,
        status_code: int,
        detail: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.detail = detail

    def to_response_detail(self) -> dict[str, str]:
        payload = {
            "error": self.code,
            "message": self.message,
        }
        if self.detail:
            payload["detail"] = self.detail
        return payload


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    log.debug("music_fetch_cmd=%s", " ".join(shlex.quote(part) for part in cmd))
    return subprocess.run(cmd, check=False, text=True, capture_output=True)


MusicFetchProgressCallback = Callable[[float, str, str], None]


def _emit_progress(
    progress_cb: MusicFetchProgressCallback | None,
    *,
    progress: float,
    step: str,
    message: str,
) -> None:
    if progress_cb is None:
        return
    progress_cb(progress, step, message)


def _run_with_progress(
    cmd: list[str],
    *,
    progress_cb: MusicFetchProgressCallback | None = None,
) -> subprocess.CompletedProcess[str]:
    log.debug("music_fetch_cmd=%s", " ".join(shlex.quote(part) for part in cmd))
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    output_lines: list[str] = []
    percentage_re = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")

    try:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.rstrip()
            output_lines.append(raw_line)
            lowered = line.lower()

            match = percentage_re.search(line)
            if match:
                download_percent = float(match.group(1))
                mapped_progress = 18.0 + (download_percent * 0.72)
                display_percent = int(download_percent)
                _emit_progress(
                    progress_cb,
                    progress=min(90.0, mapped_progress),
                    step="downloading",
                    message=f"音源をダウンロードしています ({display_percent}%)",
                )
                continue

            if "extracting audio" in lowered or "post-process" in lowered or "destination" in lowered:
                _emit_progress(
                    progress_cb,
                    progress=94.0,
                    step="processing",
                    message="音源ファイルを整えています",
                )
            elif "deleting original file" in lowered or "has already been downloaded" in lowered:
                _emit_progress(
                    progress_cb,
                    progress=97.0,
                    step="finalizing",
                    message="保存を完了しています",
                )
    finally:
        return_code = proc.wait()

    stdout = "".join(output_lines)
    return subprocess.CompletedProcess(cmd, return_code, stdout=stdout, stderr="")


def _validate_youtube_url(url: str) -> None:
    parsed = urlparse(url.strip())
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    valid_hosts = {"youtube.com", "m.youtube.com", "youtu.be"}
    if host not in valid_hosts:
        raise MusicFetchError(
            "YouTube URL を指定してください。",
            code="invalid_youtube_url",
            status_code=400,
            detail=f"unsupported host: {parsed.netloc or '(empty)'}",
        )
    if host == "youtu.be":
        if not parsed.path.strip("/"):
            raise MusicFetchError(
                "YouTube URL が不正です。",
                code="invalid_youtube_url",
                status_code=400,
                detail="missing video id in youtu.be URL",
            )
        return
    query = parse_qs(parsed.query)
    if not query.get("v"):
        raise MusicFetchError(
            "YouTube URL が不正です。",
            code="invalid_youtube_url",
            status_code=400,
            detail="missing v query parameter",
        )


def _resolve_yt_dlp_path() -> str:
    yt_dlp_path = shutil.which("yt-dlp")
    if yt_dlp_path is None:
        raise MusicFetchError(
            "yt-dlp が見つかりません。バックエンド環境に yt-dlp をインストールしてください。",
            code="missing_yt_dlp",
            status_code=500,
        )
    return yt_dlp_path


def ensure_yt_dlp() -> str:
    yt_dlp_path = _resolve_yt_dlp_path()
    proc = _run([yt_dlp_path, "--version"])
    if proc.returncode != 0:
        raise MusicFetchError(
            "yt-dlp の起動に失敗しました。",
            code="yt_dlp_unavailable",
            status_code=500,
            detail=proc.stderr.strip() or proc.stdout.strip() or "yt-dlp --version failed",
        )
    return yt_dlp_path


def slugify_music_name(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())
    slug = slug.strip("._-")
    return slug or "music"


def build_download_base_path(download_dir: Path, output_name: Optional[str] = None) -> Path:
    try:
        ensure_dir(download_dir)
    except OSError as e:
        raise MusicFetchError(
            "音源保存先ディレクトリを作成できませんでした。",
            code="music_path_unavailable",
            status_code=500,
            detail=str(e),
        ) from e
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_name = slugify_music_name(Path(output_name).stem if output_name else "youtube_music")
    return download_dir / f"{base_name}_{run_id}"


def _resolve_downloaded_audio_path(output_base: Path) -> Optional[Path]:
    preferred_exts = [".m4a", ".mp3", ".aac", ".wav", ".opus", ".webm"]
    for ext in preferred_exts:
        candidate = output_base.with_suffix(ext)
        if candidate.exists():
            return candidate

    matches = sorted(output_base.parent.glob(f"{output_base.name}.*"))
    for match in matches:
        if match.is_file():
            return match
    return None


def fetch_music_from_url(
    *,
    url: str,
    download_dir: Path,
    output_name: Optional[str] = None,
    progress_cb: MusicFetchProgressCallback | None = None,
) -> Path:
    _validate_youtube_url(url)
    _emit_progress(
        progress_cb,
        progress=5.0,
        step="validating",
        message="YouTube URL を確認しています",
    )
    yt_dlp_path = ensure_yt_dlp()
    _emit_progress(
        progress_cb,
        progress=10.0,
        step="preparing",
        message="音源取得の準備をしています",
    )
    try:
        ensure_ffmpeg()
    except FFmpegNotFound as e:
        raise MusicFetchError(
            "ffmpeg が見つかりません。バックエンド環境に ffmpeg をインストールしてください。",
            code="missing_ffmpeg",
            status_code=500,
            detail=str(e),
        ) from e

    output_base = build_download_base_path(download_dir, output_name=output_name)
    output_template = f"{output_base.as_posix()}.%(ext)s"
    cmd = [
        yt_dlp_path,
        "--no-playlist",
        "--newline",
        "-x",
        "--audio-format",
        "m4a",
        "--audio-quality",
        "0",
        "-o",
        output_template,
        url,
    ]
    try:
        _emit_progress(
            progress_cb,
            progress=18.0,
            step="downloading",
            message="YouTube から音源を取得しています",
        )
        proc = _run_with_progress(cmd, progress_cb=progress_cb)
    except FileNotFoundError as e:
        raise MusicFetchError(
            "yt-dlp の実行に失敗しました。",
            code="missing_yt_dlp",
            status_code=500,
            detail=str(e),
        ) from e
    if proc.returncode != 0:
        stderr = proc.stderr.strip()
        lowered = stderr.lower()
        if "unsupported url" in lowered or "invalid url" in lowered or "incomplete youtube id" in lowered:
            raise MusicFetchError(
                "YouTube URL が不正です。",
                code="invalid_youtube_url",
                status_code=400,
                detail=stderr,
            )
        raise MusicFetchError(
            "YouTube から音源を取得できませんでした。",
            code="music_download_failed",
            status_code=502,
            detail=stderr or proc.stdout.strip() or "yt-dlp failed",
        )

    output_path = _resolve_downloaded_audio_path(output_base)
    if output_path is None:
        raise MusicFetchError(
            "音源取得後のファイル保存に失敗しました。",
            code="music_file_missing",
            status_code=500,
            detail=f"expected output file not found for base: {output_base.as_posix()}",
        )
    _emit_progress(
        progress_cb,
        progress=100.0,
        step="completed",
        message="音源の保存が完了しました",
    )
    return output_path
