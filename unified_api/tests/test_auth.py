"""Unit tests for the require_api_key dependency."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app import auth


async def test_unset_key_allows_anything(monkeypatch):
    """When API_KEY is empty, the dependency is a no-op."""
    monkeypatch.setattr(auth, "API_KEY", "")
    assert await auth.require_api_key(provided=None) is None
    assert await auth.require_api_key(provided="anything") is None
    assert await auth.require_api_key(provided="") is None


async def test_correct_key_passes(monkeypatch):
    monkeypatch.setattr(auth, "API_KEY", "right-key")
    assert await auth.require_api_key(provided="right-key") is None


async def test_wrong_key_raises_401(monkeypatch):
    monkeypatch.setattr(auth, "API_KEY", "right-key")
    with pytest.raises(HTTPException) as ex:
        await auth.require_api_key(provided="wrong-key")
    assert ex.value.status_code == 401
    assert "X-API-Key" in ex.value.detail


async def test_missing_key_raises_401(monkeypatch):
    monkeypatch.setattr(auth, "API_KEY", "right-key")
    with pytest.raises(HTTPException) as ex:
        await auth.require_api_key(provided=None)
    assert ex.value.status_code == 401


async def test_empty_provided_key_raises_401(monkeypatch):
    monkeypatch.setattr(auth, "API_KEY", "right-key")
    with pytest.raises(HTTPException) as ex:
        await auth.require_api_key(provided="")
    assert ex.value.status_code == 401


async def test_close_but_wrong_raises_401(monkeypatch):
    """Off-by-one chars must fail (constant-time comparison)."""
    monkeypatch.setattr(auth, "API_KEY", "abcdef1234")
    with pytest.raises(HTTPException) as ex:
        await auth.require_api_key(provided="abcdef1235")  # last char differs
    assert ex.value.status_code == 401
