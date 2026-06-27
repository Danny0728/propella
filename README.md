# DubaiProp Hub CRM (CRM Telephony)

A full-stack **real-estate CRM** with **telephony (Twilio)**, **lead pipeline**, **properties**, **meetings**, **deals & commission**, **payroll**, **attendance / activity**, **reports / exports**, and **audit logging**. The backend is a **FastAPI** service on **MongoDB**; the frontend is a **React** (Create React App) dashboard with **Tailwind CSS**.

---

## What this project does

| Area | Capabilities |
|------|----------------|
| **Auth** | JWT login; roles **admin**, **manager**, **hr**, **executive**; user lifecycle (register, update, reset password, activate/deactivate, soft delete, restore). |
| **Leads** | CRUD, notes, assignment (incl. batch modes), CSV upload, re-churn processing, filtering and search. |
| **Calls** | Twilio outbound (VoIP agents), manual call logs, Twilio webhooks (voice, status, recording). |
| **Properties** | Inventory CRUD, restore archived. |
| **Meetings** | Schedule / update / complete; ties to leads and properties. |
| **Deals** | Deal pipeline with value and commission-related flows. |
| **Payroll** | Monthly generation (admin), slips, PDF export; driven by meetings, deals, attendance, and app config. |
| **Admin** | Dashboard stats, agent type (VoIP vs normal), Twilio number pool, recording management. |
| **Config & branding** | App-wide settings (headlines, targets, payout numbers, etc.). |
| **Reports** | Audit logs, executive reports, full export, attendance, reminders. |
| **Activity** | Heartbeats, login/logout events, stats. |

On first startup, the API **seeds** a default **admin** user if none exists (see [Default admin](#default-admin-seeding)).

---

## Architecture

```mermaid
flowchart LR
  subgraph client [Browser]
    UI[React SPA]
  end
  subgraph docker [Docker Compose local]
    FE[Frontend :3000]
    BE[FastAPI :8000]
  end
  subgraph data [Data]
    Mongo[(MongoDB Atlas or self-hosted)]
  end
  subgraph telco [Optional]
    Twilio[Twilio Voice / webhooks]
  end
  UI --> FE
  FE -->|proxy /api| BE
  BE --> Mongo
  BE --> Twilio
```

- **Frontend** (`frontend/`): CRA + React Router + Axios. In Docker, `package.json` **`proxy`** targets the **backend** service (`http://backend:8000`), so browser calls to `/api/*` go to the API.
- **Backend** (`backend/`): FastAPI app in `server.py`, routes under `routes/`, shared `database.py` (Motor collections), `auth.py`, `models.py`, `audit.py`, `twilio_service.py`.
- **Database**: Single logical DB (default name **`crm_telephony`**, overridable via `MONGO_DB`). Collections include `users`, `leads`, `properties`, `meetings`, `deals`, `payroll`, `call_logs`, `config`, `audit_logs`, and others—see `database.py`.

---

## Tech stack

| Layer | Choices |
|--------|---------|
| API | Python 3.12, **FastAPI**, **Uvicorn**, **Pydantic** v2 |
| Data | **MongoDB** via **Motor** 3.7 + **PyMongo** 4.15 |
| Auth | **JWT** (PyJWT), **bcrypt** password hashes |
| Integrations | **Twilio** SDK; **openpyxl**, **fpdf2**, **pdfplumber** for exports/PDF |
| Frontend | **React 19**, **react-router-dom** 6, **axios**, **Tailwind** 3, **lucide-react** / **react-icons** |
| Runtime | **Docker Compose** for local dev (optional bare-metal run) |

---

## Repository layout

```
crm-backend/
├── backend/                 # FastAPI application
│   ├── server.py            # App entry, lifespan (seed, indexes), /api/health
│   ├── database.py          # Mongo client, db name, collection handles
│   ├── auth.py              # JWT, password helpers, role guards
│   ├── models.py            # Pydantic request/response models
│   ├── audit.py             # Audit logging helper
│   ├── twilio_service.py    # Twilio voice / calls
│   ├── routes/              # API routers (auth, leads, calls, …)
│   ├── Dockerfile
│   ├── requirements.txt
│   └── .env.example         # Template only (no secrets)
├── frontend/                # React SPA
│   ├── src/
│   │   ├── App.js           # Routes, layout, auth shell
│   │   ├── pages/           # Dashboard, Leads, Admin, …
│   │   ├── components/      # Sidebar, Header
│   │   ├── contexts/        # AuthContext
│   │   └── utils/api.js     # Axios instance + token
│   └── package.json
├── postman/                 # API collection + environments
├── docker-compose.yml       # backend + frontend
├── .gitignore               # excludes backend/.env
└── README.md
```

---

## Prerequisites

- **Docker** and **Docker Compose** (recommended), *or*
- **Python 3.12+**, **Node 20+**, and a reachable **MongoDB** (e.g. Atlas).

---

## Configuration (environment variables)

Create **`backend/.env`** from **`backend/.env.example`**. **Never commit `backend/.env`** (it is listed in `.gitignore`).

| Variable | Required | Description |
|----------|----------|-------------|
| `MONGO_URL` | Yes* | MongoDB URI (`mongodb://…` or `mongodb+srv://…`). |
| `MONGO_DB` | No | Database name (default **`crm_telephony`**). |
| `JWT_SECRET` | **Production: yes** | Secret for signing JWTs. Defaults to a dev value in code—**override in production**. |
| `TWILIO_ACCOUNT_SID` | For telephony | Twilio account SID. |
| `TWILIO_AUTH_TOKEN` | For telephony | Twilio auth token. |
| `TWILIO_PHONE_NUMBER` | For telephony | Twilio caller ID / number. |
| `APP_DOMAIN` | Webhooks | Public base URL / domain used for Twilio webhook URLs (see `twilio_service.py`). |

\*The app falls back to `mongodb://localhost:27017` only if `MONGO_URL` is unset—fine for local Mongo, not for Docker-to-Atlas unless you set it in `.env`.

### MongoDB Atlas tips

1. **Database Access**: create a database user; put user + password in the URI (URL-encode special characters in the password).
2. **Network Access**: allow your IP or `0.0.0.0/0` for broad dev access (tighten for production).
3. **Connection string**: use **Connect → Drivers**; include `/crm_telephony` in the path or rely on `MONGO_DB`.

---

## Running locally (Docker Compose)

From the **repository root**:

```bash
cp backend/.env.example backend/.env
# Edit backend/.env — set MONGO_URL (and optional vars)

docker compose up --build
```

- **API**: http://localhost:8000 — interactive docs at http://localhost:8000/docs  
- **Frontend**: http://localhost:3000  
- **Health**: `GET http://localhost:8000/api/health` returns overall status, Twilio flag, and a **`mongodb`** object (ping, resolved host from `MONGO_URL`, database name, collection counts) useful for debugging—consider restricting detail in hardened production (see [Security notes](#security-notes)).

Stop containers: `docker compose down`. Remove leftover one-off containers: `docker compose down --remove-orphans`.

---

## Running without Docker (optional)

**Backend**

```bash
cd backend
python -m venv .venv && source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
# Ensure backend/.env exists
uvicorn server:app --reload --host 0.0.0.0 --port 8000
```

**Frontend**

```bash
cd frontend
npm install
```

Set **`REACT_APP_BACKEND_URL`** to your API base (e.g. `http://localhost:8000`) if the app is not using the CRA proxy to the same host.

```bash
REACT_APP_BACKEND_URL=http://localhost:8000 npm start
```

---

## Default admin seeding

On startup, `server.py` runs **`seed_admin()`**: if no user with `username: "admin"` exists, it creates one with a **default password** defined in code (**`Kunalmainadmin`** in the current seed). **Change this user’s password in production** (or create a new admin and deactivate the seed).

---

## API overview

- **Base path**: `/api/...`
- **Auth**: Most routes expect `Authorization: Bearer <JWT>` from `POST /api/auth/login`.
- **OpenAPI**: `/docs` (Swagger UI), `/redoc`
- **Major routers** (prefixes):  
  `/api/auth`, `/api/leads`, `/api/agents`, `/api/properties`, `/api/meetings`, `/api/deals`, `/api/payroll`, `/api/config`, `/api/admin`, `/api/activity`, `/api/calls`, `/api` (reports, audit, attendance, reminders, Twilio webhooks—see `routes/*.py`).

Role gates (admin vs HR vs executive) are enforced in route dependencies—**403** when insufficient.

---

## Postman

In **`postman/`**:

| File | Purpose |
|------|---------|
| `DubaiProp-Hub-CRM.postman_collection.json` | Full collection; **Login** tests save **`token`** to the active **environment** and collection. |
| `Local.postman_environment.json` | `baseUrl` = `http://localhost:8000` |
| `Kapsons-Production.postman_environment.json` | Example `baseUrl` = `https://kapsonsinvestments.com` (adjust if your API is on another host/path) |

Import the collection and an environment, select the environment, run **Auth → Login**, then other folders (Bearer uses `{{token}}`).

---

## Frontend routes (authenticated app)

After login: `/`, `/leads`, `/calls`, `/agents`, `/admin`, `/properties`, `/meetings`, `/deals`, `/payroll`, `/reports`, `/settings`, `/audit-logs` — see `frontend/src/App.js`.

---

## Security notes

1. **`JWT_SECRET`**: set a long random value in production; never use the default.
2. **`/api/health`**: extended Mongo metadata is convenient for ops but exposes host and coarse counts to anyone who can hit the URL—simplify or gate if the endpoint is public.
3. **Secrets**: keep `backend/.env`, production Twilio creds, and live Postman tokens out of git.
4. **CORS**: current API allows broad origins—tighten for production if needed.

---

## Troubleshooting

| Symptom | Things to check |
|---------|------------------|
| Mongo **auth failed** | Atlas user/password, IP allowlist, correct `MONGO_URL`. |
| **ImportError** Motor/PyMongo | Use pinned versions in `requirements.txt` (Motor 3.7+ with PyMongo 4.9+). |
| Frontend **can’t reach API** in Docker | Confirm `proxy` in `frontend/package.json` points to `http://backend:8000`; browser calls `/api/...` on port 3000. |
| **401** on API | Login again; send `Authorization: Bearer ...`; check `JWT_SECRET` matches between instances. |
| Twilio **not configured** | Set Twilio env vars; health shows `twilio_configured: false` when `TWILIO_ACCOUNT_SID` is missing. |

---

## License / ownership

Project-specific; set your license and org name as needed.

If you want this README to mention a specific **company name**, **support contact**, or **deployment platform** (e.g. VPS, Railway), add a short section at the end for your team.

docker exec propella-backend-1 python seed_superadmin.py --email you@example.com --password YourPass@123
