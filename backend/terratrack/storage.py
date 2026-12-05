import logging
from pathlib import Path

from .config import Settings

logger = logging.getLogger(__name__)


class ReportStorage:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.backend = settings.report_storage_backend
        if self.backend == "local":
            Path(settings.report_storage_path).mkdir(parents=True, exist_ok=True)
            self.root = Path(settings.report_storage_path).resolve()
            self.client = None
        else:
            if not settings.s3_bucket:
                raise RuntimeError("S3_BUCKET is required for S3 report storage")
            try:
                import boto3
            except ImportError as exc:
                raise RuntimeError("boto3 is required when REPORT_STORAGE_BACKEND=s3") from exc
            self.root = None
            self.client = boto3.client(
                "s3",
                endpoint_url=settings.s3_endpoint_url or None,
                region_name=settings.s3_region,
                aws_access_key_id=settings.s3_access_key_id,
                aws_secret_access_key=settings.s3_secret_access_key,
            )

    def save(self, key: str, data: bytes, content_type: str) -> str:
        if self.backend == "local":
            assert self.root is not None
            destination = (self.root / key).resolve()
            if self.root not in destination.parents:
                raise ValueError("invalid storage key")
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
            return key
        assert self.client is not None
        self.client.put_object(
            Bucket=self.settings.s3_bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return key

    def read(self, key: str) -> bytes:
        if self.backend == "local":
            assert self.root is not None
            path = (self.root / key).resolve()
            if self.root not in path.parents:
                raise ValueError("invalid storage key")
            return path.read_bytes()
        assert self.client is not None
        response = self.client.get_object(Bucket=self.settings.s3_bucket, Key=key)
        return response["Body"].read()


def get_storage(settings: Settings) -> ReportStorage:
    return ReportStorage(settings)


def get_optional_storage(settings: Settings) -> "ReportStorage | None":
    """Return storage, or None when it is misconfigured (e.g. S3 variables missing).

    Reports are then still created and their PDF/CSV files are rendered on demand
    from the stored report data, so the Reports page keeps working.
    """
    try:
        return ReportStorage(settings)
    except Exception:
        logger.exception("report storage unavailable; falling back to on-demand rendering")
        return None
