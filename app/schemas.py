"""Pydantic schemas for request/response validation."""
from pydantic import BaseModel, Field
from typing import List, Optional


class Message(BaseModel):
    role: str = Field(..., description="Either 'user' or 'assistant'")
    content: str = Field(..., description="Message content")


class ChatRequest(BaseModel):
    messages: List[Message] = Field(..., description="Full conversation history")


class Recommendation(BaseModel):
    name: str = Field(..., description="Assessment name from catalog")
    url: str = Field(..., description="Catalog URL for the assessment")
    test_type: str = Field(..., description="Test type code(s)")


class ChatResponse(BaseModel):
    reply: str = Field(..., description="Agent's response text")
    recommendations: List[Recommendation] = Field(
        default_factory=list,
        description="Empty when gathering context/refusing; 1-10 items when recommending"
    )
    end_of_conversation: bool = Field(
        default=False,
        description="True only when the agent considers the task complete"
    )


class HealthResponse(BaseModel):
    status: str = "ok"
