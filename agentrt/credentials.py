"""Credential broker: issues short-lived, scope-limited on-behalf-of (OBO) tokens.

In production this is an RFC 8693 token exchange against the enterprise IdP. Here it is an
HMAC-signed token with the same shape of guarantees:
  * bound to (tenant, user, resource, scopes), expires quickly;
  * handed only to tool handlers / downstream services, never placed in model context or the event log.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time

from .types import Principal


class CredentialBroker:
    def __init__(self, secret: bytes | None = None, ttl: int = 900):
        self.secret = secret or os.urandom(32)
        self.ttl = ttl

    def _sign(self, body: bytes) -> str:
        return base64.urlsafe_b64encode(hmac.new(self.secret, body, hashlib.sha256).digest()).decode().rstrip("=")

    def issue(self, principal: Principal, resource: str, scopes: tuple[str, ...] = ("default",)) -> str:
        claims = {"tid": principal.tenant_id, "sub": principal.user_id, "aud": resource,
                  "scp": list(scopes), "exp": int(time.time()) + self.ttl}
        body = base64.urlsafe_b64encode(json.dumps(claims, separators=(",", ":")).encode()).decode().rstrip("=")
        return f"obo.{body}.{self._sign(body.encode())}"

    def verify(self, token: str, resource: str, scope: str = "default") -> dict:
        try:
            prefix, body, sig = token.split(".")
        except ValueError as e:
            raise PermissionError("malformed token") from e
        if prefix != "obo" or not hmac.compare_digest(sig, self._sign(body.encode())):
            raise PermissionError("bad signature")
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if claims["exp"] < time.time():
            raise PermissionError("token expired")
        if claims["aud"] != resource:
            raise PermissionError(f"token audience {claims['aud']} != {resource}")
        if scope not in claims["scp"]:
            raise PermissionError(f"scope {scope} not granted")
        return claims
