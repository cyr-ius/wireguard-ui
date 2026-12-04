"""Public endpoints: the health check reveals no version nor configuration."""

from __future__ import annotations

import re

import pytest

from backend.app.config import app_settings

from .conftest import ClientFactory

pytestmark = pytest.mark.anyio


async def test_health_reveals_only_the_status(api: ClientFactory) -> None:
    response = await (await api()).get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


async def test_the_csp_refuses_inline_scripts(api: ClientFactory) -> None:
    response = await (await api()).get("/api/health")

    csp = response.headers["Content-Security-Policy"]
    script_src = next(d for d in csp.split(";") if d.strip().startswith("script-src"))
    assert "'unsafe-inline'" not in script_src


async def test_swagger_ui_has_no_inline_script(
    api: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_settings, "swagger_enabled", True)

    response = await (await api()).get("/api/docs")

    assert response.status_code == 200
    scripts = re.findall(r"<script([^>]*)>", response.text)
    assert scripts and all('src="' in attributes for attributes in scripts)
    assert (await (await api()).get("/api/static/swagger/swagger-init.js")).status_code == 200
