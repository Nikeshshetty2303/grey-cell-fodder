"""Smoke test for the app skeleton: wiring, static mount, and the flat-layout import path."""

from fastapi.testclient import TestClient

import main


def test_health() -> None:
    with TestClient(main.app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "phase": "0"}


def test_frontend_is_served() -> None:
    with TestClient(main.app) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "Grey Cell Fodder" in response.text
