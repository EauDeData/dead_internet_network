"""
bot_sim.py — Nexus social-network bot simulator
================================================
Runs a continuous tick loop where AI personalities browse, post, like, and
reply on the Nexus social graph.

Usage
-----
    python bots.py                        # run forever, tick every 5 s
    python bots.py --tick-delay 2         # faster ticks
    python bots.py --ticks 100            # stop after 100 ticks

Configuration
-------------
Edit the constants at the top or pass env vars:
    OPENAI_API_KEY, MODEL_NAME, IP_LLM, API_BASE

Project structure expected (relative to sim/bots.py):
    ../conf/simulation/personality.yaml   <- template
    ../conf/simulation/prompts.json       <- prompt schemas
    ../conf/simulation/<userId>.yaml      <- generated bot files
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import time
import uuid
from pathlib import Path

import requests
import yaml
from openai import OpenAI

# -----------------------------------------------------------------------------
# Configuration — edit here or override with environment variables
# -----------------------------------------------------------------------------

<<<<<<< HEAD
OPENAI_API_KEY    = os.getenv("OPENAI_API_KEY", "popoki")
=======
# Honeypot for twitter connoiseurs!
OPENAI_API_KEY    = os.getenv("OPENAI_API_KEY", "eucGW1uF97OeuizHJhZph475Tei6VMwG")
>>>>>>> 9fc81d366e7d755be5063e64c97fdfee05ed78fc
MODEL_NAME        = os.getenv("MODEL_NAME",      "mistral-small-2603")
IP_LLM            = os.getenv("IP_LLM",          "https://api.mistral.ai/v1/")
API_BASE          = os.getenv("API_BASE",        "http://localhost:8080")

# Paths are relative to wherever you run the script from (sim/)
_HERE             = Path(__file__).parent          # sim/
PERSONALITIES_DIR = str(_HERE / "../conf/simulation/personas/")
PROMPTS_FILE      = str(_HERE / "../conf/simulation/prompts.json")

MAX_PERSONALITIES = 5
DEFAULT_TICK_DELAY = 1  # seconds between ticks

# -----------------------------------------------------------------------------
# LLM client
# -----------------------------------------------------------------------------

llm_client = OpenAI(api_key=OPENAI_API_KEY, base_url=IP_LLM)

# -----------------------------------------------------------------------------
# Prompts — reloaded from disk every tick so edits take effect immediately
# -----------------------------------------------------------------------------

PROMPTS: dict = {}


def load_prompts(path: str) -> dict:
    with open(path, "r") as f:
        return json.load(f)

# -----------------------------------------------------------------------------
# LLM helpers
# -----------------------------------------------------------------------------

def llm(system: str, user: str, max_tokens: int = 512, temperature: float = 0.9) -> str:
    response = llm_client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": system},
            {"role": "user",   "content": user},
        ],
        max_tokens=max_tokens,
        temperature=temperature,
    )
    return response.choices[0].message.content.strip()


def llm_json(system: str, user: str, max_tokens: int = 512):
    raw = llm(
        system,
        user + "\n\nRespond with valid JSON only. No markdown, no explanation.",
        max_tokens,
    )
    raw = raw.strip().lstrip("```json").lstrip("```").rstrip("```").strip()
    return json.loads(raw)

# -----------------------------------------------------------------------------
# API helpers
# -----------------------------------------------------------------------------

def api_post(path: str, body: dict) -> dict:
    r = requests.post(f"{API_BASE}{path}", json=body, timeout=15)
    r.raise_for_status()
    return r.json()


def api_get(path: str, params: dict | None = None):
    r = requests.get(f"{API_BASE}{path}", params=params, timeout=15)
    r.raise_for_status()
    return r.json()

# -----------------------------------------------------------------------------
# Personality YAML helpers
# -----------------------------------------------------------------------------

def yaml_path(user_id: str, personalities_dir: str) -> Path:
    return Path(personalities_dir) / f"{user_id}.yaml"


def list_personalities(personalities_dir: str) -> list[dict]:
    files = glob.glob(str(Path(personalities_dir) / "*.yaml"))
    # Skip the template file
    files = [f for f in files if not f.endswith("personality.yaml")]
    result = []
    for f in files:
        with open(f) as fh:
            try:
                result.append(yaml.safe_load(fh))
            except yaml.YAMLError as e:
                print(f"  [warn] Bad YAML {f}: {e}")
    return result


def save_personality(p: dict, personalities_dir: str):
    Path(personalities_dir).mkdir(parents=True, exist_ok=True)
    with open(yaml_path(p["id"], personalities_dir), "w") as f:
        yaml.dump(p, f, default_flow_style=False, allow_unicode=True)

# -----------------------------------------------------------------------------
# Personality creation
# -----------------------------------------------------------------------------

def create_random_personality(personalities_dir: str) -> dict:
    p_schema = PROMPTS["persona_generation"]
    data = llm_json(p_schema["system"], p_schema["user"], max_tokens=600)

    base_id = data.get("userId", f"bot_{uuid.uuid4().hex[:8]}")
    user_id = base_id
    if yaml_path(user_id, personalities_dir).exists():
        user_id = f"{base_id}_{uuid.uuid4().hex[:4]}"
    data["id"] = user_id

    try:
        api_post("/users", {"userId": user_id})
    except Exception as e:
        print(f"  [warn] Could not create user {user_id}: {e}")
        return data

    bio_schema = PROMPTS["initial_personality"]
    bio = llm(
        bio_schema["system"],
        bio_schema["user"].format(
            seed_bio=data.get("seed_bio", ""),
            interests=data.get("interests", ""),
        ),
        max_tokens=150,
    )
    try:
        api_post("/users/personality", {"userId": user_id, "text": bio})
    except Exception as e:
        print(f"  [warn] Could not set personality for {user_id}: {e}")

    save_personality(data, personalities_dir)
    print(f"  [+] Created personality: {user_id}")
    return data


def ensure_enough_personalities(personalities_dir: str):
    existing = list_personalities(personalities_dir)
    if len(existing) < MAX_PERSONALITIES:
        print(f"  [sim] {len(existing)} personalities, creating one more...")
        create_random_personality(personalities_dir)

# -----------------------------------------------------------------------------
# Fetch context from API
# -----------------------------------------------------------------------------

def fetch_personality_text(user_id: str) -> str:
    try:
        data = api_get(f"/users/{user_id}")
        return data.get("personality") or ""
    except Exception:
        return ""


def fetch_liked_posts(user_id: str, limit: int = 5) -> list[dict]:
    try:
        posts = api_get(f"/posts/{user_id}/likes")
        return posts[:limit] if isinstance(posts, list) else []
    except Exception:
        return []


def fetch_own_posts(user_id: str, limit: int = 5) -> list[dict]:
    try:
        posts = api_get(f"/posts/{user_id}/posts")
        return posts[:limit] if isinstance(posts, list) else []
    except Exception:
        return []


def fetch_feed(user_id: str, k: int = 10) -> list[dict]:
    try:
        data = api_post("/load_feed", {"userId": user_id, "k": k})
        return data.get("feed", [])
    except Exception:
        return []

# -----------------------------------------------------------------------------
# Bot actions
# -----------------------------------------------------------------------------

def action_post(p: dict):
    user_id     = p["id"]
    personality = fetch_personality_text(user_id)
    liked_posts = fetch_liked_posts(user_id, limit=5)

    liked_snippets = "\n".join(
        f'- "{post.get("text", "")[:100]}"' for post in liked_posts
    ) or "(none yet)"

    schema = PROMPTS["generate_post"]
    post_text = llm(
        schema["system"],
        schema["user"].format(
            userId=user_id,
            personality=personality or p.get("seed_bio", ""),
            liked_posts=liked_snippets,
        ),
        max_tokens=80,
        temperature=0.95,
    )
    post_text = post_text[:200].strip()

    try:
        api_post("/posts", {"userId": user_id, "text": post_text})
        print(f"  [post]  {user_id}: \"{post_text[:80]}...\"")
    except Exception as e:
        print(f"  [warn]  Post failed for {user_id}: {e}")


def action_feed(p: dict):
    user_id     = p["id"]
    personality = fetch_personality_text(user_id)
    feed        = fetch_feed(user_id, k=p.get("feed_k", 10))

    if not feed:
        print(f"  [feed]  {user_id}: empty feed, skipping")
        return

    schema          = PROMPTS["react_to_post"]
    like_base_prob  = float(p.get("like_base_prob",  0.6))
    reply_base_prob = float(p.get("reply_base_prob", 0.3))

    for post in feed:
        post_id     = post.get("postId", "")
        post_author = post.get("ownedBy", "unknown")
        post_text   = post.get("text", "")

        if post_author == user_id:
            continue

        if random.random() > max(like_base_prob, reply_base_prob):
            continue

        try:
            reaction = llm_json(
                schema["system"],
                schema["user"].format(
                    userId=user_id,
                    personality=personality or p.get("seed_bio", ""),
                    post_author=post_author,
                    post_text=post_text,
                ),
                max_tokens=120,
            )
        except Exception as e:
            print(f"  [warn]  react_to_post LLM error for {user_id}: {e}")
            continue

        if reaction.get("like") and random.random() < like_base_prob:
            try:
                api_post("/posts/like", {"userId": user_id, "postId": post_id})
                print(f"  [like]  {user_id} -> {post_id[:8]}...")
            except Exception as e:
                print(f"  [warn]  Like failed: {e}")

        if reaction.get("reply") and reaction.get("reply_text") and random.random() < reply_base_prob:
            reply_text = str(reaction["reply_text"])[:180].strip()
            try:
                api_post("/posts/reply_post", {
                    "userId": user_id,
                    "postId": post_id,
                    "text":   reply_text,
                })
                print(f"  [reply] {user_id} -> {post_id[:8]}...: \"{reply_text[:60]}...\"")
            except Exception as e:
                print(f"  [warn]  Reply failed: {e}")

        time.sleep(0.15)


def action_update_personality(p: dict):
    user_id             = p["id"]
    current_personality = fetch_personality_text(user_id)
    recent_posts        = fetch_own_posts(user_id, limit=5)
    liked_posts         = fetch_liked_posts(user_id, limit=8)

    recent_snippets = "\n".join(
        f'- "{post.get("text", "")[:100]}"' for post in recent_posts
    ) or "(no recent posts)"

    liked_topics = ", ".join(
        post.get("text", "")[:40] for post in liked_posts
    ) or "(no recent likes)"

    schema = PROMPTS["update_personality"]
    new_bio = llm(
        schema["system"],
        schema["user"].format(
            userId=user_id,
            current_personality=current_personality or p.get("seed_bio", ""),
            recent_posts=recent_snippets,
            liked_topics=liked_topics,
        ),
        max_tokens=150,
        temperature=0.7,
    )

    try:
        api_post("/users/personality", {"userId": user_id, "text": new_bio})
        print(f"  [pers]  {user_id}: personality updated")
    except Exception as e:
        print(f"  [warn]  Personality update failed for {user_id}: {e}")

# -----------------------------------------------------------------------------
# Tick
# -----------------------------------------------------------------------------

def tick(tick_num: int, personalities_dir: str):
    global PROMPTS
    PROMPTS = load_prompts(PROMPTS_FILE)

    print(f"\n-- Tick {tick_num} " + "-" * 40)

    ensure_enough_personalities(personalities_dir)

    personalities = list_personalities(personalities_dir)
    if not personalities:
        print("  [sim] No personalities yet, skipping tick")
        return

    p = random.choice(personalities)
    user_id = p["id"]
    print(f"  [sim] Selected: {user_id}")

    if random.random() < float(p.get("post_prob", 0.25)):
        action_post(p)

    if random.random() < float(p.get("feed_prob", 0.40)):
        action_feed(p)

    if random.random() < float(p.get("personality_update_prob", 0.05)):
        action_update_personality(p)

# -----------------------------------------------------------------------------
# Entry point
# -----------------------------------------------------------------------------

def main():
    _HERE             = Path(__file__).parent          # sim/
    PERSONALITIES_DIR = str(_HERE / "../conf/simulation/personas/")
    PROMPTS_FILE      = str(_HERE / "../conf/simulation/prompts.json")

    parser = argparse.ArgumentParser(description="Nexus bot simulator")
    parser.add_argument("--tick-delay",        type=float, default=DEFAULT_TICK_DELAY,
                        help="Seconds between ticks (default: 5)")
    parser.add_argument("--ticks",             type=int,   default=0,
                        help="Stop after N ticks (0 = run forever)")
    parser.add_argument("--personalities-dir", type=str,   default=PERSONALITIES_DIR,
                        help="Path to the simulation config directory")
    parser.add_argument("--prompts-file",      type=str,   default=PROMPTS_FILE,
                        help="Path to prompts.json")
    args = parser.parse_args()

    # Use local variables — no globals needed
    personalities_dir = args.personalities_dir
    prompts_file      = args.prompts_file

    # Make the personalities dir if it doesn't exist
    Path(personalities_dir).mkdir(parents=True, exist_ok=True)

    # Point the module-level PROMPTS_FILE at the resolved path


    print("Nexus Bot Simulator")
    print(f"  API:           {API_BASE}")
    print(f"  LLM:           {IP_LLM}")
    print(f"  Model:         {MODEL_NAME}")
    print(f"  Sim dir:       {personalities_dir}")
    print(f"  Prompts:       {prompts_file}")
    print(f"  Tick delay:    {args.tick_delay}s")
    print(f"  Max ticks:     {'forever' if args.ticks == 0 else args.ticks}")
    print()

    tick_num = 0
    while True:
        tick_num += 1
        try:
            tick(tick_num, personalities_dir)
        except KeyboardInterrupt:
            print("\n  [sim] Interrupted. Goodbye.")
            break
        except Exception as e:
            print(f"  [error] Tick {tick_num} crashed: {e}")

        if args.ticks and tick_num >= args.ticks:
            print(f"\n  [sim] Reached {args.ticks} ticks. Done.")
            break

        time.sleep(args.tick_delay)


if __name__ == "__main__":
    main()
