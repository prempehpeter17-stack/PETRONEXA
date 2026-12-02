# PetroNexa v2.0 — Petroleum Engineering Intelligence Platform

PetroNexa is a modernized, security-hardened petroleum engineering workspace built with **Streamlit** and **FastAPI**.

## Key Features
- **Drilling Hydraulics & Diagnostics (API RP 13D):** Multi-segment drill string modeling with True Vertical Depth (TVD) hydrostatics, internal drill-pipe and annular friction loss, bit nozzle pressure drop, ECD, Standpipe Pressure (SPP), and automated pore/fracture gradient window safety diagnostics.
- **3D Wellbore Trajectory:** Interactive 3D S-Well directional trajectory visualizer with Kick-Off Point (KOP), build, hold, drop-off, and azimuth controls.
- **Primary Cementing & Plug Engineering:** Two-stage lead/tail hydrostatic U-tube balancing, cement sack estimation, plug bumping pressure calculation, and Halliburton/Schlumberger volume benchmarking.
- **Reservoir Engineering Suite:** Rock & fluid volumetric properties (HCPV), linear Darcy flow, steady/pseudosteady-state radial flow, productivity index, Vogel IPR curves, and Havlena-Odeh material balance.
- **Executive Export Suite (PDF, Excel & PowerPoint):**
  - Technical Engineering Report (`.pdf`) with embedded dynamic pressure-window profile charts.
  - Multi-sheet Styled Workbook (`.xlsx`) with live Excel formulas and embedded bar charts.
  - Executive Presentation Deck (`.pptx`) with KPI summary cards and dynamic ECD profile visuals.
- **Hardened Security:** PBKDF2-HMAC-SHA256 (600,000 iterations), strict password complexity rules, brute-force login rate limiting & lockout protection, XSS sanitization, and HTTP security headers.

## Quick Start

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

### Optional FastAPI Backend
```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```
