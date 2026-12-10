# MediSupply AI — Predictive Medicine Rescue & Supply Intelligence

Full-stack healthcare supply-chain intelligence platform built with **FastAPI + SQLite + SciPy MILP + scikit-learn** on the backend and **React + TypeScript + Vite + Tailwind CSS** on the frontend.

> **Synthetic Demonstration Notice:** All data is synthetic demonstration data. The system is not connected to live hospital pharmacy or patient systems and does not perform clinical substitutions. All counterfactual and simulation outputs are labeled as **SIMULATED ESTIMATE**.

---

## Architecture Overview

- **Backend (`backend/`)**
  - FastAPI REST API (`/api/v1/*`) with SQLite WAL persistence, database triggers, atomic stock reservation/execution/invalidation safeguards, and `origin_batch_id` lineage tracking.
  - **Module A (`forecaster.py`)**: 14-day walk-forward historical backtesting comparing 7-day Moving Average, Holt Linear Trend, and Ridge Lag Forecaster with 80%/95% prediction intervals and FEFO stockout risk scoring.
  - **Module B (`expiry_engine.py`)**: Batch-level FEFO consumption allocation, projected unused wastage at expiry, and cold-chain/shelf-life recipient matching.
  - **Module C (`optimizer.py`)**: Safety-constrained SciPy MILP lateral redistribution optimizer with persisted donor/batch rejection logs.
  - **Module D (`digital_twin.py`)**: Non-mutating 3-arm counterfactual Digital Twin (`NO_INTERVENTION`, `AI_REDISTRIBUTION`, `PROCUREMENT_INTERVENTION`) supporting 5 shock modes.
  - **Module E (`procurement_xai.py`)**: Net-deficit supplier purchase recommendations, Explainable AI decision cards, and immutable audit logs.
- **Frontend (`frontend/`)**
  - Responsive Navy / White / Teal dashboard with 8 connected operational modules:
    1. **Command Center** — KPIs, interactive SVG supply topology, priority alerts, expiry highlights, counterfactual summary, and demo baseline reset.
    2. **Inventory Intelligence** — Facility cards, medicine catalog, batch inventory with QA status safeguards, `origin_batch_id` lineage trace, and criticality policy editor.
    3. **Predictive Stockouts** — Forecast table, model MAE/RMSE backtest comparison, and SVG demand/confidence interval chart.
    4. **Expiry Rescue** — FEFO rank, wastage exposure, and matched recipient facilities.
    5. **Smart Redistribution** — MILP optimizer trigger, stale proposal sweep, safety-gate rejections log, and human-in-the-loop **Approve / Reject / Invalidate / Execute** controls.
    6. **Digital Twin** — Per-shortage counterfactual matrix and interactive 3-arm shock simulator.
    7. **Procurement Intelligence** — Net-deficit recommendations, PO creation, and PO approval/rejection workflow.
    8. **Explainable AI & Audit Centre** — Structured causal decision cards and filterable immutable audit logs with JSON state diffs.

---

## Windows Setup & Run Instructions

### Prerequisites

- **Python 3.11+** (tested with Python 3.14 in `.venv`)
- **Node.js 20+** & **npm** (tested with Node v24.14.0, npm 11.9.0)

### 1. Backend Setup (PowerShell)

If `.venv` is not yet created:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

Start the FastAPI backend server (from the repository root):

```powershell
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- API base URL: `http://127.0.0.1:8000/api/v1`
- Swagger UI docs: `http://127.0.0.1:8000/docs`
- SQLite database is automatically initialized and deterministically seeded on startup.

### 2. Frontend Setup (PowerShell — Second Terminal)

```powershell
cd frontend
npm install
npm run dev
```

- Dashboard URL: `http://localhost:5173`
- Vite automatically proxies `/api` and `/health` requests to `http://127.0.0.1:8000` (configured in `frontend/vite.config.ts`). To point to a custom backend URL, set `VITE_API_BASE_URL` in `frontend/.env.local`.

### 3. Production Build (Frontend)

```powershell
npm --prefix frontend run build
```

Output is emitted to `frontend/dist/`.

---

## Verification Commands (PowerShell)

Run the complete backend test suite (Phase 1 DB safeguards, Phase 2 intelligence algorithms, Phase 3 API integration):

```powershell
.venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests -v
```

Run the frontend TypeScript check and Vite production bundle:

```powershell
npm --prefix frontend run build
```

---

## Live Deployment Architecture (Render + Vercel)

### Backend (Render Docker Web Service + Persistent SQLite Disk)

Because MediSupply AI enforces integrity rules using SQLite WAL pragmas and `CREATE TRIGGER` safeguards (`database.py`), deploying the backend with a persistent disk (`render.yaml` + `backend/Dockerfile`) preserves all Phase 1 database safeguards with zero dialect changes:

- Blueprint: `render.yaml` (`rootDir: backend`, `dockerfilePath: ./Dockerfile`, `healthCheckPath: /api/v1/health`)
- Persistent disk mounted at `/data` with `DATABASE_URL=sqlite:////data/medisupply.db`
- `CORS_ORIGINS`: comma-separated list of allowed frontend origins (e.g. `https://your-app.vercel.app`)
- `CORS_ORIGIN_REGEX`: optional regex for preview deployments (e.g. `https://.*\.vercel\.app`)

### Frontend (Vercel)

- Root directory: `frontend` (`frontend/vercel.json`)
- Build command: `npm run build`
- Output directory: `dist`
- Environment variable: `VITE_API_BASE_URL=https://<your-render-backend>.onrender.com`
