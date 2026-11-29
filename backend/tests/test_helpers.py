"""SPA file serving: only regular files inside the frontend directory are returned."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.app.helpers import resolve_safe_path


@pytest.fixture
def frontend(tmp_path: Path) -> Path:
    """Return a frontend directory with one asset, next to a file outside of it."""
    root = tmp_path / "frontend"
    (root / "assets").mkdir(parents=True)
    (root / "assets" / "app.js").write_text("")
    (tmp_path / "secret.txt").write_text("")
    (root / "link.txt").symlink_to(tmp_path / "secret.txt")
    return root.resolve()


def test_asset_inside_the_frontend_is_served(frontend: Path) -> None:
    assert (
        resolve_safe_path("assets/app.js", frontend) == frontend / "assets" / "app.js"
    )


@pytest.mark.parametrize(
    "path",
    [
        "../secret.txt",  # relative traversal
        str(Path("/etc/passwd")),  # absolute path replaces the root when joined
        "link.txt",  # symlink pointing outside the frontend
        "assets",  # directory
        "assets/app.js\x00.png",  # null byte: rejected instead of a 500 error
        "",
    ],
)
def test_paths_outside_or_unsafe_are_rejected(frontend: Path, path: str) -> None:
    assert resolve_safe_path(path, frontend) is None
