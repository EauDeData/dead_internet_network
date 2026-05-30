from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from routers.db import driver
from routers.models import LikePostRequest, PostTextRequest, ReplyPostRequest

router = APIRouter(prefix="/posts", tags=["posts"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── Create post ───────────────────────────────────────────────────────────────

@router.post("", summary="Post text as a user")
def post_text(body: PostTextRequest):
    with driver.session() as session:
        if not session.run(
            "MATCH (u:User {userId: $userId}) RETURN u LIMIT 1",
            userId=body.userId,
        ).single():
            raise HTTPException(
                status_code=404, detail=f"User '{body.userId}' not found"
            )

        post_id    = str(uuid.uuid4())
        created_at = _now()

        session.run(
            """
            MATCH (u:User {userId: $userId})
            CREATE (p:Post {postId: $postId, text: $text, createdAt: datetime($createdAt)})
            CREATE (u)-[:OWNS]->(p)
            """,
            userId=body.userId,
            postId=post_id,
            text=body.text,
            createdAt=created_at,
        )

    return {"success": True, "postId": post_id}


# ── Like post ─────────────────────────────────────────────────────────────────

@router.post("/like", summary="Like a post")
def like_post(body: LikePostRequest):
    with driver.session() as session:
        if not session.run(
            """
            MATCH (u:User {userId: $userId})
            MATCH (p:Post {postId: $postId})
            RETURN u, p
            """,
            userId=body.userId,
            postId=body.postId,
        ).single():
            raise HTTPException(status_code=404, detail="User or Post not found")

        session.run(
            """
            MATCH (u:User {userId: $userId}), (p:Post {postId: $postId})
            MERGE (u)-[:LIKES]->(p)
            """,
            userId=body.userId,
            postId=body.postId,
        )

    return {"success": True}

# ── Graph ─────────────────────────────────────────────────────────────────────

@router.get("/graph", summary="Load the full graph")
def load_all_graph():
    with driver.session() as session:
        result = session.run(
            """
            MATCH (n)
            OPTIONAL MATCH (n)-[r]->(m)
            RETURN
                collect(DISTINCT {
                    id:     coalesce(n.userId, n.postId, elementId(n)),
                    labels: labels(n),
                    props:  properties(n)
                }) AS nodes,
                collect(DISTINCT CASE WHEN r IS NOT NULL THEN {
                    source: coalesce(n.userId, n.postId, elementId(n)),
                    target: coalesce(m.userId, m.postId, elementId(m)),
                    type:   type(r)
                } END) AS edges
            """
        )
        row = result.single()
        return {
            "nodes": row["nodes"],
            "edges": [e for e in row["edges"] if e is not None],
        }


# ── Likes ─────────────────────────────────────────────────────────────────────

@router.get("/{userId}/likes", summary="Load all posts liked by a user")
def load_likes(userId: str):
    with driver.session() as session:
        if not session.run(
            "MATCH (u:User {userId: $userId}) RETURN u LIMIT 1",
            userId=userId,
        ).single():
            raise HTTPException(status_code=404, detail=f"User '{userId}' not found")

        records = session.run(
            """
            MATCH (u:User {userId: $userId})-[:LIKES]->(p:Post)
            OPTIONAL MATCH (owner:User)-[:OWNS]->(p)
            RETURN p.postId AS postId, p.text AS text, p.createdAt AS createdAt,
                   owner.userId AS ownedBy
            ORDER BY p.createdAt DESC
            """,
            userId=userId,
        )
        return [r.data() for r in records]


# ── Posts ─────────────────────────────────────────────────────────────────────

@router.get("/{userId}/posts", summary="Load all posts owned by a user")
def load_posts(userId: str):
    with driver.session() as session:
        if not session.run(
            "MATCH (u:User {userId: $userId}) RETURN u LIMIT 1",
            userId=userId,
        ).single():
            raise HTTPException(status_code=404, detail=f"User '{userId}' not found")

        records = session.run(
            """
            MATCH (u:User {userId: $userId})-[:OWNS]->(p:Post)
            OPTIONAL MATCH (p)-[:REPLY_TO]->(parent:Post)
            RETURN p.postId AS postId, p.text AS text, p.createdAt AS createdAt,
                   parent.postId AS replyTo
            ORDER BY p.createdAt DESC
            """,
            userId=userId,
        )
        return [r.data() for r in records]


# ── Friends ───────────────────────────────────────────────────────────────────

@router.get("/friends", summary="Load friends (followees) for a list of user IDs")
def load_friends(userIds: str):
    """
    Pass a comma-separated list of user IDs, e.g. ?userIds=user-1,user-2
    Returns each requested user paired with the users they follow.
    """
    id_list = [uid.strip() for uid in userIds.split(",") if uid.strip()]
    if not id_list:
        raise HTTPException(status_code=400, detail="Provide at least one userId")

    with driver.session() as session:
        records = session.run(
            """
            UNWIND $ids AS uid
            MATCH (u:User {userId: uid})-[:FOLLOWS]->(f:User)
            RETURN u.userId AS userId, collect(f.userId) AS follows
            """,
            ids=id_list,
        )
        return [r.data() for r in records]
    


# ── Endpoint ──────────────────────────────────────────────────────────────────
 
@router.post("/reply_post", summary="Reply to a post")
def reply_post(body: ReplyPostRequest):
    """
    Creates a new Post authored by `userId` that replies to `postId`.
 
    Graph mutations
    ---------------
    (author:User)-[:OWNS]    ->(reply:Post)
    (reply:Post) -[:REPLY_TO]->(parent:Post)
 
    The reply appears in:
    - /posts/{userId}/posts  (OWNS traversal)
    - The feed renderer (replyTo field is non-null)
    - The graph visualisation (REPLY_TO edge type)
    """
    with driver.session() as session:
 
        # 1. Verify both user and parent post exist in one query
        check = session.run(
            """
            OPTIONAL MATCH (u:User {userId: $userId})
            OPTIONAL MATCH (p:Post {postId: $postId})
            RETURN u IS NOT NULL AS userExists,
                   p IS NOT NULL AS postExists
            """,
            userId=body.userId,
            postId=body.postId,
        ).single()
 
        if not check or not check["userExists"]:
            raise HTTPException(
                status_code=404,
                detail=f"User '{body.userId}' not found",
            )
        if not check["postExists"]:
            raise HTTPException(
                status_code=404,
                detail=f"Post '{body.postId}' not found",
            )
 
        # 2. Create the reply node and relationships
        reply_id   = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
 
        session.run(
            """
            MATCH (u:User {userId: $userId})
            MATCH (parent:Post {postId: $postId})
            CREATE (reply:Post {
                postId:    $replyId,
                text:      $text,
                createdAt: datetime($createdAt)
            })
            CREATE (u)-[:OWNS]    ->(reply)
            CREATE (reply)-[:REPLY_TO]->(parent)
            """,
            userId=body.userId,
            postId=body.postId,
            replyId=reply_id,
            text=body.text,
            createdAt=created_at,
        )
 
    return {
        "success": True,
        "postId":  reply_id,
        "replyTo": body.postId,
    }

@router.get("/{postId}/replies", summary="Get all replies to a post")
def get_replies(postId: str):
    with driver.session() as session:
        if not session.run(
            "MATCH (p:Post {postId: $postId}) RETURN p LIMIT 1",
            postId=postId,
        ).single():
            raise HTTPException(status_code=404, detail=f"Post '{postId}' not found")

        records = session.run(
            """
            MATCH (reply:Post)-[:REPLY_TO]->(p:Post {postId: $postId})
            OPTIONAL MATCH (author:User)-[:OWNS]->(reply)
            RETURN reply.postId AS postId, reply.text AS text,
                   reply.createdAt AS createdAt, author.userId AS ownedBy
            ORDER BY reply.createdAt ASC
            """,
            postId=postId,
        )
        return [r.data() for r in records]
    
@router.get("/{postId}", summary="Get a single post by ID")
def get_post(postId: str):
    with driver.session() as session:
        result = session.run(
            """
            MATCH (p:Post {postId: $postId})
            OPTIONAL MATCH (owner:User)-[:OWNS]->(p)
            OPTIONAL MATCH (p)-[:REPLY_TO]->(parent:Post)
            RETURN p.postId AS postId, p.text AS text,
                   p.createdAt AS createdAt, owner.userId AS ownedBy,
                   parent.postId AS replyTo
            """,
            postId=postId,
        ).single()

    if not result:
        raise HTTPException(status_code=404, detail=f"Post '{postId}' not found")

    return {
        "postId":    result["postId"],
        "text":      result["text"],
        "createdAt": str(result["createdAt"]) if result["createdAt"] else None,
        "ownedBy":   result["ownedBy"],
        "replyTo":   result["replyTo"],
    }