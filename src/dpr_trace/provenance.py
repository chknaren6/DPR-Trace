"""Source-file identity and hashing helpers."""

from hashlib import sha256

from dpr_trace.models import SourceFile


def sha256_bytes(content: bytes) -> str:
    return sha256(content).hexdigest()


def source_file_from_bytes(file_name: str, content: bytes, page_count: int) -> SourceFile:
    digest = sha256_bytes(content)
    suffix = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else "unknown"
    return SourceFile(
        source_file_id=f"sf_{digest}",
        file_name=file_name,
        file_hash=digest,
        page_count=page_count,
        file_type=suffix,
    )
