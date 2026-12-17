"""Integration tests use the configured PostgreSQL without modifying it."""
import os

import pytest
from fastapi.testclient import TestClient
import psycopg

from app.main import app


@pytest.fixture
def client():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("Set DATABASE_URL to run PostgreSQL integration tests")
    return TestClient(app)


def test_health_and_collection_pagination(client):
    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.get("/health/ready").status_code == 200
    collections = client.get("/v1/collections").json()
    assert collections["total"] == len(collections["items"])
    kremer = next(x for x in collections["items"] if x["name"] == "Kremer")
    response = client.get(f"/v1/collections/{kremer['id']}/spectra", params={"limit": 2, "include_values": True})
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == kremer["reflectance_count"]
    assert len(data["items"]) == 2
    first = data["items"][0]
    assert len(first["spectral_values"]) == first["spectral_grid"]["sample_count"]
    assert first["spectral_grid"]["wavelengths_nm"] is None
    assert first["authors"]
    assert client.get(f"/v1/spectra/{first['id']}").json() == first
    assert client.get(f"/v1/collections/{kremer['id']}/spectra", params={"limit": 501}).status_code == 422


def test_illumination_and_irregular_grid(client):
    response = client.get("/v1/illuminations", params={"include_values": True})
    assert response.status_code == 200
    items = response.json()["items"]
    assert items
    irregular = next(x for x in items if x["spectral_grid"]["wavelengths_nm"] is not None)
    assert len(irregular["spectral_values"]) == len(irregular["spectral_grid"]["wavelengths_nm"])
    assert irregular["source"] and irregular["attribution_status"]
    assert client.get(f"/v1/spectra/{irregular['id']}").json() == irregular


def test_missing_resources_and_no_writes(client):
    assert client.get("/v1/spectra/999999999").status_code == 404
    assert client.get("/v1/collections/999999999/spectra").status_code == 404
    assert client.post("/v1/collections").status_code == 405


def test_missing_database_configuration(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    client = TestClient(app)
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 503


def test_palettes_and_associated_spectra(client):
    response = client.get("/v1/palettes")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == len(data["items"])
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        expected = conn.execute("SELECT id FROM spectral.palette ORDER BY name, id").fetchall()
        assert [p["id"] for p in data["items"]] == [r[0] for r in expected]
        samples = [next((p for p in data["items"] if p["pigment_count"] > 0), None),
                   next((p for p in data["items"] if p["pigment_count"] == 0), None)]
        for palette in (p for p in samples if p is not None):
            entries = conn.execute("SELECT id, spectrum_id, position FROM spectral.palette_entry "
                                   "WHERE palette_id=%s ORDER BY position, id", (palette["id"],)).fetchall()
            assert palette["pigment_count"] == len(entries)
            assert client.get(f"/v1/palettes/{palette['id']}").json() == palette
            result = client.get(f"/v1/palettes/{palette['id']}/spectra", params={"limit": 1}).json()
            assert result["total"] == len(entries)
            assert [(x["palette_entry_id"], x["id"], x["position"]) for x in result["items"]] == entries[:1]
            if entries:
                full = client.get(f"/v1/palettes/{palette['id']}/spectra", params={"include_values": True}).json()
                assert "spectral_values" in full["items"][0]
                second = client.get(f"/v1/palettes/{palette['id']}/spectra", params={"limit": 1, "offset": 1}).json()
                assert [(x["palette_entry_id"], x["id"], x["position"]) for x in second["items"]] == entries[1:2]
    assert client.get('/v1/palettes/999999999').status_code == 404
    assert client.get('/v1/palettes/999999999/spectra').status_code == 404
    assert client.get('/v1/palettes/1/spectra', params={'limit': 0}).status_code == 422


def test_documentation_routes_are_not_published():
    client = TestClient(app)
    for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        assert client.get(path).status_code == 404
    assert client.get("/health/live").status_code == 200
