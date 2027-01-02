"""WireGuard reload: ``wg syncconf`` reads a private file, never ``/dev/stdin``."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from backend.app.database import AsyncSessionLocal
from backend.app.models import WireGuardServer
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


async def test_the_server_config_is_private_even_when_it_was_not(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config_file = tmp_path / "wg0.conf"
    config_file.write_text("old content, longer than nothing")
    config_file.chmod(0o644)
    monkeypatch.setattr(wireguard, "CONFIG_FILE", str(config_file))
    async with AsyncSessionLocal() as db:
        db.add(WireGuardServer(address="10.0.0.1/24", private_key="spriv", public_key="spub"))
        await db.commit()

    await wireguard.write_server_config()

    assert stat.S_IMODE(config_file.stat().st_mode) == 0o600
    assert "spriv" in config_file.read_text() and "old content" not in config_file.read_text()
