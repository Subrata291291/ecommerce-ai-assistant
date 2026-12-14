import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.rag.retrieval.retriever import retrieve_policy_context
from app.rag.generation.answer_generator import generate_policy_answer


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/policy",
    tags=["Policy RAG"],
)


class PolicyChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=1000,
    )

    @field_validator("message")
    @classmethod
    def validate_message(cls, value):
        value = value.strip()

        if not value:
            raise ValueError("Message cannot be empty.")

        return value


@router.post("/chat")
def policy_chat(request: PolicyChatRequest):

    try:
        query = request.message

        documents = retrieve_policy_context(
            query=query,
            top_k=12,
            candidate_k=24,
        )

        answer = generate_policy_answer(
            query=query,
            retrieved_documents=documents,
        )

        retrieved_sections = list(
            dict.fromkeys(
                document.get("metadata", {}).get("section_title")
                for document in documents
                if document.get("metadata", {}).get("section_title")
            )
        )

        return {
            "success": True,
            "question": query,
            "answer": answer,
            "retrieved_sections": retrieved_sections,
        }

    except Exception:
        logger.exception("Policy chat request failed")

        raise HTTPException(
            status_code=502,
            detail="Policy assistant is temporarily unavailable.",
        )
