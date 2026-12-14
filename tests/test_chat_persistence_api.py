import uuid

from sqlalchemy import delete
from fastapi.testclient import TestClient

from app.database.session import SessionLocal
from app.main import app
from app.models.user import User


def test_authenticated_chat_persists_context_and_conversation_management(monkeypatch):
    calls = []
    answers = iter([
        "Binary search repeatedly halves the sorted range.",
        "It has logarithmic time complexity.",
    ])

    async def fake_generate(message, **kwargs):
        calls.append((message, kwargs))
        return next(answers)

    monkeypatch.setattr("app.api.chat.generate_chat_response", fake_generate)
    user_id = None

    try:
        with TestClient(app) as client:
            registration = client.post(
                "/api/v1/auth/register",
                json={
                    "full_name": "Chat Persistence Test",
                    "email": f"chat-{uuid.uuid4().hex}@example.com",
                    "password": "ScholarAI-test-Password-42!",
                },
            )
            assert registration.status_code == 201
            user_id = registration.json()["id"]

            login = client.post(
                "/api/v1/auth/login",
                json={
                    "email": registration.json()["email"],
                    "password": "ScholarAI-test-Password-42!",
                },
            )
            assert login.status_code == 200
            assert login.json()["refresh_token"]
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

            first_turn = client.post(
                "/api/v1/chat",
                headers=headers,
                json={"message": "Explain binary search."},
            )
            assert first_turn.status_code == 200
            conversation_id = first_turn.json()["conversation_id"]

            follow_up = client.post(
                "/api/v1/chat",
                headers=headers,
                json={
                    "message": "What is its time complexity?",
                    "conversation_id": conversation_id,
                },
            )
            assert follow_up.status_code == 200
            assert calls[1] == (
                "What is its time complexity?",
                {
                    "conversation_context": (
                        "user: Explain binary search.\n"
                        "assistant: Binary search repeatedly halves the sorted range."
                    )
                },
            )

            detail = client.get(
                f"/api/v1/conversations/{conversation_id}",
                headers=headers,
            )
            assert detail.status_code == 200
            assert [message["role"] for message in detail.json()["messages"]] == [
                "user", "assistant", "user", "assistant"
            ]

            renamed = client.patch(
                f"/api/v1/conversations/{conversation_id}",
                headers=headers,
                json={"title": "Binary search review"},
            )
            assert renamed.status_code == 200
            assert renamed.json()["title"] == "Binary search review"

            deleted = client.delete(
                f"/api/v1/conversations/{conversation_id}",
                headers=headers,
            )
            assert deleted.status_code == 204
            assert client.get(
                f"/api/v1/conversations/{conversation_id}",
                headers=headers,
            ).status_code == 404
    finally:
        if user_id is not None:
            with SessionLocal() as db:
                db.execute(delete(User).where(User.id == uuid.UUID(user_id)))
                db.commit()
