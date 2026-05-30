from __future__ import annotations

from typing import Optional
from pydantic import BaseModel
from pydantic import Field


class CreateUserRequest(BaseModel):
    userId: Optional[str] = None


class PostTextRequest(BaseModel):
    userId: str
    text: str


class LikePostRequest(BaseModel):
    userId: str
    postId: str


class FollowUserRequest(BaseModel):
    userId: str
    targetUserId: str


class UpdatePersonalityRequest(BaseModel):
    userId: str
    text: str


class FeedRequest(BaseModel):
    userId: str
    k: int = 10


class LoginRequest(BaseModel):
    userId: str
# ── Request model ─────────────────────────────────────────────────────────────
 
class ReplyPostRequest(BaseModel):
    userId: str  = Field(..., description="ID of the user writing the reply")
    postId: str  = Field(..., description="ID of the post being replied to")
    text:   str  = Field(..., min_length=1, max_length=500, description="Reply text")
 
 