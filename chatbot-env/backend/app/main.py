import os
import re
import logging
from contextlib import asynccontextmanager
from typing import Dict, List, Optional

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import text

from auth import create_session, current_user, end_session, _token_from_header
from database import engine
from routers import student, faculty, admin

load_dotenv()
log = logging.getLogger("chatbot")

OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o")

# ---------------------------------------------------------------------------
# Endpoints the model may choose, per role. "{self}" is filled with the
# logged-in user's id; "{student_id}" is any student id. The model's answer
# must match one of these patterns before anything is called, and the route
# itself re-checks role and ownership (see auth.py).
# ---------------------------------------------------------------------------
ENDPOINTS: Dict[str, List[str]] = {
    "student": [
        "/get_student_info/{self}",
        "/get_tuition_details/{self}",
        "/get_id_card/{self}",
        "/get_academic_calendar",
        "/get_job_postings",
        "/get_emergency_contacts",
    ],
    "faculty": [
        "/faculty/get_student_info/{student_id}",
        "/faculty/get_student_attendance/{student_id}",
        "/faculty/get_student_academic_records/{student_id}",
        "/faculty/get_info/{self}",
        "/faculty/get_calendar",
    ],
    "admin": [
        "/admin/get_student_info/{student_id}",
        "/admin/get_tuition_details/{student_id}",
        "/admin/get_id_card/{student_id}",
        "/admin/get_student_attendance/{student_id}",
        "/admin/get_info/{self}",
        "/admin/get_calendar_events",
    ],
}

_ID = r"[A-Za-z0-9_-]{1,50}"


def allowed_patterns(role: str, user_id: str) -> List[re.Pattern]:
    out = []
    for ep in ENDPOINTS[role]:
        rx = re.escape(ep).replace(re.escape("{self}"), re.escape(user_id))
        rx = rx.replace(re.escape("{student_id}"), _ID)
        out.append(re.compile(rf"^{rx}$"))
    return out


def system_prompt(role: str, user_id: str) -> str:
    lines = "\n".join(f"- {ep.replace('{self}', user_id)}" for ep in ENDPOINTS[role])
    return (
        f"You assist a university {role} (id {user_id}).\n"
        "Pick the single endpoint that answers the user's question and reply with exactly one line:\n"
        "CALL API: /endpoint\n"
        "Replace {student_id} with the student id the user mentions. "
        "If no endpoint fits, reply: NONE\n\n"
        f"Endpoints:\n{lines}"
    )


# ---------------------------------------------------------------------------
# Shared clients (created once, reused by every request)
# ---------------------------------------------------------------------------
_llm = None
_internal: Optional[httpx.AsyncClient] = None


def get_llm():
    """Async OpenAI client, created lazily so the app starts without a key."""
    global _llm
    if _llm is None:
        from openai import AsyncOpenAI

        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise HTTPException(status_code=503, detail="OPENAI_API_KEY is not set.")
        _llm = AsyncOpenAI(api_key=api_key)
    return _llm


def set_llm(client) -> None:
    """Swap in another client (used by tests and the load test)."""
    global _llm
    _llm = client


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _internal
    # In-process calls to our own routes: no network hop, no hard-coded port.
    _internal = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://app")
    yield
    await _internal.aclose()


app = FastAPI(title="Student Information Chatbot", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(student.router)
app.include_router(faculty.router)
app.include_router(admin.router)


class LoginRequest(BaseModel):
    role: str
    user_id: str
    password: str


class ChatRequest(BaseModel):
    message: str
    user_id: Optional[str] = None  # kept for older clients; identity comes from the token


LOGIN_TABLES = {
    "student": ("students", "id_number"),
    "faculty": ("faculty", "faculty_id"),
    "admin": ("university_admins", "admin_id"),
}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/login")
def login(req: LoginRequest):
    role = req.role.lower()
    user_id = req.user_id.strip()
    if role not in LOGIN_TABLES:
        raise HTTPException(status_code=400, detail="Invalid role selected.")
    table, id_col = LOGIN_TABLES[role]  # fixed names from the map above, never user input

    with engine.connect() as conn:
        user = conn.execute(
            text(f"SELECT 1 FROM {table} WHERE {id_col} = :id AND password = :pw"),
            {"id": user_id, "pw": req.password.strip()},
        ).first()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid ID or password.")

    return {
        "status": "success",
        "message": f"{role.title()} {user_id} successfully logged in.",
        "role": role,
        "user_id": user_id,
        "token": create_session(role, user_id),
    }


@app.post("/logout")
def logout(authorization: Optional[str] = Header(default=None)):
    end_session(_token_from_header(authorization))
    return {"message": "Successfully logged out."}


@app.post("/chat")
async def chat(req: ChatRequest, authorization: Optional[str] = Header(default=None)):
    user = current_user(authorization)
    role, user_id = user["role"], user["id"]
    msg = req.message.strip()
    if not msg:
        return {"response": "Please type a question."}

    try:
        completion = await get_llm().chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": system_prompt(role, user_id)},
                {"role": "user", "content": msg[:1000]},
            ],
            temperature=0,
            max_tokens=50,
        )
    except HTTPException:
        raise
    except Exception:
        log.exception("LLM call failed")
        return {"response": "⚠️ The assistant is busy right now. Please try again."}

    reply = (completion.choices[0].message.content or "").strip()
    if not reply.startswith("CALL API:"):
        return {"response": "Sorry, I can't help with that. Try asking about your info, tuition, ID card, or the calendar."}

    path = reply[len("CALL API:"):].strip()
    if not any(p.match(path) for p in allowed_patterns(role, user_id)):
        return {"response": "🔒 That information isn't available to your account."}

    api_response = await _internal.get(path, headers={"Authorization": authorization})
    if api_response.status_code == 404:
        return {"response": "I couldn't find that record."}
    if api_response.status_code in (401, 403):
        return {"response": "🔒 That information isn't available to your account."}
    if api_response.status_code != 200:
        return {"response": "⚠️ Could not fetch the information. Please try again."}

    data = api_response.json()
    if isinstance(data, dict):
        data = "\n".join(f"{k.replace('_', ' ').title()}: {v}" for k, v in data.items())
    return {"response": str(data)}
