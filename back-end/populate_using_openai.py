from __future__ import annotations

import random
import time
import uuid
import json
import requests
from openai import OpenAI

# ---------------------------------------------------------------------------
# Constants — update these before running
# ---------------------------------------------------------------------------

OPENAI_API_KEY = "popoki"
MODEL_NAME     = "mistral-small-2603"
IP_LLM         = "https://api.mistral.ai/v1/"   # or your local endpoint
API_BASE       = "http://localhost:8080"

# ---------------------------------------------------------------------------
# OpenAI client
# ---------------------------------------------------------------------------

client = OpenAI(api_key=OPENAI_API_KEY, base_url=IP_LLM)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def llm(prompt: str, max_tokens: int = 512) -> str:
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=max_tokens,
        temperature=0.9,
    )
    return response.choices[0].message.content.strip()


def llm_json(prompt: str, max_tokens: int = 512) -> any:
    raw = llm(prompt + "\n\nRespond with valid JSON only. No markdown, no explanation.", max_tokens)
    raw = raw.strip().lstrip("```json").lstrip("```").rstrip("```").strip()
    return json.loads(raw)


def post(path: str, body: dict) -> dict:
    r = requests.post(f"{API_BASE}{path}", json=body, timeout=10)
    r.raise_for_status()
    return r.json()


def log(msg: str):
    print(f"  → {msg}")

# ---------------------------------------------------------------------------
# Step 1 — Generate user personas
# ---------------------------------------------------------------------------

def generate_personas(n: int = 8) -> list[dict]:
    print(f"\n[1/5] Generating {n} user personas via LLM...")
    data = llm_json(
        f"""Create {n} fictional social-network user personas for a general-interest platform.
Return a JSON array of objects with these fields:
  userId   (short snake_case username, unique, no spaces)
  bio      (one sentence describing the person)
  interests (list of 3 topic strings)
Example: [{{"userId":"jane_doe","bio":"Coffee lover and amateur astronomer.","interests":["coffee","astronomy","hiking"]}}]""",
        max_tokens=800,
    )
    for p in data:
        log(f"Persona: {p['userId']} — {p['bio']}")
    return data


# ---------------------------------------------------------------------------
# Step 2 — Create users
# ---------------------------------------------------------------------------

def create_users(personas: list[dict]) -> list[str]:
    print(f"\n[2/5] Creating {len(personas)} users in the API...")
    user_ids = []
    for p in personas:
        resp = post("/users", {"userId": p["userId"]})
        log(f"Created user: {resp['userId']}")
        user_ids.append(resp["userId"])
    return user_ids


# ---------------------------------------------------------------------------
# Step 3 — Generate and post content
# ---------------------------------------------------------------------------

def generate_posts(personas: list[dict], posts_per_user: int = 3) -> list[str]:
    print(f"\n[3/5] Generating posts (~{posts_per_user} per user)...")
    post_ids = []

    for p in personas:
        interests_str = ", ".join(p.get("interests", ["general topics"]))
        texts = llm_json(
            f"""You are {p['userId']}: {p['bio']}
Write {posts_per_user} short social-media posts (tweet-style, max 200 chars each) about your interests: {interests_str}.
Return a JSON array of strings.""",
            max_tokens=600,
        )
        for text in texts:
            resp = post("/posts", {"userId": p["userId"], "text": text})
            log(f"Post by {p['userId']}: {text[:60]}...")
            post_ids.append(resp["postId"])
            time.sleep(0.2)

    return post_ids


# ---------------------------------------------------------------------------
# Step 4 — Random follows
# ---------------------------------------------------------------------------

def generate_follows(user_ids: list[str], follow_pairs: int = 10):
    print(f"\n[4/5] Creating {follow_pairs} random follow relationships...")
    done = set()
    attempts = 0
    while len(done) < follow_pairs and attempts < follow_pairs * 5:
        attempts += 1
        a, b = random.sample(user_ids, 2)
        pair = (a, b)
        if pair in done:
            continue
        try:
            post("/users/follow", {"userId": a, "targetUserId": b})
            log(f"{a} → follows → {b}")
            done.add(pair)
        except Exception as e:
            log(f"Follow skipped ({a}→{b}): {e}")


# ---------------------------------------------------------------------------
# Step 5 — Random likes
# ---------------------------------------------------------------------------

def generate_likes(user_ids: list[str], post_ids: list[str], like_count: int = 15):
    print(f"\n[5/5] Creating {like_count} random likes...")
    done = set()
    attempts = 0
    while len(done) < like_count and attempts < like_count * 5:
        attempts += 1
        user  = random.choice(user_ids)
        pst   = random.choice(post_ids)
        pair  = (user, pst)
        if pair in done:
            continue
        try:
            post("/posts/like", {"userId": user, "postId": pst})
            log(f"{user} liked post {pst[:8]}...")
            done.add(pair)
        except Exception as e:
            log(f"Like skipped: {e}")


# ---------------------------------------------------------------------------
# Step 6 — Personalities
# ---------------------------------------------------------------------------

def generate_personalities(personas: list[dict]):
    print(f"\n[+] Generating personality nodes for each user...")
    for p in personas:
        interests_str = ", ".join(p.get("interests", []))
        text = llm(
            f"Write a 2-sentence personality description for a social-media user who is into: {interests_str}. "
            f"Bio: {p['bio']}. Be vivid and specific.",
            max_tokens=120,
        )
        post("/users/personality", {"userId": p["userId"], "text": text})
        log(f"Personality set for {p['userId']}")
        time.sleep(0.2)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 55)
    print("  Social Network Populator")
    print("=" * 55)

    personas  = generate_personas(n=8)
    user_ids  = create_users(personas)
    post_ids  = generate_posts(personas, posts_per_user=3)
    generate_follows(user_ids, follow_pairs=10)
    generate_likes(user_ids, post_ids, like_count=15)
    generate_personalities(personas)

    print("\n✓ Done! Network populated.")
    print(f"  Users   : {len(user_ids)}")
    print(f"  Posts   : {len(post_ids)}")