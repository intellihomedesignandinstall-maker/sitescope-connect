"""Talking to SiteScope, and checking what it sends.

The connector holds no SiteScope logic: it pairs with a one-time code, asks for updates, and checks that each build
is signed by SiteScope for this house before it can be installed.
"""

from __future__ import annotations

import base64
import json
from typing import Any

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import const


class SiteScopeError(Exception):
    """SiteScope said no (status: unpaired, revoked, lapsed, ...) or couldn't be reached (status: offline)."""

    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


async def call(hass: HomeAssistant, action: str, body: dict[str, Any], secret: str | None = None) -> dict[str, Any]:
    """POST one action to the SiteScope function."""
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["x-install-secret"] = secret
    try:
        async with async_get_clientsession(hass).post(
            const.API_URL, json={"action": action, **body}, headers=headers, timeout=aiohttp.ClientTimeout(total=30)
        ) as resp:
            data = await resp.json(content_type=None)
            status = resp.status
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise SiteScopeError("offline", f"Couldn't reach SiteScope ({type(err).__name__}).") from err
    if not isinstance(data, dict):
        raise SiteScopeError("offline", "SiteScope sent something unexpected.")
    if status != 200:
        default = {401: "unpaired", 403: "refused", 404: "bad_code", 409: "refused"}.get(status, "offline")
        raise SiteScopeError(str(data.get("status") or default), str(data.get("error") or f"SiteScope answered {status}."))
    return data


def signed_text(install: str, job: str, version: int, files: dict[str, str]) -> bytes:
    """The exact text SiteScope signs (the same as signedText() in the function: JSON.stringify of this shape)."""
    body = {"install": install, "job": job, "version": version, "files": [[k, files[k]] for k in sorted(files)]}
    return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()


def verify(install: str, job: str, build: dict[str, Any], public_key: str | None = None) -> bool:
    """True only if the build is signed by SiteScope's key, for this install and job, unchanged."""
    # cryptography ships with Home Assistant core
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key or const.PUBLIC_KEY, validate=True))
        files = build["files"]
        if not isinstance(files, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items()):
            return False
        key.verify(base64.b64decode(build["sig"], validate=True), signed_text(install, job, int(build["version"]), files))
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return False
    return True
