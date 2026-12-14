"""Media URL parsing, timestamp conversion, and static asset copying helpers."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,32}$")
_YT_STRICT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def parse_youtube_id(raw: str) -> str | None:
    """Extract a YouTube video ID from a URL or raw ID string."""
    text = raw.strip()
    if not text:
        return None
    if _YT_STRICT_ID_RE.match(text):
        return text

    if "://" not in text and (
        text.startswith("youtu.be/")
        or text.startswith("www.youtube")
        or text.startswith("youtube.")
    ):
        text = f"https://{text}"

    if "://" in text:
        parsed = urlparse(text)
        host = parsed.netloc.lower()
        path_parts = [p for p in parsed.path.split("/") if p]
        if host in {"youtu.be", "www.youtu.be"} and path_parts:
            cand = path_parts[0]
            return cand if _YT_ID_RE.match(cand) else None
        if "youtube" in host:
            qs = parse_qs(parsed.query)
            if "v" in qs and qs["v"]:
                cand = qs["v"][0]
                return cand if _YT_ID_RE.match(cand) else None
            if len(path_parts) >= 2 and path_parts[0] in {"embed", "shorts", "live", "v"}:
                cand = path_parts[1]
                return cand if _YT_ID_RE.match(cand) else None
        return None

    return None


def parse_timestamp(raw: str | int | None) -> int | None:
    """Parse seconds, ``90s``, ``mm:ss``, or ``hh:mm:ss`` into integer seconds."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValueError(f"Invalid timestamp: {raw!r}")
    if isinstance(raw, int):
        if raw < 0:
            raise ValueError(f"Negative timestamp: {raw}")
        return raw

    text = str(raw).strip()
    if not text:
        return None
    if text.endswith("s") and text[:-1].isdigit():
        return int(text[:-1])
    if text.isdigit():
        return int(text)

    parts = text.split(":")
    if len(parts) not in {2, 3} or not all(p.isdigit() for p in parts):
        raise ValueError(f"Invalid timestamp format: {raw!r}")

    nums = [int(p) for p in parts]
    if len(nums) == 2:
        mins, secs = nums
        if secs >= 60:
            raise ValueError(f"Seconds out of range in {raw!r}")
        return mins * 60 + secs

    hrs, mins, secs = nums
    if mins >= 60 or secs >= 60:
        raise ValueError(f"Minutes or seconds out of range in {raw!r}")
    return hrs * 3600 + mins * 60 + secs


def format_timestamp(seconds: int | None) -> str:
    """Format integer seconds into ``m:ss`` or ``h:mm:ss``."""
    if seconds is None or seconds < 0:
        return "0:00"
    hrs, rem = divmod(seconds, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def build_youtube_embed_url(
    video_id: str,
    *,
    privacy_enhanced: bool = True,
    start: int | None = None,
    end: int | None = None,
    autoplay: bool = False,
    muted: bool = False,
    loop: bool = False,
    controls: bool = True,
) -> str:
    """Build a YouTube iframe embed URL with JS API enabled."""
    host = "https://www.youtube-nocookie.com" if privacy_enhanced else "https://www.youtube.com"
    params: dict[str, str | int] = {
        "enablejsapi": 1,
        "rel": 0,
        "controls": 1 if controls else 0,
    }
    if start is not None and start > 0:
        params["start"] = start
    if end is not None and end > 0:
        params["end"] = end
    if autoplay:
        params["autoplay"] = 1
    if muted:
        params["mute"] = 1
    if loop:
        params["loop"] = 1
        params["playlist"] = video_id
    return f"{host}/embed/{video_id}?{urlencode(params)}"


def build_youtube_watch_url(video_id: str, *, start: int | None = None) -> str:
    """Build a canonical short ``youtu.be`` watch URL."""
    base = f"https://youtu.be/{video_id}"
    if start is not None and start > 0:
        return f"{base}?t={start}"
    return base


def is_remote_url(source: str) -> bool:
    """Return True when *source* points to an external HTTP/HTTPS/protocol-relative URI."""
    low = source.strip().lower()
    return low.startswith("http://") or low.startswith("https://") or low.startswith("//")


def resolve_local_path(source: str, docname: str, srcdir: Path) -> Path:
    """Resolve a Sphinx-style source path (either ``/root/rel`` or doc-relative)."""
    cleaned = source.strip()
    if cleaned.startswith("/"):
        return (srcdir / cleaned.lstrip("/")).resolve()
    doc_dir = (srcdir / docname).parent
    candidate = (doc_dir / cleaned).resolve()
    if candidate.exists():
        return candidate
    src_candidate = (srcdir / cleaned).resolve()
    if src_candidate.exists():
        return src_candidate
    return candidate


def copy_media_asset(src_path: Path, dest_dir: Path) -> str:
    """Copy *src_path* into *dest_dir* under a content-hashed filename and return basename."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(src_path.read_bytes()).hexdigest()[:10]
    out_name = f"{src_path.stem}-{digest}{src_path.suffix.lower()}"
    target = dest_dir / out_name
    if not target.exists():
        tmp = dest_dir / f".tmp-{os.getpid()}-{out_name}"
        shutil.copyfile(src_path, tmp)
        os.replace(tmp, target)
    return out_name
