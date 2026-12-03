"""Values written to wg0.conf: one line each, keys and hosts in their real format."""

from __future__ import annotations

import base64

import pytest
from pydantic import ValidationError

from backend.app.schemas import ServerCreate, SettingsUpdate

KEY = base64.b64encode(bytes(32)).decode()
SERVER = {"address": "10.0.0.1/24", "private_key": KEY, "public_key": KEY}


def test_valid_server_and_settings_are_accepted() -> None:
    ServerCreate.model_validate({**SERVER, "postup": "iptables -A FORWARD -i %i -j ACCEPT"})
    SettingsUpdate.model_validate(
        {"endpoint_address": "vpn.example.com", "dns_servers": ["1.1.1.1", "dns.example.com"]}
    )


@pytest.mark.parametrize(
    ("schema", "values"),
    [
        (ServerCreate, {**SERVER, "postup": "true\n[Peer]"}),
        (ServerCreate, {**SERVER, "private_key": "short"}),
        (SettingsUpdate, {"endpoint_address": "vpn.example.com\nPostUp = id"}),
        (SettingsUpdate, {"dns_servers": ["1.1.1.1\nPostUp = id"]}),
    ],
    ids=["hook line break", "server key", "endpoint", "dns"],
)
def test_values_that_could_break_wg0_conf_are_refused(schema: type, values: dict) -> None:
    with pytest.raises(ValidationError):
        schema.model_validate(values)
