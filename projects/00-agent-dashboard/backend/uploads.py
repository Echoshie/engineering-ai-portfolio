"""Store files attached to chat messages where agents can open them with the Read tool."""

import re
import shutil
import time
import uuid
from collections.abc import AsyncIterable
from pathlib import Path

MAX_FILES = 5
MAX_BYTES = 10 * 1024 * 1024
KEEP_DAYS = 7
READABLE_BINARY = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf"}
RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)")  # device names on Windows


class UploadError(ValueError):
    pass


def safe_name(name: str) -> str:
    base = re.split(r"[\\/]", name)[-1]
    base = re.sub(r"[^\w.\- ]", "_", base).strip(". ")[-100:].strip(". ") or "file"
    return f"_{base}" if RESERVED.match(base) else base


async def save(folder: Path, name: str, chunks: AsyncIterable[bytes]) -> dict:
    """Each file gets its own random folder, so equal names cannot overwrite each other."""
    file_id = uuid.uuid4().hex
    target = folder / file_id / safe_name(name)
    target.parent.mkdir(parents=True)
    size, has_nul = 0, False
    try:
        with target.open("wb") as handle:
            async for chunk in chunks:
                size += len(chunk)
                if size > MAX_BYTES:
                    raise UploadError(f"File is larger than {MAX_BYTES // 1024 // 1024} MB")
                has_nul = has_nul or b"\0" in chunk
                handle.write(chunk)
        if size == 0:
            raise UploadError("File is empty")
        if has_nul and target.suffix.lower() not in READABLE_BINARY:
            raise UploadError("Agents can read text, code, images and PDF, not this binary format")
    except BaseException:
        shutil.rmtree(target.parent, ignore_errors=True)
        raise
    return {"id": file_id, "name": target.name, "size": size}


def find(folder: Path, file_id: str) -> Path | None:
    return next((p for p in (folder / file_id).glob("*") if p.is_file()), None)


def with_attachments(message: str, paths: list[Path]) -> str:
    if not paths:
        return message
    listing = "\n".join(f"- {path}" for path in paths)
    return f"{message}\n\nThe user attached these files. Open them with the Read tool:\n{listing}"


def remove_old(folder: Path) -> None:
    limit = time.time() - KEEP_DAYS * 86400
    for item in folder.glob("*"):
        if item.is_dir() and item.stat().st_mtime < limit:
            shutil.rmtree(item, ignore_errors=True)
