from __future__ import annotations

"""
GDS projection management
--------------------------
A single named projection  'social_graph'  is kept alive across requests.
Its freshness is tracked in  logs/projection.log  (one line per creation).

Rules:
  - If the log file does not exist            → create projection
  - If the log file is empty                  → create projection
  - If last entry is older than STALE_HOURS   → recreate projection
  - Otherwise                                 → reuse existing projection

Cold-start / missing-node behaviour:
  Nodes that were created after the last projection are absent from the
  in-memory graph.  gds.alpha.linkprediction.adamicAdar returns score 0.0
  for them — indistinguishable from a user with no liked posts.
  The feed endpoint detects a zero-score result and fills those slots with
  the most-liked posts (popularity fallback), which is the correct behaviour
  for both cold-start users and brand-new posts.

Scaling note:
  At ~100k+ nodes, reduce STALE_HOURS and trigger a refresh in a background
  task instead of lazily on the feed request.
  At millions of nodes, replace Adamic-Adar with Node2Vec embeddings
  (gds.node2vec, stored as node properties) and do ANN lookup.  That
  requires a periodic training job (~15-30 min); re-run whenever >10% of
  edges have changed.
"""

import os
from datetime import datetime, timezone, timedelta

from routers.db import driver

# ── Config ────────────────────────────────────────────────────────────────────
GRAPH_NAME  = "social_graph"
STALE_HOURS = 5
LOG_PATH    = "logs/projection.log"
LOG_FMT     = "%Y-%m-%dT%H:%M:%S%z"


# ── Internal helpers ──────────────────────────────────────────────────────────

def _ensure_log_dir() -> None:
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)


def _last_projection_time() -> datetime | None:
    """Return the timestamp of the last successful projection, or None."""
    _ensure_log_dir()
    if not os.path.exists(LOG_PATH):
        return None
    with open(LOG_PATH, "r") as f:
        lines = [l.strip() for l in f.readlines() if l.strip()]
    if not lines:
        return None
    try:
        return datetime.strptime(lines[-1], LOG_FMT)
    except ValueError:
        return None


def _write_projection_log() -> None:
    _ensure_log_dir()
    now_str = datetime.now(timezone.utc).strftime(LOG_FMT)
    with open(LOG_PATH, "a") as f:
        f.write(now_str + "\n")
    print(f"[projection] created at {now_str}  →  {LOG_PATH}")


def _projection_exists(session) -> bool:
    result = session.run(
        "CALL gds.graph.exists($name) YIELD exists", name=GRAPH_NAME
    )
    record = result.single()
    return bool(record and record["exists"])


def _drop_projection(session) -> None:
    if _projection_exists(session):
        session.run("CALL gds.graph.drop($name) YIELD graphName", name=GRAPH_NAME)


def _build_projection(session) -> None:
    """Project User + Post nodes with LIKES and OWNS edges into GDS memory."""
    session.run(
        """
        CALL gds.graph.project(
            $graphName,
            ['User', 'Post'],
            {
                LIKES: { orientation: 'UNDIRECTED' },
                OWNS:  { orientation: 'UNDIRECTED' }
            }
        )
        """,
        graphName=GRAPH_NAME,
    )
    _write_projection_log()


# ── Public API ────────────────────────────────────────────────────────────────

def is_stale() -> bool:
    """Return True if the projection needs to be (re)created."""
    last = _last_projection_time()
    if last is None:
        return True
    age = datetime.now(timezone.utc) - last
    return age > timedelta(hours=STALE_HOURS)


def ensure_projection() -> None:
    """
    Create or refresh the GDS projection if stale.
    Safe to call on every feed request — it's a no-op when fresh.
    """
    if not is_stale():
        return  # projection is fresh, reuse it

    with driver.session() as session:
        _drop_projection(session)
        _build_projection(session)


def drop_projection() -> None:
    """Manually drop the projection (useful for admin/testing)."""
    with driver.session() as session:
        _drop_projection(session)
