"""
ScholarAI Chat API.
"""

import logging
import uuid

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.database.session import get_db
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.user import User

from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
)

from app.services.chat_service import (
    generate_chat_response,
)

from app.services.llm_providers.exceptions import (
    LLMProviderError,
)
from app.services.conversation_context_service import (
    conversation_context_service,
    ConversationContextError,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="Ask ScholarAI a question",
    description=(
        "Accepts an academic question and returns an "
        "AI-generated response using ScholarAI's integrated "
        "LLM provider and response intelligence pipeline."
    ),
)
async def chat(
    request: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ChatResponse:
    """
    Process an academic question through the
    integrated ScholarAI chat workflow.
    """

    conversation = None
    context_text = None

    if request.conversation_id is not None:
        conversation = db.scalar(
            select(Conversation).where(
                Conversation.id == request.conversation_id,
                Conversation.user_id == current_user.id,
                Conversation.is_archived.is_(False),
            )
        )

        if conversation is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found.",
            )

        try:
            context = conversation_context_service.get_conversation_context(
                db=db,
                conversation_id=conversation.id,
                user_id=current_user.id,
            )
            context_text = "\n".join(
                f"{item.role}: {item.content}"
                for item in context.messages
            )[-3000:] or None
        except ConversationContextError as exc:
            logger.exception("Unable to load conversation context.")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found.",
            ) from exc

    try:
        if context_text:
            answer = await generate_chat_response(
                request.message,
                conversation_context=context_text,
            )
        else:
            answer = await generate_chat_response(request.message)

    except LLMProviderError as exc:
        logger.exception(
            "LLM provider failure during chat generation."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "ScholarAI's response generation service "
                "is temporarily unavailable."
            ),
        ) from exc

    except RuntimeError as exc:
        logger.exception(
            "Chat generation failed."
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    if conversation is None:
        conversation = Conversation(
            id=request.conversation_id or uuid.uuid4(),
            user_id=current_user.id,
        )
        db.add(conversation)

    if not conversation.title:
        title = " ".join(request.message.split())
        conversation.title = title[:77] + ("…" if len(title) > 77 else "")

    conversation.updated_at = datetime.now(timezone.utc)
    message_time = datetime.now(timezone.utc)
    db.add_all([
        Message(
            conversation_id=conversation.id,
            role="user",
            content=request.message,
            created_at=message_time,
        ),
        Message(
            conversation_id=conversation.id,
            role="assistant",
            content=answer,
            created_at=message_time + timedelta(microseconds=1),
        ),
    ])

    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.exception("Unable to persist chat messages.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to save this conversation. Please try again.",
        ) from exc

    return ChatResponse(
        answer=answer,
        conversation_id=conversation.id,
        status="success",
    )
