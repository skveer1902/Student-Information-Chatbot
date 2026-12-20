import os
import sys
import tempfile

import pytest

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

_db = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_db}"

import load_data  # noqa: E402
import main  # noqa: E402
from fake_llm import FakeLLM  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

load_data.load()


@pytest.fixture
def client():
    main.set_llm(FakeLLM())
    with TestClient(main.app) as c:
        yield c


def login(c, role, user_id, password):
    r = c.post("/login", json={"role": role, "user_id": user_id, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture
def student(client):
    return login(client, "student", "ID0001", "allison97")


@pytest.fixture
def first_rows():
    rows = {}
    for name in ["faculty", "university_admins"]:
        rows[name] = next(load_data.read_csv(os.path.join(load_data.DATA_DIR, f"{name}.csv")))
    return rows
