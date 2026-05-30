from __future__ import annotations

from fastapi import APIRouter, HTTPException

from routers.db import driver
from routers.models import FeedRequest
from routers.projection import GRAPH_NAME, ensure_projection

router = APIRouter(tags=["feed"])


def adamic_adar_recommendations(session, userId: str, k: int, seen_set: set) -> list[dict]:
    """
    Adamic-Adar link-prediction feed algorithm on the User <-> Post bipartite graph.

    Score(user, candidatePost) =
        Σ  1 / log( degree(sharedLiker) )
        for every user who liked both a post you liked AND the candidate post.

    Returns a list of dicts (up to k items) with keys:
        postId, text, createdAt, ownedBy, replyTo, score (float > 0)
    """
    ensure_projection()

    aa_records = session.run(
        """
        MATCH (u:User {userId: $userId})-[:LIKES]->(:Post)<-[:LIKES]-(sharedLiker:User)-[:LIKES]->(candidatePost:Post)
        WHERE NOT (u)-[:LIKES]->(candidatePost)
        WITH DISTINCT candidatePost, sharedLiker
        WITH candidatePost, COUNT { (sharedLiker)-[:LIKES]->() } AS degree
        WHERE degree > 1
        WITH candidatePost, sum(1.0 / log(degree)) AS score
        ORDER BY score DESC
        LIMIT $needed
        MATCH (owner:User)-[:OWNS]->(candidatePost)
        OPTIONAL MATCH (candidatePost)-[:REPLY_TO]->(parent:Post)
        RETURN candidatePost.postId AS postId, candidatePost.text AS text,
               candidatePost.createdAt AS createdAt, owner.userId AS ownedBy,
               parent.postId AS replyTo, score
        """,
        userId=userId,
        needed=k,
    )

    return [
        {
            "postId":    r["postId"],
            "text":      r["text"],
            "score":     r["score"],
            "ownedBy":   r["ownedBy"],
            "replyTo":   r["replyTo"],
            "createdAt": str(r["createdAt"]) if r["createdAt"] else None,
        }
        for r in aa_records
        if r["postId"] not in seen_set
    ]


@router.post("/load_feed", summary="Personalised feed via Adamic-Adar link prediction")
def load_feed(body: FeedRequest):
    """
    Feed algorithm: Adamic-Adar on the User <-> Post bipartite graph.

    Cold-start / missing-node fallback:
        If a user has no LIKES edges, or their node was added after the last
        projection, Adamic-Adar returns score 0.0 for all candidates.
        In that case (or if fewer than k posts score > 0) the remaining slots
        are filled with the most-liked posts in the graph — genuinely popular
        content, better than pure recency for new users.
    """
    with driver.session() as session:

        # 1. Verify user exists
        if not session.run(
            "MATCH (u:User {userId: $userId}) RETURN u LIMIT 1",
            userId=body.userId,
        ).single():
            raise HTTPException(
                status_code=404, detail=f"User '{body.userId}' not found"
            )

        # 2. Posts already seen by this user (owned or liked)
        seen = session.run(
            """
            MATCH (u:User {userId: $userId})-[:LIKES|OWNS]->(p:Post)
            RETURN p.postId AS postId
            """,
            userId=body.userId,
        ).value("postId")
        seen_set = set(seen)

        # 3. Run Adamic-Adar recommendation algorithm
        posts = adamic_adar_recommendations(session, body.userId, body.k, seen_set)

        # 4. Popularity fallback (most-liked unseen posts)
        if len(posts) < body.k:
            exclude_ids = seen_set | {p["postId"] for p in posts}
            fallback = session.run(
                """
                MATCH (p:Post)<-[l:LIKES]-()
                WHERE NOT p.postId IN $exclude
                WITH p, count(l) AS likes
                ORDER BY likes DESC
                LIMIT $needed
                MATCH (owner:User)-[:OWNS]->(p)
                OPTIONAL MATCH (p)-[:REPLY_TO]->(parent:Post)
                RETURN p.postId AS postId, p.text AS text, p.createdAt AS createdAt,
                       owner.userId AS ownedBy, parent.postId AS replyTo, 0.0 AS score
                """,
                exclude=list(exclude_ids),
                needed=body.k - len(posts),
            )
            posts += [
                {
                    "postId":    r["postId"],
                    "text":      r["text"],
                    "score":     r["score"],
                    "ownedBy":   r["ownedBy"],
                    "replyTo":   r["replyTo"],
                    "createdAt": str(r["createdAt"]) if r["createdAt"] else None,
                }
                for r in fallback
            ]

        # 5. Recency fallback (newest unseen posts)
        if len(posts) < body.k:
            exclude_ids = seen_set | {p["postId"] for p in posts}
            recency = session.run(
                """
                MATCH (owner:User)-[:OWNS]->(p:Post)
                WHERE NOT p.postId IN $exclude
                OPTIONAL MATCH (p)-[:REPLY_TO]->(parent:Post)
                RETURN p.postId AS postId, p.text AS text, p.createdAt AS createdAt,
                       owner.userId AS ownedBy, parent.postId AS replyTo, 0.0 AS score
                ORDER BY p.createdAt DESC
                LIMIT $needed
                """,
                exclude=list(exclude_ids),
                needed=body.k - len(posts),
            )
            posts += [
                {
                    "postId":    r["postId"],
                    "text":      r["text"],
                    "score":     r["score"],
                    "ownedBy":   r["ownedBy"],
                    "replyTo":   r["replyTo"],
                    "createdAt": str(r["createdAt"]) if r["createdAt"] else None,
                }
                for r in recency
            ]

    return {"userId": body.userId, "feed": posts}