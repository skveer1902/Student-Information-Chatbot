# Student Information Chatbot System

A web app that lets university students, faculty, and administrators ask for academic and administrative information in plain English.

---
## Table of Contents
1. [How It Works](#how-it-works)
2. [Features](#features)
3. [Results](#results)
4. [Technology Stack](#technology-stack)
5. [Project Structure](#project-structure)
6. [Setup](#setup)
7. [Running Locally](#running-locally)
8. [Tests and Load Test](#tests-and-load-test)
9. [Testing Accounts](#testing-accounts)
10. [API Overview](#api-overview)
11. [Known Limitations](#known-limitations)

---
## How It Works
1. The user logs in as a student, faculty member, or admin and receives a session token.
2. Each chat message goes to GPT-4o with a role-specific prompt that lists only the endpoints that role may use.
3. The model replies with one endpoint (for example `CALL API: /get_tuition_details/ID0001`).
4. The backend checks the reply against that role's allowlist, calls the route in-process with the user's own token, and formats the answer.
5. Every data route re-checks the role and ownership, so a student can only see their own records even if the model is tricked into asking for someone else's.

## Features
- Plain-English questions routed by GPT-4o to role-scoped REST endpoints for 3 roles.
- Session tokens, per-role endpoint allowlist, and per-record ownership checks (prompt-injection resistant).
- Fully async chat path: `AsyncOpenAI` plus one shared in-process HTTP client, so requests do not block each other.
- MySQL in production; SQLite via `DATABASE_URL` for local runs and tests.
- React interface with login, chat, profile, help, and menu panels.
- pytest suite and a load-test script that run without an OpenAI key; GitHub Actions CI.

## Results
Measured with `loadtest.py`, which replaces GPT-4o with an async stand-in that waits **0.8 s** per call (no API key needed), on a laptop VM.

| Concurrent users | Succeeded | p50 | p95 |
|---|---|---|---|
| 1 | 1/1 | 0.81 s | 0.81 s |
| 10 | 10/10 | 0.85 s | 0.86 s |
| 100 | 100/100 | 1.19 s | 1.34 s |
| 500 | 500/500 | 2.65 s | 3.40 s |

Before this change, the chat handler made a blocking OpenAI call and built a new HTTP client per request inside an async route, so requests ran one at a time: with the same 0.8 s stand-in, 10 concurrent users each waited about 10.7 s.

17 automated tests cover login and sessions, answers for every role, unrelated questions, LLM failures, unknown records, direct-access attempts, and prompt-injection attempts.

## Technology Stack
| Layer | Technology |
|-------|------------|
| Backend | FastAPI, SQLAlchemy, MySQL (SQLite for local/tests), OpenAI SDK (AsyncOpenAI), httpx |
| Frontend | React 18, Axios |
| Testing | pytest, FastAPI TestClient, GitHub Actions |

## Project Structure
```text
chatbot-env/
├── requirements.txt
├── backend/app/
│   ├── main.py          # login, logout, /chat (LLM routing + allowlist)
│   ├── auth.py          # session tokens, role and ownership guard
│   ├── database.py      # engine (DATABASE_URL or MYSQL_* settings)
│   ├── models.py        # ORM tables
│   ├── load_data.py     # create tables and load /data CSVs
│   ├── loadtest.py      # concurrency test with simulated model latency
│   ├── nl_to_sql.py     # experimental text-to-SQL helper (not wired in)
│   ├── routers/         # student.py, faculty.py, admin.py
│   └── tests/           # pytest suite + fake async LLM
└── frontend/src/        # App.js, components/
data/                    # sample CSVs (100 students, 100 faculty, 15 admins, ...)
```

## Setup
```bash
cd chatbot-env
pip install -r requirements.txt
```

**backend/app/.env**
```
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o            # optional
# Either a full URL...
DATABASE_URL=sqlite:///./chatbot.db
# ...or MySQL settings
MYSQL_USER=...
MYSQL_PASSWORD=...
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_DB=student_chatbot
```

Load the sample data once:
```bash
cd chatbot-env/backend/app
python load_data.py
```

## Running Locally
```bash
# Backend
cd chatbot-env/backend/app
uvicorn main:app --reload --port 8000

# Frontend (create-react-app project, see frontend/ReactSetup.txt)
cd chatbot-env/frontend
npm start
```
API: `http://127.0.0.1:8000` (docs at `/docs`). UI: `http://localhost:3000`.

## Tests and Load Test
```bash
cd chatbot-env/backend/app
python -m pytest -q tests
python loadtest.py --users 100 --delay 0.8
```

## Testing Accounts
| Role | User ID | Password |
|------|---------|----------|
| Student | ID0003 | mia35 |
| Faculty | F005   | martinez123 |
| Admin   | adm_007| grace123 |

## API Overview
All data routes need `Authorization: Bearer <token>` from `/login`.

| Role | Endpoints |
|------|-----------|
| public | `POST /login`, `POST /logout`, `POST /chat`, `GET /health` |
| student (own records) | `/get_student_info/{id}`, `/get_tuition_details/{id}`, `/get_id_card/{id}`, `/get_academic_calendar`, `/get_job_postings`, `/get_emergency_contacts` |
| faculty | `/faculty/get_student_info/{student_id}`, `/faculty/get_student_attendance/{student_id}`, `/faculty/get_student_academic_records/{student_id}`, `/faculty/get_info/{own id}`, `/faculty/get_calendar` |
| admin | `/admin/get_student_info/{student_id}`, `/admin/get_tuition_details/{student_id}`, `/admin/get_id_card/{student_id}`, `/admin/get_student_attendance/{student_id}`, `/admin/get_info/{own id}`, `/admin/get_calendar_events` |

## Known Limitations
- Sample passwords are stored in plain text; hash them (for example with bcrypt) before any real deployment.
- Sessions live in memory, so they reset when the server restarts and do not share across workers.
- Load-test numbers use a simulated model delay; real GPT-4o latency varies.
