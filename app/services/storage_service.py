from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

import boto3
from botocore.client import BaseClient
from botocore.exceptions import BotoCoreError, ClientError


class StorageNotConfigured(RuntimeError):
    pass


class StorageObjectNotFound(FileNotFoundError):
    pass


def is_r2_enabled() -> bool:
    return bool(
        os.getenv("R2_BUCKET")
        and os.getenv("R2_ENDPOINT_URL")
        and os.getenv("R2_ACCESS_KEY_ID")
        and os.getenv("R2_SECRET_ACCESS_KEY")
    )


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise StorageNotConfigured(f"missing env: {name}")
    return value


@lru_cache(maxsize=1)
def get_r2_client() -> BaseClient:
    if not is_r2_enabled():
        raise StorageNotConfigured("R2 is not configured")
    return boto3.client(
        "s3",
        endpoint_url=_require_env("R2_ENDPOINT_URL"),
        aws_access_key_id=_require_env("R2_ACCESS_KEY_ID"),
        aws_secret_access_key=_require_env("R2_SECRET_ACCESS_KEY"),
        region_name=os.getenv("R2_REGION", "auto"),
    )


def get_r2_bucket() -> str:
    return _require_env("R2_BUCKET")


def build_project_object_key(project_id: str, category: str, file_name: str) -> str:
    safe_name = Path(file_name).name
    return f"projects/{project_id}/{category}/{safe_name}"


def upload_file(local_path: Path, object_key: str) -> str:
    client = get_r2_client()
    try:
        client.upload_file(local_path.as_posix(), get_r2_bucket(), object_key)
    except (BotoCoreError, ClientError) as exc:
        raise RuntimeError(f"failed to upload to object storage: {object_key}") from exc
    return object_key


def download_file(object_key: str, target_path: Path) -> Path:
    client = get_r2_client()
    target_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        client.download_file(get_r2_bucket(), object_key, target_path.as_posix())
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code")
        if error_code in {"404", "NoSuchKey", "NotFound"}:
            raise StorageObjectNotFound(object_key) from exc
        raise RuntimeError(f"failed to download from object storage: {object_key}") from exc
    except BotoCoreError as exc:
        raise RuntimeError(f"failed to download from object storage: {object_key}") from exc
    return target_path


def public_url_for_key(object_key: str) -> Optional[str]:
    base_url = os.getenv("R2_PUBLIC_BASE_URL", "").rstrip("/")
    if not base_url:
        return None
    return f"{base_url}/{object_key}"
