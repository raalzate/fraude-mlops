"""Abstracción mínima de almacenamiento: S3 si existe la variable BUCKET, si no, disco local."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path

BUCKET = os.getenv("BUCKET")
LOCAL_ROOT = Path(os.getenv("LOCAL_ROOT", "."))

_s3 = None


def s3():
    global _s3
    if _s3 is None:
        import boto3
        _s3 = boto3.client("s3")
    return _s3


def read_bytes(key: str) -> bytes:
    if BUCKET:
        return s3().get_object(Bucket=BUCKET, Key=key)["Body"].read()
    return (LOCAL_ROOT / key).read_bytes()


def write_bytes(key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
    if BUCKET:
        s3().put_object(Bucket=BUCKET, Key=key, Body=data, ContentType=content_type)
        return f"s3://{BUCKET}/{key}"
    p = LOCAL_ROOT / key
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


def read_json(key: str, default=None):
    try:
        return json.loads(read_bytes(key))
    except Exception:
        return default


def write_json(key: str, obj) -> str:
    return write_bytes(key, json.dumps(obj, indent=2, default=str).encode(), "application/json")


def read_csv(key: str):
    import pandas as pd
    return pd.read_csv(io.BytesIO(read_bytes(key)))
