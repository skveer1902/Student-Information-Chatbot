"""Session tokens and role/ownership checks.

Every data endpoint is protected by `guard(<role>)`. A user can only reach the
routes of their own role, and can only read records that belong to them:

* students: only their own student_id
* faculty: any student, but only their own faculty profile
* admins: any student, but only their own admin profile

Because the chat endpoint calls these same routes with the user's own token,
a prompt-injected model reply such as "CALL API: /get_student_info/ID0002"
is refused by the server instead of leaking another student's data.
"""

import secrets
from typing import Dict, Optional

from fastapi import Header, HTTPException, Request

# token -> {"role": ..., "id": ...}
SESSIONS: Dict[str, Dict[str, str]] = {}


def create_session(role: str, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = {"role": role, "id": user_id}
    return token


def end_session(token: Optional[str]) -> None:
    if token:
        SESSIONS.pop(token, None)


def _token_from_header(authorization: Optional[str]) -> Optional[str]:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def current_user(authorization: Optional[str] = Header(default=None)) -> Dict[str, str]:
    token = _token_from_header(authorization)
    user = SESSIONS.get(token) if token else None
    if not user:
        raise HTTPException(status_code=401, detail="Please log in first.")
    return user


# Which path parameter must match the logged-in user's own id, per role.
_OWN_ID_PARAM = {
    "student": {"student_id"},
    "faculty": {"faculty_id"},
    "admin": {"admin_id"},
}


def guard(required_role: str):
    """Router dependency: correct role, and own records only."""

    def _check(request: Request, authorization: Optional[str] = Header(default=None)):
        user = current_user(authorization)
        if user["role"] != required_role:
            raise HTTPException(status_code=403, detail="Not allowed for your role.")
        for param in _OWN_ID_PARAM[required_role]:
            value = request.path_params.get(param)
            if value is not None and value != user["id"]:
                raise HTTPException(status_code=403, detail="You can only view your own records.")
        return user

    return _check
