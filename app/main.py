"""Read-only HTTP access to the spectral catalogue."""
import os
from contextlib import contextmanager
from typing import Annotated, Literal

import psycopg
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from psycopg.rows import dict_row

app = FastAPI(title="Spectral Catalogue API", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)
origins = [origin.strip() for origin in os.environ.get("CORS_ORIGINS", "").split(",") if origin.strip()]
if origins:
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET"], allow_headers=["*"])
PageSize = Annotated[int, Query(ge=1, le=500)]
Offset = Annotated[int, Query(ge=0)]
SpectrumType = Literal["reflectance", "illumination"]


@contextmanager
def database():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise HTTPException(status_code=503, detail="Database configuration unavailable")
    try:
        with psycopg.connect(url, connect_timeout=5, row_factory=dict_row) as conn:
            with conn.transaction():
                conn.execute("SET TRANSACTION READ ONLY")
                conn.execute("SET LOCAL statement_timeout = '10s'")
                yield conn
    except psycopg.Error:
        # Connection strings and database diagnostics must not be sent to clients.
        raise HTTPException(status_code=503, detail="Database unavailable") from None


SPECTRUM_SUMMARY = """
    s.id, s.name, s.spectrum_type, s.collection_id,
    g.start_nm, g.step_nm, g.sample_count,
    CASE WHEN g.wavelengths_nm IS NULL
         THEN g.start_nm + (g.sample_count - 1) * g.step_nm
         ELSE g.wavelengths_nm[g.sample_count] END AS end_nm,
    i.category AS illumination_category, src.name AS source,
    i.value_unit, i.attribution_status, i.selection_status
"""
SPECTRUM_FROM = """
    FROM spectral.spectrum s
    JOIN spectral.spectral_grid g ON g.id = s.spectral_grid_id
    LEFT JOIN spectral.illumination i ON i.spectrum_id = s.id
    LEFT JOIN spectral.source src ON src.id = i.source_id
"""
SPECTRUM_DETAIL = """
    s.spectral_values, g.wavelengths_nm, s.classification_code,
    s.lab_l, s.lab_a, s.lab_b, s.xyz_x, s.xyz_y, s.xyz_z,
    s.rgb_r, s.rgb_g, s.rgb_b, s.hue, s.chroma, s.density,
    i.quantity, i.normalization_method, i.normalization_details,
    i.source_version, i.source_collection, i.source_key, i.source_url, i.source_record,
    COALESCE((SELECT jsonb_agg(jsonb_build_object('name', a.name, 'role', sa.role,
                        'identity_status', a.identity_status) ORDER BY a.name)
              FROM spectral.spectrum_author sa JOIN spectral.author a ON a.id=sa.author_id
              WHERE sa.spectrum_id=s.id), '[]'::jsonb) AS authors,
    COALESCE((SELECT jsonb_object_agg(p.name, p.value) FROM spectral.illumination_property p
              WHERE p.spectrum_id=s.id), '{}'::jsonb) AS illumination_properties
"""


def spectrum(row, include_values):
    """Present regular and irregular grids using the same stable envelope."""
    grid = {k: row.pop(k) for k in ("start_nm", "step_nm", "end_nm", "sample_count")}
    if include_values:
        grid["wavelengths_nm"] = row.pop("wavelengths_nm")
        values = row.pop("spectral_values")
        row["spectral_values"] = values
    row["spectral_grid"] = grid
    return row


@app.get("/health/live", tags=["health"])
def liveness():
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"])
def readiness():
    with database() as conn:
        # Check actual catalogue access, not just the PostgreSQL socket.
        conn.execute("SELECT 1 FROM spectral.spectrum LIMIT 1").fetchone()
    return {"status": "ok"}


@app.get("/v1/collections", tags=["collections"])
def collections():
    with database() as conn:
        rows = conn.execute("""
            SELECT c.id, c.name, c.description, count(s.id) AS spectrum_count,
                   count(s.id) FILTER (WHERE s.spectrum_type='reflectance') AS reflectance_count,
                   count(s.id) FILTER (WHERE s.spectrum_type='illumination') AS illumination_count
            FROM spectral.collection c LEFT JOIN spectral.spectrum s ON s.collection_id=c.id
            GROUP BY c.id ORDER BY c.name, c.id
        """).fetchall()
    return {"items": rows, "total": len(rows)}


PALETTE_COLUMNS = "p.id, p.key, p.name, p.type, p.style, p.region, p.approximate_start_year, p.approximate_end_year, p.collection_id"


@app.get("/v1/palettes", tags=["palettes"])
def palettes():
    with database() as conn:
        rows = conn.execute("SELECT " + PALETTE_COLUMNS + ", count(e.id) AS pigment_count "
                            "FROM spectral.palette p LEFT JOIN spectral.palette_entry e ON e.palette_id=p.id "
                            "GROUP BY p.id ORDER BY p.name, p.id").fetchall()
    return {"items": rows, "total": len(rows)}


@app.get("/v1/palettes/{palette_id}", tags=["palettes"])
def palette_detail(palette_id: int):
    with database() as conn:
        row = conn.execute("SELECT " + PALETTE_COLUMNS + ", count(e.id) AS pigment_count "
                           "FROM spectral.palette p LEFT JOIN spectral.palette_entry e ON e.palette_id=p.id "
                           "WHERE p.id=%s GROUP BY p.id", (palette_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Palette not found")
    return row


@app.get("/v1/palettes/{palette_id}/spectra", tags=["palettes"])
def palette_spectra(palette_id: int, limit: PageSize = 100, offset: Offset = 0,
                    include_values: bool = False):
    with database() as conn:
        if not conn.execute("SELECT 1 FROM spectral.palette WHERE id=%s", (palette_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Palette not found")
        total = conn.execute("SELECT count(*) AS n FROM spectral.palette_entry WHERE palette_id=%s",
                             (palette_id,)).fetchone()["n"]
        columns = SPECTRUM_SUMMARY + (", " + SPECTRUM_DETAIL if include_values else "")
        rows = conn.execute("SELECT " + columns + ", e.id AS palette_entry_id, e.position " + SPECTRUM_FROM +
                            " JOIN spectral.palette_entry e ON e.spectrum_id=s.id "
                            "WHERE e.palette_id=%s ORDER BY e.position, e.id LIMIT %s OFFSET %s",
                            (palette_id, limit, offset)).fetchall()
    return {"items": [spectrum(r, include_values) for r in rows], "total": total, "limit": limit, "offset": offset}


@app.get("/v1/collections/{collection_id}/spectra", tags=["collections"])
def collection_spectra(collection_id: int, limit: PageSize = 100, offset: Offset = 0,
                       include_values: bool = False, spectrum_type: SpectrumType | None = None):
    with database() as conn:
        if not conn.execute("SELECT 1 FROM spectral.collection WHERE id=%s", (collection_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Collection not found")
        where = "WHERE s.collection_id=%s AND (%s::text IS NULL OR s.spectrum_type=%s)"
        params = (collection_id, spectrum_type, spectrum_type)
        total = conn.execute("SELECT count(*) AS n FROM spectral.spectrum s " + where, params).fetchone()["n"]
        columns = SPECTRUM_SUMMARY + (", " + SPECTRUM_DETAIL if include_values else "")
        rows = conn.execute("SELECT " + columns + SPECTRUM_FROM + where + " ORDER BY s.id LIMIT %s OFFSET %s",
                            (*params, limit, offset)).fetchall()
    return {"items": [spectrum(r, include_values) for r in rows], "total": total, "limit": limit, "offset": offset}


@app.get("/v1/spectra/{spectrum_id}", tags=["spectra"])
def spectrum_detail(spectrum_id: int):
    with database() as conn:
        row = conn.execute("SELECT " + SPECTRUM_SUMMARY + ", " + SPECTRUM_DETAIL + SPECTRUM_FROM + " WHERE s.id=%s",
                           (spectrum_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Spectrum not found")
    return spectrum(row, True)


@app.get("/v1/illuminations", tags=["illumination"])
def illuminations(limit: PageSize = 100, offset: Offset = 0, include_values: bool = False):
    with database() as conn:
        total = conn.execute("SELECT count(*) AS n FROM spectral.illumination").fetchone()["n"]
        columns = SPECTRUM_SUMMARY + (", " + SPECTRUM_DETAIL if include_values else "")
        rows = conn.execute("SELECT " + columns + SPECTRUM_FROM +
                            " WHERE s.spectrum_type='illumination' ORDER BY s.id LIMIT %s OFFSET %s",
                            (limit, offset)).fetchall()
    return {"items": [spectrum(r, include_values) for r in rows], "total": total, "limit": limit, "offset": offset}
