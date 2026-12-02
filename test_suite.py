import os
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_petronexa.db"
os.environ["ENVIRONMENT"] = "testing"

import math
import pytest
from fastapi.testclient import TestClient

from main import app
from physics import DrillingHydraulicsEngine, WellSegment, NozzleInput
from cementing_engine import CementingEngine, PrimaryCementingInput
from reservoir import ReservoirEngineeringEngine as R
from security import get_password_hash, verify_password, validate_password_strength
from export_suite import generate_excel_workbook, generate_pptx_deck


def test_security_hashing_and_policy():
    ok, _ = validate_password_strength("weak")
    assert not ok
    ok, _ = validate_password_strength("StrongPass123")
    assert ok
    hashed = get_password_hash("StrongPass123")
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_password("StrongPass123", hashed)
    assert not verify_password("WrongPass123", hashed)


def test_hydraulics_tvd_and_exports():
    eng = DrillingHydraulicsEngine(12.0, 500.0, 10000.0, 20.0, 15.0, true_vertical_depth_ft=8000.0)
    eng.add_segment(WellSegment("DP", 0.0, 10000.0, 5.0, 4.276, 8.5, 12.0, 20.0, 15.0))
    eng.add_nozzle(NozzleInput(12, 3))
    res = eng.solve()
    assert math.isclose(res["hydrostatic_pressure_psi"], 12.0 * 0.052 * 8000.0)
    assert res["ecd_ppg"] >= 12.0
    assert res["standpipe_pressure_psi"] > res["total_annular_dp_psi"]

    diag = {"severity": "GREEN", "pore_limit": 9.0, "frac_limit": 15.0, "detailed_diagnosis": "OK"}
    xlsx = generate_excel_workbook({"name": "Test Well"}, res, diag)
    assert len(xlsx.getvalue()) > 1000
    pptx = generate_pptx_deck({"name": "Test Well"}, res, diag)
    assert len(pptx.getvalue()) > 1000


def test_cementing_and_reservoir():
    cem = CementingEngine().design_primary_job(
        PrimaryCementingInput(hole_diameter_in=8.5, casing_od_in=7.0, casing_id_in=6.276, interval_length_ft=5000.0)
    )
    assert cem["lead_slurry_volume_bbl"] > 0
    assert cem["tail_slurry_volume_bbl"] > 0

    rp = R.properties(100, 0.8, 0.2, 0.3, 100)
    assert math.isclose(rp["net_rock_volume_acft"], 80.0)


def test_api_endpoints():
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        email = "v2test@example.com"
        client.post("/api/v1/auth/register", json={
            "email": email,
            "password": "StrongPass123",
            "username": "petronexa_engineer",
            "company_name": "PetroNexa",
        })
        tok = client.post("/api/v1/auth/login", data={"username": email, "password": "StrongPass123"}).json()["access_token"]
        me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {tok}"})
        assert me.status_code == 200
        assert me.json()["email"] == email
