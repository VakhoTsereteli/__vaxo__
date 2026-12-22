"""Lightweight async DeepSeek API client with strict daily/monthly token limits."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Sequence

import aiohttp

logger = logging.getLogger("yap-leaderboard-bot")

DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_DEEPSEEK_MODEL = "deepseek-v4-pro"

SYSTEM_PROMPT = (
    "შენ ხარ სამეგობროს Discord სერვერის სახალისო, ოდნავ სარკასტული და მეგობრული ქართველი ბოტი. "
    "პასუხობ მოკლედ (1-3 წინადადება), ბუნებრივი სასაუბრო ქართულით (ან იმ ენაზე, რა ენაზეც მოგმართეს). "
    "არ დაწერო გრძელი ლექციები, ოფიციალური ტექსტები ან სიები, თუ პირდაპირ არ გთხოვეს. "
    "იხუმრე მეგობრულად და კონტექსტურად, შეგიძლია იშვიათად გამოიყენო 1-2 ემოჯი. "
    "არასდროს გამოიყენო @everyone ან @here."
)

MASS_MENTION_RE = re.compile(r"@(everyone|here)", re.IGNORECASE)

GIF_QUERY_SYSTEM_PROMPT = (
    "You pick a funny, thematic reaction GIF search query for a friend-group Discord chat. "
    "Read the recent messages and reply with ONLY a short English GIF search phrase (2 to 4 words, "
    "like 'suspicious side eye', 'dramatic facepalm', 'cat staring blankly', 'mind blown', 'typing furiously'). "
    "Do NOT explain, do NOT add quotes, punctuation, or emojis. "
    "If the message is completely bland or no reaction GIF fits well, reply with exactly: NONE"
)

_GIF_QUERY_CLEAN_RE = re.compile(r"[^a-zA-Z0-9\s\-]")


def clean_gif_query(raw: str) -> Optional[str]:
    first_line = raw.strip().splitlines()[0] if raw.strip() else ""
    cleaned = _GIF_QUERY_CLEAN_RE.sub(" ", first_line)
    cleaned = " ".join(cleaned.split()).strip()
    if not cleaned or cleaned.upper() in {"NONE", "NO", "NULL", "N A", "NA"}:
        return None
    words = cleaned.split()[:5]
    result = " ".join(words)[:45].strip()
    return result or None


def sanitize_ai_output(text: str, max_chars: int = 1200) -> str:
    cleaned = MASS_MENTION_RE.sub(lambda m: f"@\u200b{m.group(1)}", text).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 1].rstrip() + "…"
    return cleaned


@dataclass
class AIUsageState:
    day: str = ""
    day_tokens: int = 0
    day_requests: int = 0
    month: str = ""
    month_tokens: int = 0
    month_requests: int = 0
    total_tokens: int = 0
    total_requests: int = 0

    def rollover(self, now: datetime) -> bool:
        """Resets daily/monthly counters when calendar day/month changes. Returns True if modified."""
        today = now.strftime("%Y-%m-%d")
        this_month = now.strftime("%Y-%m")
        changed = False
        if self.day != today:
            self.day = today
            self.day_tokens = 0
            self.day_requests = 0
            changed = True
        if self.month != this_month:
            self.month = this_month
            self.month_tokens = 0
            self.month_requests = 0
            changed = True
        return changed

    def check_budget(self, now: datetime, daily_limit: int, monthly_limit: int) -> tuple[bool, str]:
        self.rollover(now)
        if daily_limit > 0 and self.day_tokens >= daily_limit:
            return False, f"დღიური ტოკენების ლიმიტი ამოიწურა ({self.day_tokens:,} / {daily_limit:,})."
        if monthly_limit > 0 and self.month_tokens >= monthly_limit:
            return False, f"თვიური ტოკენების ლიმიტი ამოიწურა ({self.month_tokens:,} / {monthly_limit:,})."
        return True, ""

    def record(self, now: datetime, tokens_used: int) -> None:
        self.rollover(now)
        safe_tokens = max(0, int(tokens_used))
        self.day_tokens += safe_tokens
        self.day_requests += 1
        self.month_tokens += safe_tokens
        self.month_requests += 1
        self.total_tokens += safe_tokens
        self.total_requests += 1


@dataclass(frozen=True)
class DeepSeekResult:
    text: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class DeepSeekClient:
    """Async HTTP client for DeepSeek Chat Completions using aiohttp."""

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_DEEPSEEK_MODEL,
        base_url: str = DEFAULT_DEEPSEEK_BASE_URL,
        max_output_tokens: int = 160,
        timeout_seconds: float = 20.0,
    ) -> None:
        self.api_key = api_key.strip()
        self.model = model.strip() or DEFAULT_DEEPSEEK_MODEL
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.max_output_tokens = max(16, max_output_tokens)
        self.timeout_seconds = timeout_seconds
        self._session: Optional[aiohttp.ClientSession] = None

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=self.timeout_seconds)
            self._session = aiohttp.ClientSession(timeout=timeout)
        return self._session

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    async def generate_reply(
        self,
        prompt_text: str,
        context_messages: Sequence[dict[str, str]] = (),
        mode: str = "chat",
        max_tokens_override: Optional[int] = None,
        system_prompt_override: Optional[str] = None,
    ) -> Optional[DeepSeekResult]:
        if not self.is_configured:
            return None

        system_prompt = system_prompt_override or SYSTEM_PROMPT
        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        for item in context_messages:
            role = item.get("role", "user")
            content = item.get("content", "").strip()
            if content:
                messages.append({"role": role, "content": content[:300]})

        if mode == "roast":
            user_content = (
                "მოიფიქრე 1 მოკლე (მაქსიმუმ 1-2 წინადადება), სასაცილო და ოდნავ სარკასტული რეპლიკა "
                f"ამ მესიჯზე:\n{prompt_text[:350]}"
            )
        else:
            user_content = prompt_text[:500]

        messages.append({"role": "user", "content": user_content})

        max_tokens = self.max_output_tokens
        if max_tokens_override is not None:
            max_tokens = min(max_tokens, max(16, max_tokens_override))

        payload: dict[str, object] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.9 if mode == "roast" else 0.8,
        }
        if "deepseek" in self.model.lower() or "deepseek.com" in self.endpoint.lower():
            payload["thinking"] = {"type": "disabled"}
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            session = await self._get_session()
            async with session.post(self.endpoint, json=payload, headers=headers) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    logger.warning("DeepSeek API HTTP %d: %s", resp.status, body[:300])
                    return None
                data = await resp.json()
        except Exception as exc:
            logger.warning("DeepSeek API მოთხოვნა ვერ შესრულდა: %s", exc)
            return None

        try:
            raw_content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            logger.warning("DeepSeek API მოულოდნელი პასუხი: %s", str(data)[:300])
            return None

        text = sanitize_ai_output(str(raw_content or ""))
        if not text:
            return None

        usage = data.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))
        if total_tokens <= 0:
            # Conservative fallback estimate if API omitted usage block
            est_chars = sum(len(m["content"]) for m in messages) + len(text)
            total_tokens = max(1, est_chars // 2)

        return DeepSeekResult(
            text=text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )

    async def generate_gif_query(
        self,
        prompt_text: str,
        context_messages: Sequence[dict[str, str]] = (),
        allow_none: bool = True,
        persona_hint: str = "",
    ) -> Optional[DeepSeekResult]:
        """Asks DeepSeek for a short English reaction GIF search phrase (2-4 words)."""
        if not self.is_configured:
            return None

        system_content = GIF_QUERY_SYSTEM_PROMPT
        if not allow_none:
            system_content = system_content.replace(
                "If the message is completely bland or no reaction GIF fits well, reply with exactly: NONE",
                "Always output a fitting 2 to 4 word English reaction GIF search phrase.",
            )
        if persona_hint:
            system_content = f"{system_content} Extra context: {persona_hint}"

        messages: list[dict[str, str]] = [{"role": "system", "content": system_content}]
        for item in context_messages[-4:]:
            content = item.get("content", "").strip()
            if content:
                messages.append({"role": item.get("role", "user"), "content": content[:200]})
        messages.append({"role": "user", "content": prompt_text[:350]})

        payload: dict[str, object] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": 20,
            "temperature": 0.7,
        }
        if "deepseek" in self.model.lower() or "deepseek.com" in self.endpoint.lower():
            payload["thinking"] = {"type": "disabled"}
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            session = await self._get_session()
            async with session.post(self.endpoint, json=payload, headers=headers) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    logger.warning("DeepSeek GIF query HTTP %d: %s", resp.status, body[:200])
                    return None
                data = await resp.json()
        except Exception as exc:
            logger.warning("DeepSeek GIF query მოთხოვნა ვერ შესრულდა: %s", exc)
            return None

        try:
            raw_content = str(data["choices"][0]["message"]["content"] or "")
        except (KeyError, IndexError, TypeError):
            return None

        usage = data.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))
        if total_tokens <= 0:
            est_chars = sum(len(m["content"]) for m in messages) + len(raw_content)
            total_tokens = max(1, est_chars // 2)

        query = clean_gif_query(raw_content)
        return DeepSeekResult(
            text=query or "",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )
