"""The header's status: memory of the app's processes and the Trash count."""
from fastapi.testclient import TestClient

from app.main import app


def test_status_reports_memory_and_trash():
    with TestClient(app) as c:
        sid = c.post("/api/sessions", json={}).json()["id"]
        before = c.get("/api/system/status").json()
        assert before["memory"]["total"] > 10_000_000  # a Python backend uses well over 10 MB
        assert before["memory"]["parts"][0]["label"] == "Backend"
        assert before["memory"]["system_total"] > before["memory"]["total"]
        c.delete(f"/api/sessions/{sid}")
        assert c.get("/api/system/status").json()["trash"]["sessions"] == before["trash"]["sessions"] + 1
