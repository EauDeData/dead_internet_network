from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from routers.db import driver
from routers.models import (
    CreateUserRequest,
    FollowUserRequest,
    LoginRequest,
    UpdatePersonalityRequest,
)

router = APIRouter(prefix="/users", tags=["users"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── Create user ───────────────────────────────────────────────────────────────

@router.post("", summary="Create a new user")
def create_user(body: CreateUserRequest):
    user_id    = body.userId or str(uuid.uuid4())
    created_at = _now()

    with driver.session() as session:
        result = session.run(
            """
            MERGE (u:User {userId: $userId})
            ON CREATE SET u.createdAt = datetime($createdAt)
            RETURN u.userId AS userId, u.createdAt AS createdAt
            """,
            userId=user_id,
            createdAt=created_at,
        )
        record = result.single()

    return {"userId": record["userId"], "createdAt": str(record["createdAt"])}


# ── Follow ────────────────────────────────────────────────────────────────────

@router.post("/follow", summary="Follow another user")
def follow_user(body: FollowUserRequest):
    if body.userId == body.targetUserId:
        raise HTTPException(status_code=400, detail="A user cannot follow themselves")

    with driver.session() as session:
        if not session.run(
            """
            MATCH (u:User {userId: $userId})
            MATCH (t:User {userId: $targetUserId})
            RETURN u, t
            """,
            userId=body.userId,
            targetUserId=body.targetUserId,
        ).single():
            raise HTTPException(status_code=404, detail="One or both users not found")

        session.run(
            """
            MATCH (u:User {userId: $userId}), (t:User {userId: $targetUserId})
            MERGE (u)-[:FOLLOWS]->(t)
            """,
            userId=body.userId,
            targetUserId=body.targetUserId,
        )

    return {"success": True}


# ── Personality ───────────────────────────────────────────────────────────────

@router.post("/personality", summary="Create / update personality for a user")
def update_personality(body: UpdatePersonalityRequest):
    created_at = _now()

    with driver.session() as session:
        if not session.run(
            "MATCH (u:User {userId: $userId}) RETURN u LIMIT 1",
            userId=body.userId,
        ).single():
            raise HTTPException(
                status_code=404, detail=f"User '{body.userId}' not found"
            )

        result = session.run(
            """
            MATCH (u:User {userId: $userId})
            CREATE (p:Personality {text: $text, createdAt: datetime($createdAt)})
            CREATE (u)-[:HAS_PERSONALITY]->(p)
            RETURN p.createdAt AS createdAt
            """,
            userId=body.userId,
            text=body.text,
            createdAt=created_at,
        )
        record = result.single()

    return {"success": True, "createdAt": str(record["createdAt"])}


# ── Mock login ────────────────────────────────────────────────────────────────

@router.post("/login", summary="Mock login — returns userId and latest personality")
def login(body: LoginRequest):
    with driver.session() as session:
        result = session.run(
            """
            MATCH (u:User {userId: $userId})
            OPTIONAL MATCH (u)-[:HAS_PERSONALITY]->(p:Personality)
            RETURN u.userId       AS userId,
                   p.text         AS personality,
                   p.createdAt    AS personalityCreatedAt
            ORDER BY p.createdAt DESC
            LIMIT 1
            """,
            userId=body.userId,
        )
        record = result.single()

    if not record:
        raise HTTPException(
            status_code=404, detail=f"User '{body.userId}' not found"
        )

    return {
        "userId":               record["userId"],
        "personality":          record["personality"],
        "personalityCreatedAt": str(record["personalityCreatedAt"])
                                if record["personalityCreatedAt"] else None,
    }

@router.get("/all", summary="List all users")
def list_all_users():
    with driver.session() as session:
        records = session.run(
            """
            MATCH (u:User)
            OPTIONAL MATCH (u)-[:HAS_PERSONALITY]->(p:Personality)
            RETURN u.userId AS userId, u.createdAt AS createdAt, p.text AS personality
            ORDER BY u.createdAt DESC
            """
        )
        return [r.data() for r in records]
    
@router.get("/{userId}", summary="Get a user and their latest personality")
def get_user(userId: str):
    with driver.session() as session:
        result = session.run(
            """
            MATCH (u:User {userId: $userId})
            OPTIONAL MATCH (u)-[:HAS_PERSONALITY]->(p:Personality)
            RETURN u.userId    AS userId,
                   u.createdAt AS createdAt,
                   p.text      AS personality
            ORDER BY p.createdAt DESC
            LIMIT 1
            """,
            userId=userId,
        )
        record = result.single()

    if not record:
        raise HTTPException(
            status_code=404, detail=f"User '{userId}' not found"
        )

    return {
        "userId":      record["userId"],
        "createdAt":   str(record["createdAt"]),
        "personality": record["personality"],
    }