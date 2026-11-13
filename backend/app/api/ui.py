"""The built Angular app, served from the same port as the API so no dev server is needed day to day.

This is the login shell: it holds no data. Everything it shows comes from /api, which stays behind the session guard.
"""

import base64
import hashlib
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app import config
from app.security_headers import page_policy

router = APIRouter()

NOT_BUILT = "The UI is not built. Run .\\tasks.ps1 run."


def _file_in(root: Path, path: str) -> Path | None:
    """The file `path` names inside `root`, or None: a missing file, a directory, or a path that climbs out."""
    try:
        target = (root / path).resolve()
    except (OSError, ValueError):  # a NUL byte, or a name Windows refuses
        return None
    return target if target.is_relative_to(root) and target.is_file() else None


_INLINE_SCRIPT = re.compile(r"<script(?![^>]*\ssrc=)[^>]*>(.*?)</script>", re.DOTALL)
_policies: dict[Path, tuple[tuple[int, int], str]] = {}


def _policy_for(index: Path) -> str:
    """The page's policy, allowing the build's inline script by its hash. Re-read when a new build replaces the file."""
    stat = index.stat()
    stamp = (stat.st_mtime_ns, stat.st_size)
    cached = _policies.get(index)
    if cached is None or cached[0] != stamp:
        html = index.read_text(encoding="utf-8")
        hashes = tuple(base64.b64encode(hashlib.sha256(m.encode()).digest()).decode() for m in _INLINE_SCRIPT.findall(html))
        _policies[index] = cached = (stamp, page_policy(hashes))
    return cached[1]


@router.get("/{path:path}", include_in_schema=False)
def ui(path: str) -> FileResponse:
    if path == "api" or path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not found")  # an unknown API path is never the page
    root = config.UI_DIR.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=404, detail=NOT_BUILT)
    found = _file_in(root, path) if path else None
    if found:
        return FileResponse(found)
    if "." in path.rsplit("/", 1)[-1]:  # looks like an asset, so a missing one is a 404, not the page
        raise HTTPException(status_code=404, detail="Not found")
    # a client route: Angular takes over
    return FileResponse(index, headers={"Cache-Control": "no-cache", "Content-Security-Policy": _policy_for(index)})
