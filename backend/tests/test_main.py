"""Public endpoints: the health check reveals no version nor configuration."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from backend.app.config import app_settings
from backend.app.main import CSP_NONCE_PLACEHOLDER, _index_response

from .conftest import ClientFactory

pytestmark = pytest.mark.anyio


async def test_health_reveals_only_the_status(api: ClientFactory) -> None:
    response = await (await api()).get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def _directive(csp: str, name: str) -> str:
    return next(d.strip() for d in csp.split(";") if d.strip().startswith(name))


async def test_the_csp_refuses_inline_scripts_and_styles(api: ClientFactory) -> None:
    client = await api()
    first = (await client.get("/api/health")).headers["Content-Security-Policy"]
    second = (await client.get("/api/health")).headers["Content-Security-Policy"]

    assert "'unsafe-inline'" not in first
    assert _directive(first, "script-src") == "script-src 'self'"
    assert re.fullmatch(r"style-src 'self' 'nonce-[\w-]{24}'", _directive(first, "style-src"))
    for directive in ("base-uri 'self'", "form-action 'self'", "object-src 'none'"):
        assert _directive(first, directive.split()[0]) == directive
    assert "https:" not in first  # fonts and images are self-hosted
    # A fresh nonce on every response.
    assert _directive(first, "style-src") != _directive(second, "style-src")


def test_index_html_gets_the_nonce_of_its_response(tmp_path: Path) -> None:
    index = tmp_path / "index.html"
    index.write_text(
        f'<style nonce="{CSP_NONCE_PLACEHOLDER}"></style>'
        f'<app-root ngCspNonce="{CSP_NONCE_PLACEHOLDER}"></app-root>'
    )

    response = _index_response(index, "n0nce")

    assert (
        response.body.decode()
        == '<style nonce="n0nce"></style><app-root ngCspNonce="n0nce"></app-root>'
    )
    assert response.headers["Cache-Control"] == "no-store"


async def test_swagger_ui_has_no_inline_script(
    api: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_settings, "swagger_enabled", True)

    response = await (await api()).get("/api/docs")

    assert response.status_code == 200
    scripts = re.findall(r"<script([^>]*)>", response.text)
    assert scripts and all('src="' in attributes for attributes in scripts)
    assert (await (await api()).get("/api/static/swagger/swagger-init.js")).status_code == 200
