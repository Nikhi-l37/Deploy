"""
Deploy — AI Assistant Router (Google Gemini)

POST /ai/chat    → answer a question, optionally grounded in one of the user's projects
GET  /ai/status  → whether the assistant is configured (GEMINI_API_KEY present)

Security:
- Same auth + ownership checks as the other project routes.
- User messages, history and logs pass through redact() before reaching Gemini.
- Env var VALUES are never read — only key names.
- Per-user rate limits in Redis (slowapi's IP key would be 127.0.0.1 for everyone behind Nginx).
"""
import asyncio
import time
from typing import List, Literal, Optional

import httpx
import redis
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

import config
from ai_context import build_project_context, redact
from ai_knowledge import build_context_block, build_system_prompt
from auth import get_current_user, get_user_id_from_supabase
from database import supabase

router = APIRouter(prefix="/ai", tags=["AI Assistant"])
redis_client = redis.Redis.from_url(config.REDIS_URL, decode_responses=True)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_MESSAGE_CHARS = 2000
MAX_HISTORY_TURNS = 10
MAX_HISTORY_CHARS_PER_TURN = 3000

# Built once — config doesn't change at runtime
_SYSTEM_PROMPT = build_system_prompt()


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    project_id: Optional[str] = None
    history: List[ChatTurn] = []


@router.get("/status")
async def ai_status():
    return {"enabled": bool(config.GEMINI_API_KEY), "model": config.GEMINI_MODEL if config.GEMINI_API_KEY else None}


def _check_rate_limit(user_id: str):
    """Per-user sliding-ish limits: N per minute and M per day."""
    minute_key = f"ai_rate:{user_id}:{int(time.time() // 60)}"
    day_key = f"ai_daily:{user_id}:{time.strftime('%Y%m%d')}"
    try:
        pipe = redis_client.pipeline()
        pipe.incr(minute_key)
        pipe.expire(minute_key, 70)
        pipe.incr(day_key)
        pipe.expire(day_key, 90000)
        minute_count, _, day_count, _ = pipe.execute()
    except Exception:
        return  # Redis hiccup — don't block the user
    if minute_count > config.AI_RATE_PER_MINUTE:
        raise HTTPException(status_code=429, detail="You're sending messages too quickly. Please wait a minute and try again.")
    if day_count > config.AI_DAILY_LIMIT:
        raise HTTPException(status_code=429, detail=f"Daily AI limit reached ({config.AI_DAILY_LIMIT} messages). It resets tomorrow.")


def _build_contents(history: List[ChatTurn], message: str) -> list:
    """Converts chat history to Gemini 'contents': redacted, trimmed, starting with a user turn,
    consecutive same-role turns merged."""
    contents: list = []
    for turn in history[-MAX_HISTORY_TURNS:]:
        text = turn.text[:MAX_HISTORY_CHARS_PER_TURN]
        if turn.role == "user":
            text, _ = redact(text)
        role = "user" if turn.role == "user" else "model"
        if not contents and role == "model":
            continue  # Gemini expects the conversation to start with the user
        if contents and contents[-1]["role"] == role:
            contents[-1]["parts"][0]["text"] += "\n\n" + text
        else:
            contents.append({"role": role, "parts": [{"text": text}]})

    if contents and contents[-1]["role"] == "user":
        contents[-1]["parts"][0]["text"] += "\n\n" + message
    else:
        contents.append({"role": "user", "parts": [{"text": message}]})
    return contents


async def _call_gemini(system_prompt: str, contents: list) -> str:
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 4096},
    }
    url = GEMINI_URL.format(model=config.GEMINI_MODEL)
    headers = {"x-goog-api-key": config.GEMINI_API_KEY, "Content-Type": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            res = await client.post(url, json=payload, headers=headers)
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="The AI took too long to respond. Please try again.")
    except httpx.HTTPError as e:
        print(f"[AI] Network error calling Gemini: {e}", flush=True)
        raise HTTPException(status_code=502, detail="Could not reach the AI service. Please try again.")

    if res.status_code == 429:
        raise HTTPException(status_code=429, detail="The AI is busy right now (free-tier quota). Please try again in a minute.")
    if res.status_code in (400, 401, 403, 404):
        # Usually a bad key or a model name not available for this key — log details for the admin only
        print(f"[AI] Gemini rejected request ({res.status_code}): {res.text[:500]}", flush=True)
        raise HTTPException(status_code=503, detail="The AI assistant is misconfigured. Please contact the platform admin.")
    if res.status_code >= 500:
        raise HTTPException(status_code=502, detail="The AI service had a temporary error. Please try again.")

    data = res.json()
    candidates = data.get("candidates") or []
    if not candidates:
        reason = (data.get("promptFeedback") or {}).get("blockReason", "unknown")
        print(f"[AI] No candidates returned (blockReason={reason})", flush=True)
        return "I couldn't answer that one. Could you rephrase your question?"

    candidate = candidates[0]
    parts = (candidate.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    finish = candidate.get("finishReason")
    if not text:
        print(f"[AI] Empty reply (finishReason={finish})", flush=True)
        return "I couldn't generate an answer for that. Could you rephrase or add more detail?"
    if finish == "MAX_TOKENS":
        text += "\n\n_(Answer was cut short — ask me to continue.)_"
    return text


@router.post("/chat")
async def ai_chat(payload: ChatRequest, request: Request):
    if not config.GEMINI_API_KEY:
        raise HTTPException(status_code=503, detail="The AI assistant is not configured on this server.")

    user = await get_current_user(request)
    user_id = await get_user_id_from_supabase(user)

    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message is empty.")
    if len(message) > MAX_MESSAGE_CHARS:
        raise HTTPException(status_code=400, detail=f"Message is too long (max {MAX_MESSAGE_CHARS} characters).")

    _check_rate_limit(user_id)

    redacted_message, redaction_count = redact(message)

    # Optional project grounding — ownership verified exactly like the logs/env routes
    project_context = None
    if payload.project_id:
        res = supabase.table("projects").select("*").eq("user_id", user_id).execute()
        user_projects = res.data or []
        project = next((p for p in user_projects if p["id"] == payload.project_id), None)
        if not project:
            raise HTTPException(status_code=403, detail="Access denied")
        project_context = await asyncio.to_thread(build_project_context, project, user_projects)

    system_prompt = _SYSTEM_PROMPT + build_context_block(project_context)
    contents = _build_contents(payload.history, redacted_message)

    started = time.time()
    reply = await _call_gemini(system_prompt, contents)
    print(f"[AI] user={user_id[:8]} project={(payload.project_id or '-')[:8]} "
          f"msg={len(message)}ch redacted={redaction_count} context={len(project_context or '')}ch "
          f"turns={len(contents)} {time.time() - started:.1f}s", flush=True)

    return {
        "status": "success",
        "reply": reply,
        "redacted_message": redacted_message,
        "redactions": redaction_count,
    }
