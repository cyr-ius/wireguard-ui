"""Public endpoints: the health check reveals no version nor configuration."""

from __future__ import annotations

import pytest

from .conftest import ClientFactory

pytestmark = pytest.mark.anyio


async def test_health_reveals_only_the_status(api: ClientFactory) -> None:
    response = await (await api()).get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}
