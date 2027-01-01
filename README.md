# Propella CRM

A multi-tenant real-estate CRM. **FastAPI** + **MongoDB** backend, **React** (Create React App) + **Tailwind** frontend. Each organization only sees its own data.

## Status

The app is part-way through a v1 to v2 rewrite. Only the v2 features are live.

| Feature | State |
|---|---|
| Organizations, invites, login, profile | Working |
| Users, roles and permissions ([rules](docs/PRD_permissions.md)) | Working |
| Leads: notes, timeline, assignment, archive, re-churn, CSV/Excel upload | Working |
| Dashboard, user reports, settings | Working |
| Properties, meetings, deals | UI exists, v2 API not ported yet |
| Payroll, audit logs | UI exists, not connected to a v2 API yet |
| Lead groups, pipeline, Meta ads, Twilio calling | Not ported, hidden in the UI |

Route files in `backend/routes/` that are not included in `server.py` are v1 code. **Do not mount them as they are:** they have no organization filter and would mix customers' data.

## Run with Docker Compose

```bash
cp backend/.env.example backend/.env
# Set JWT_SECRET in backend/.env. The API does not start without it.
docker compose up --build
docker compose exec backend python seed_superadmin.py --email you@example.com
```

The last command prints the superadmin password once.

- App: http://localhost:3000
- API docs: http://localhost:8000/docs
- Health check: http://localhost:8000/health

Log in as the superadmin and create an organization. Its admin gets an invite by email, so set `RESEND_API_KEY`. The admin then adds users, who each get a one-time temporary password.

## Configuration

Set in `backend/.env`. Never commit that file.

| Variable | Required | Description |
|---|---|---|
| `JWT_SECRET` | Yes | Random, at least 32 characters. Changing it logs everyone out. |
| `MONGO_URL` | Yes in Docker | Defaults to `mongodb://localhost:27017`. |
| `DB_NAME` | No | Defaults to `propella`. The older name `MONGO_DB` also works. |
| `RESEND_API_KEY` | For invites | [Resend](https://resend.com) API key. |
| `EMAIL_FROM` | No | Sender address for invites. |
| `APP_URL` | For invites | Public URL of the frontend, used in invite links. |

The frontend calls `/api` on its own host. Set `REACT_APP_BACKEND_URL` to use a different API host.

## Run without Docker

Needs Python 3.12, Node 20 and MongoDB.

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# In .env, set JWT_SECRET and change MONGO_URL to mongodb://localhost:27017
uvicorn server:app --reload --port 8000
```

```bash
cd frontend
npm install
REACT_APP_BACKEND_URL=http://localhost:8000 npm start
```

## Tests

The API tests need a real MongoDB. They create a temporary database and drop it afterwards.

```bash
docker run -d --rm --name propella-test-db -p 27018:27017 mongo:7
cd backend
pip install -r requirements-dev.txt
TEST_MONGO_URL=mongodb://localhost:27018 pytest
```

## Passwords

- New and reset accounts get a random temporary password, which must be changed at first login.
- Earlier versions gave every account the same password. It is no longer accepted: an admin must reset those users. An organization's admin can still log in with it, but must change it straight away.
- Changing or resetting a password logs out every other session of that account.
- To reset a superadmin: `python seed_superadmin.py --email you@example.com --reset`

## Postman

Import `postman/Propella-CRM-v2.postman_collection.json` with `Local.postman_environment.json`. The `DubaiProp-Hub-CRM` collection is for v1.
