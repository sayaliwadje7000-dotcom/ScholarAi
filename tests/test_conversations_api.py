import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user
from app.database.session import get_db
from app.main import app
from app.services.role_service import role_service


def test_conversation_history_is_user_scoped(monkeypatch):
    user = SimpleNamespace(id=uuid.uuid4(), is_active=True)
    db = MagicMock()
    db.scalar.return_value = None
    previous_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(role_service, "get_user_roles", lambda db, user_id: {"student"})

    try:
        conversation_id = str(uuid.uuid4())
        with TestClient(app) as client:
            history = client.get("/api/v1/conversations")
            detail = client.get(f"/api/v1/conversations/{conversation_id}")
            renamed = client.patch(
                f"/api/v1/conversations/{conversation_id}",
                json={"title": "Updated title"},
            )
            deleted = client.delete(f"/api/v1/conversations/{conversation_id}")

        assert history.status_code == 200
        assert history.json() == {"conversations": []}
        assert detail.status_code == 404
        assert renamed.status_code == 404
        assert deleted.status_code == 404
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
