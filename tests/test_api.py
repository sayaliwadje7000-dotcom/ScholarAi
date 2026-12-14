from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.api.dependencies import get_current_user
from app.database.session import get_db
from app.services.role_service import role_service

client = TestClient(app)
api_db = MagicMock()
@pytest.fixture(autouse=True)
def authenticated_test_user(monkeypatch):
    user = SimpleNamespace(
        id=uuid.uuid4(),
        is_active=True,
    )

    previous_overrides = dict(app.dependency_overrides)

    api_db.reset_mock()
    api_db.scalar.return_value = None

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: api_db

    monkeypatch.setattr(
        role_service,
        "get_user_roles",
        lambda db, user_id: {"student"},
    )

    yield

    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous_overrides)

# ---------------------------------------------------------
# HOME AND HEALTH ENDPOINT TESTS
# ---------------------------------------------------------

def test_home_endpoint():
    response = client.get("/")

    assert response.status_code == 200

    data = response.json()

    assert data["application"] == "ScholarAI"
    assert data["status"] == "running"


def test_health_endpoint():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


# ---------------------------------------------------------
# CHAT ENDPOINT TESTS
# ---------------------------------------------------------

@patch(
    "app.api.chat.generate_chat_response",
    new_callable=AsyncMock,
)
def test_chat_endpoint(mock_generate):
    mock_generate.return_value = (
        "Machine learning enables computers to learn patterns "
        "from data and make predictions."
    )

    response = client.post(
        "/api/v1/chat",
        json={
            "message": "Explain machine learning.",
            "conversation_id": None,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "success"
    assert data["answer"] == (
        "Machine learning enables computers to learn patterns "
        "from data and make predictions."
    )
    assert uuid.UUID(data["conversation_id"])
    saved_messages = api_db.add_all.call_args.args[0]
    assert [message.role for message in saved_messages] == ["user", "assistant"]

    mock_generate.assert_awaited_once_with(
        "Explain machine learning."
    )


@patch(
    "app.api.chat.generate_chat_response",
    new_callable=AsyncMock,
)
def test_chat_strips_message_whitespace(mock_generate):
    mock_generate.return_value = "This is a test answer."

    response = client.post(
        "/api/v1/chat",
        json={
            "message": "   Explain machine learning.   ",
            "conversation_id": None,
        },
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "This is a test answer."

    mock_generate.assert_awaited_once_with(
        "Explain machine learning."
    )


@patch(
    "app.api.chat.generate_chat_response",
    new_callable=AsyncMock,
)
def test_chat_rejects_unknown_conversation_id(mock_generate):
    conversation_id = str(uuid.uuid4())
    response = client.post(
        "/api/v1/chat",
        json={
            "message": "Explain neural networks.",
            "conversation_id": conversation_id,
        },
    )

    assert response.status_code == 404
    mock_generate.assert_not_awaited()


@patch("app.api.chat.conversation_context_service.get_conversation_context")
@patch("app.api.chat.generate_chat_response", new_callable=AsyncMock)
def test_chat_uses_owned_history_and_persists_follow_up(
    mock_generate,
    mock_get_context,
):
    conversation_id = uuid.uuid4()
    api_db.scalar.return_value = SimpleNamespace(
        id=conversation_id,
        user_id=uuid.uuid4(),
        title="Earlier question",
        is_archived=False,
    )
    mock_get_context.return_value = SimpleNamespace(messages=[
        SimpleNamespace(role="user", content="Explain binary search."),
        SimpleNamespace(role="assistant", content="It searches sorted data."),
    ])
    mock_generate.return_value = "It divides the remaining range in half."

    response = client.post(
        "/api/v1/chat",
        json={
            "message": "How does it reduce the search space?",
            "conversation_id": str(conversation_id),
        },
    )

    assert response.status_code == 200
    assert response.json()["conversation_id"] == str(conversation_id)
    mock_generate.assert_awaited_once_with(
        "How does it reduce the search space?",
        conversation_context=(
            "user: Explain binary search.\n"
            "assistant: It searches sorted data."
        ),
    )
    assert [message.role for message in api_db.add_all.call_args.args[0]] == [
        "user", "assistant"
    ]


@patch(
    "app.api.chat.generate_chat_response",
    new_callable=AsyncMock,
)
def test_chat_returns_generated_answer(mock_generate):
    expected_answer = (
        "A neural network is a computational model inspired "
        "by interconnected neurons."
    )

    mock_generate.return_value = expected_answer

    response = client.post(
        "/api/v1/chat",
        json={
            "message": "What is a neural network?",
            "conversation_id": None,
        },
    )

    assert response.status_code == 200
    assert response.json()["answer"] == expected_answer


# ---------------------------------------------------------
# INPUT VALIDATION TESTS
# ---------------------------------------------------------

def test_chat_rejects_empty_message():
    response = client.post(
        "/api/v1/chat",
        json={
            "message": "",
            "conversation_id": None,
        },
    )

    assert response.status_code == 422


def test_chat_rejects_invalid_message_type():
    response = client.post(
        "/api/v1/chat",
        json={
            "message": 123,
            "conversation_id": None,
        },
    )

    assert response.status_code == 422


def test_chat_rejects_whitespace_only_message():
    response = client.post(
        "/api/v1/chat",
        json={
            "message": "     ",
            "conversation_id": None,
        },
    )

    assert response.status_code == 422


def test_chat_rejects_message_exceeding_max_length():
    response = client.post(
        "/api/v1/chat",
        json={
            "message": "a" * 5001,
            "conversation_id": None,
        },
    )

    assert response.status_code == 422


def test_chat_rejects_whitespace_only_conversation_id():
    response = client.post(
        "/api/v1/chat",
        json={
            "message": "Explain machine learning.",
            "conversation_id": "     ",
        },
    )

    assert response.status_code == 422


def test_chat_validation_error_response_structure():
    response = client.post(
        "/api/v1/chat",
        json={
            "message": "",
            "conversation_id": None,
        },
    )

    assert response.status_code == 422

    data = response.json()

    assert "detail" in data
    assert isinstance(data["detail"], list)
    assert len(data["detail"]) > 0

    error = data["detail"][0]

    assert error["loc"] == ["body", "message"]
    assert error["type"] == "string_too_short"


# ---------------------------------------------------------
# LLM ERROR-HANDLING TESTS
# ---------------------------------------------------------

@patch(
    "app.api.chat.generate_chat_response",
    new_callable=AsyncMock,
)
def test_chat_returns_503_when_llm_is_unavailable(mock_generate):
    mock_generate.side_effect = RuntimeError(
        "Cannot connect to Ollama. Ensure Ollama is running."
    )

    response = client.post(
        "/api/v1/chat",
        json={
            "message": "Explain machine learning.",
            "conversation_id": None,
        },
    )

    assert response.status_code == 503

    data = response.json()

    assert data["detail"] == (
        "Cannot connect to Ollama. Ensure Ollama is running."
    )


@patch(
    "app.api.chat.generate_chat_response",
    new_callable=AsyncMock,
)
def test_chat_returns_503_when_llm_times_out(mock_generate):
    mock_generate.side_effect = RuntimeError(
        "The AI model took too long to respond. Please try again."
    )

    response = client.post(
        "/api/v1/chat",
        json={
            "message": "Explain neural networks.",
            "conversation_id": None,
        },
    )

    assert response.status_code == 503

    assert "too long to respond" in response.json()["detail"]


# ---------------------------------------------------------
# CORS TESTS
# ---------------------------------------------------------

def test_cors_allows_local_frontend_origin():
    response = client.options(
        "/api/v1/chat",
        headers={
            "Origin": "http://127.0.0.1:5500",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200

    assert (
        response.headers["access-control-allow-origin"]
        == "http://127.0.0.1:5500"
    )


def test_cors_allows_localhost_frontend_origin():
    response = client.options(
        "/api/v1/chat",
        headers={
            "Origin": "http://localhost:5500",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200

    assert (
        response.headers["access-control-allow-origin"]
        == "http://localhost:5500"
    )


def test_cors_rejects_unconfigured_origin():
    response = client.options(
        "/api/v1/chat",
        headers={
            "Origin": "http://example.com",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert (
        "access-control-allow-origin"
        not in response.headers
    )
