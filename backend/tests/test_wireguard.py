"""WireGuard reload: ``wg syncconf`` reads a private file, never ``/dev/stdin``."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from backend.app.services import wireguard

STRIPPED = "[Interface]\nPrivateKey = secret\n"


async def test_reload_passes_the_stripped_config_in_a_private_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, object] = {}

    async def fake_run(*args: str, stdin: str | None = None) -> str:
        if args[0] == "wg-quick":
            return STRIPPED
        path = Path(args[3])
        seen.update(
            args=args,
            stdin=stdin,
            content=path.read_text(),
            mode=stat.S_IMODE(os.stat(path).st_mode),
            path=path,
        )
        return ""

    monkeypatch.setattr(wireguard, "_run", fake_run)

    await wireguard.reload_peers("wg0")

    assert seen["args"][:3] == ("wg", "syncconf", "wg0")
    assert seen["args"][3] != "/dev/stdin"
    assert seen["stdin"] is None
    assert seen["content"] == STRIPPED + "\n"
    assert seen["mode"] == 0o600
    assert not Path(seen["path"]).exists()  # removed after use


async def test_reload_failure_raises_and_removes_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    paths: list[str] = []

    async def fake_run(*args: str, stdin: str | None = None) -> str:
        if args[0] == "wg-quick":
            return STRIPPED
        paths.append(args[3])
        raise wireguard.WireGuardError("boom")

    monkeypatch.setattr(wireguard, "_run", fake_run)

    with pytest.raises(wireguard.WireGuardError):
        await wireguard.reload_peers("wg0")
    assert paths and not Path(paths[0]).exists()
