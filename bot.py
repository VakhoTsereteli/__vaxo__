from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import re
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Sequence
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands
from dotenv import load_dotenv

from deepseek_client import (
    AIUsageState,
    DEFAULT_DEEPSEEK_BASE_URL,
    DEFAULT_DEEPSEEK_GIF_MODEL,
    DEFAULT_DEEPSEEK_MODEL,
    SELF_HARM_SUPPORT_MESSAGE,
    DeepSeekClient,
    contains_self_harm_signal,
)
from gif_client import GifSearchClient
from random_templates import (
    DAILY_DEBATE_QUESTIONS,
    DEAD_CHAT_MESSAGES,
    ESSAY_ROAST_REPLIES,
    FAKE_SYSTEM_PANIC_MESSAGES,
    GENERAL_ROAST_REPLIES,
    HOROSCOPE_VIBE_MESSAGES,
    KEYWORD_TRIGGERS,
    LATE_NIGHT_REPLIES,
    RANDOM_REACTION_EMOJIS,
)
from special_target import (
    CAPTCHA_SPECS,
    DEFAULT_VIP_TARGET_USER_ID,
    VIP_AI_DETECTOR_TEMPLATES,
    VIP_ANTI_PURIST_SYSTEM_PROMPT,
    VIP_COMMAND_WATERMARKS,
    VIP_CRASH_LOGS,
    VIP_ENTRANCE_ALERTS,
    VIP_REACTION_EMOJIS,
    VIP_TECH_TRIGGERS,
    VIS_AR_MOSVLIA_RE,
    VIS_AR_MOSVLIA_REPLIES,
    CaptchaSpec,
    check_captcha_answer,
    format_incident_report,
)

BASE_DIR = Path(__file__).resolve().parent
STATS_FILE = BASE_DIR / "yap_stats.json"
HISTORY_DIR = BASE_DIR / "stats_history"

MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(<?(?:https?://|www\.)[^)\s]+>?\)", re.IGNORECASE)
URL_RE = re.compile(r"<?(?:https?://|www\.)\S+>?", re.IGNORECASE)
CUSTOM_EMOJI_RE = re.compile(r"<a?:\w+:\d+>")
MENTION_RE = re.compile(r"<(?:@!?|@&|#)\d+>")
TIMESTAMP_RE = re.compile(r"<t:\d+(?::[tTdDfFR])?>")
EMOJI_MOD_RE = re.compile(r"[\ufe0e\ufe0f\u20e3\U0001f3fb-\U0001f3ff]")
ZWJ_SEQ_RE = re.compile(r"(?:.\u200d)+.")
FLAG_RE = re.compile(r"[\U0001f1e6-\U0001f1ff]{2}")
WHITESPACE_RE = re.compile(r"\s+")

_SIX_PART = r"(?:6|s+i+(?:x+|q+s+|k+s+)|ს+ი+(?:ქ+|კ+)ს+|ე+ქ+ვ+ს+ი*|e+(?:q|k)+v+s+i*)"
_SEVEN_PART = r"(?:7|s+e+v+e+n+|ს+ე+ვ+ე+ნ+ი*|შ+ვ+ი+დ+ი*|sh+v+i+d+i*)"
SIX_SEVEN_RE = re.compile(
    rf"(?<!\w)(?:"
    rf"{_SIX_PART}[\s\-–—/.,:'’_]*{_SEVEN_PART}"
    rf"|s+i+x+t+y+[\s\-–—]*s+e+v+e+n+"
    rf"|ს+ა+მ+ო+ც+დ+ა+შ+ვ+ი+დ+ი*"
    rf"|s+a+m+o+c+d+a+sh+v+i+d+i*"
    rf")(?!\w)",
    re.IGNORECASE,
)

SIX_SEVEN_REPLIES = (
    "🤷‍♂️ **SIXXX-SEVEEEN!** (დღეს: **{user_daily}-ჯერ** | სერვერზე დღეს: **{guild_daily}**)",
    "🙌 **6-7!!** (დღეს {user_daily}-ეჯერ | სერვერზე დღეს: **{guild_daily}**)",
    "🏀 **Six-Seven!** LaMelo ამაყობს შენით (დღეს: **{user_daily}-ჯერ** | სულ: {user_total})",
)

DEFAULT_SIX_SEVEN_HATER_IDS = frozenset({382832082851725312})

SIX_SEVEN_HATER_REPLIES = (
    "# 🚨🚨🚨 სასწრაფო განგაში! ისტორიული მომენტი! 🚨🚨🚨\n"
    "## 📸 {mention}-მ, ვინც 6-7-ს ვერ იტანს, თვითონ დაწერა **SIX-SEVEN**!! 💀🎺🎉\n\n"
    "🙌 **დაიჭირეთ, დაასქრინეთ, არქივში შეინახეთ!**\n"
    "🏀 LaMelo Ball ფეხზე ადგა და ტაშს უკრავს! 👏\n"
    "📊 ჩავარდნების მთვლელი — დღეს: **{user_daily}-ჯერ** | სულ ისტორიაში: **{user_total}-ჯერ** *(სერვერზე დღეს: {guild_daily})*",
    "# 🎺🔥 BREAKING NEWS: მოღალატე გამოვლინდა! 🔥🎺\n"
    "## 😱 {mention} „ვერ ვიტან 6-7-ს“ → და მაინც დაწერა **6-7**!! 🤷‍♂️🎆\n\n"
    "📸 **ყველამ დაასქრინეთ სანამ წაშლის!**\n"
    "🏆 ოფიციალურად მიღებულია **6-7 Brainrot კლუბში** 👑\n"
    "📊 დღეს: **{user_daily}-ჯერ** | სულ ისტორიაში: **{user_total}-ჯერ** *(სერვერზე დღეს: {guild_daily})*",
    "# 🎆🚨 კედელზე გასაკრავი მომენტი! 🚨🎆\n"
    "## 💀 {mention}-მ თავისივე პრინციპებს უღალატა და დაწერა **SIXXX-SEVEEEN**!! 🗣️🔥\n\n"
    "🚨 **სერვერზე საგანგებო მდგომარეობა გამოცხადდა!**\n"
    "🎉 სიძულვილიდან სიყვარულამდე ერთი `6-7` ყოფილა 😂\n"
    "📊 დღეს: **{user_daily}-ჯერ** | სულ ისტორიაში: **{user_total}-ჯერ** *(სერვერზე დღეს: {guild_daily})*",
)

SIX_SEVEN_HATER_REACTIONS = ("🚨", "📸", "6️⃣", "7️⃣")

MAX_PRIZE_TIMEOUT_MINUTES = 10

MEDALS = ("🥇", "🥈", "🥉")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("yap-leaderboard-bot")


def _parse_optional_int(value: Optional[str]) -> Optional[int]:
    if not value or not value.strip():
        return None
    try:
        return int(value.strip())
    except ValueError as exc:
        raise ValueError(f"Expected integer ID, got: {value!r}") from exc


def _parse_int_range(value: Optional[str], default: int, min_value: int, max_value: int) -> int:
    parsed = default if (not value or not value.strip()) else int(value.strip())
    return max(min_value, min(parsed, max_value))


def _parse_float_range(value: Optional[str], default: float, min_value: float, max_value: float) -> float:
    parsed = default if (not value or not value.strip()) else float(value.strip())
    return max(min_value, min(parsed, max_value))


def _parse_bool(value: Optional[str], default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_id_set(value: Optional[str]) -> set[int]:
    if not value or not value.strip():
        return set()
    ids: set[int] = set()
    for part in value.split(","):
        cleaned = part.strip()
        if cleaned:
            ids.add(int(cleaned))
    return ids


@dataclass(frozen=True)
class BotConfig:
    token: str
    announce_hour: int
    announce_minute: int
    timezone: str
    yap_min_chars: int
    ignore_user_ids: set[int]
    six_seven_hater_ids: set[int]
    announce_channel_id: Optional[int]
    random_features_enabled: bool = True
    random_reply_cooldown_minutes: int = 5
    random_reply_chance: float = 0.20
    random_keyword_chance: float = 0.80
    random_essay_min_chars: int = 180
    random_essay_chance: float = 0.65
    random_late_night_chance: float = 0.45
    random_reaction_chance: float = 0.15
    random_reaction_cooldown_minutes: int = 2
    dead_chat_hours: int = 4
    spontaneous_daily_enabled: bool = True
    deepseek_api_key: str = ""
    deepseek_model: str = DEFAULT_DEEPSEEK_MODEL
    deepseek_gif_model: str = DEFAULT_DEEPSEEK_GIF_MODEL
    deepseek_base_url: str = DEFAULT_DEEPSEEK_BASE_URL
    deepseek_max_output_tokens: int = 120
    deepseek_daily_token_limit: int = 50_000
    deepseek_monthly_token_limit: int = 500_000
    deepseek_user_daily_request_limit: int = 12
    deepseek_user_daily_token_limit: int = 4_000
    deepseek_context_messages: int = 4
    deepseek_user_cooldown_seconds: int = 15
    deepseek_random_reply_ratio: float = 0.50
    vip_target_user_id: Optional[int] = DEFAULT_VIP_TARGET_USER_ID
    vip_reply_cooldown_minutes: int = 4
    vip_entrance_hours: int = 3
    vip_reaction_chance: float = 0.25
    vip_reaction_cooldown_minutes: int = 3
    vip_captcha_daily_max: int = 2
    giphy_api_key: str = ""
    klipy_api_key: str = ""
    ai_gif_enabled: bool = True
    ai_gif_chance: float = 0.12
    ai_gif_cooldown_minutes: int = 10

    @classmethod
    def from_env(cls) -> BotConfig:
        load_dotenv(BASE_DIR / ".env")
        token = (os.getenv("DISCORD_TOKEN") or "").strip()
        if not token:
            raise RuntimeError("DISCORD_TOKEN არ არის მითითებული .env ფაილში.")

        tz_name = (os.getenv("TIMEZONE") or "Asia/Tbilisi").strip()
        # Validate timezone eagerly
        ZoneInfo(tz_name)

        ignore_raw = os.getenv("IGNORE_USER_IDS") or os.getenv("IMMUNE_USER_IDS")
        haters_raw = os.getenv("SIX_SEVEN_HATER_IDS")
        hater_ids = (
            _parse_id_set(haters_raw)
            if (haters_raw is not None and haters_raw.strip())
            else set(DEFAULT_SIX_SEVEN_HATER_IDS)
        )
        vip_raw = os.getenv("VIP_TARGET_USER_ID")
        if vip_raw is None or not vip_raw.strip():
            vip_target_id: Optional[int] = DEFAULT_VIP_TARGET_USER_ID
        elif vip_raw.strip().lower() in {"0", "none", "off", "false"}:
            vip_target_id = None
        else:
            vip_target_id = int(vip_raw.strip())

        return cls(
            token=token,
            announce_hour=_parse_int_range(os.getenv("ANNOUNCE_HOUR"), default=23, min_value=0, max_value=23),
            announce_minute=_parse_int_range(os.getenv("ANNOUNCE_MINUTE"), default=59, min_value=0, max_value=59),
            timezone=tz_name,
            yap_min_chars=_parse_int_range(os.getenv("YAP_MIN_CHARS"), default=1, min_value=1, max_value=100_000),
            ignore_user_ids=_parse_id_set(ignore_raw),
            six_seven_hater_ids=hater_ids,
            announce_channel_id=_parse_optional_int(os.getenv("ANNOUNCE_CHANNEL_ID")),
            random_features_enabled=_parse_bool(os.getenv("RANDOM_FEATURES_ENABLED"), default=True),
            random_reply_cooldown_minutes=_parse_int_range(
                os.getenv("RANDOM_REPLY_COOLDOWN_MINUTES"), default=5, min_value=0, max_value=1440
            ),
            random_reply_chance=_parse_float_range(
                os.getenv("RANDOM_REPLY_CHANCE"), default=0.20, min_value=0.0, max_value=1.0
            ),
            random_keyword_chance=_parse_float_range(
                os.getenv("RANDOM_KEYWORD_CHANCE"), default=0.80, min_value=0.0, max_value=1.0
            ),
            random_essay_min_chars=_parse_int_range(
                os.getenv("RANDOM_ESSAY_MIN_CHARS"), default=180, min_value=50, max_value=4000
            ),
            random_essay_chance=_parse_float_range(
                os.getenv("RANDOM_ESSAY_CHANCE"), default=0.65, min_value=0.0, max_value=1.0
            ),
            random_late_night_chance=_parse_float_range(
                os.getenv("RANDOM_LATE_NIGHT_CHANCE"), default=0.45, min_value=0.0, max_value=1.0
            ),
            random_reaction_chance=_parse_float_range(
                os.getenv("RANDOM_REACTION_CHANCE"), default=0.15, min_value=0.0, max_value=1.0
            ),
            random_reaction_cooldown_minutes=_parse_int_range(
                os.getenv("RANDOM_REACTION_COOLDOWN_MINUTES"), default=2, min_value=0, max_value=1440
            ),
            dead_chat_hours=_parse_int_range(
                os.getenv("DEAD_CHAT_HOURS"), default=4, min_value=1, max_value=72
            ),
            spontaneous_daily_enabled=_parse_bool(os.getenv("SPONTANEOUS_DAILY_ENABLED"), default=True),
            deepseek_api_key=(os.getenv("DEEPSEEK_API_KEY") or "").strip(),
            deepseek_model=(os.getenv("DEEPSEEK_MODEL") or DEFAULT_DEEPSEEK_MODEL).strip(),
            deepseek_gif_model=(os.getenv("DEEPSEEK_GIF_MODEL") or DEFAULT_DEEPSEEK_GIF_MODEL).strip(),
            deepseek_base_url=(os.getenv("DEEPSEEK_BASE_URL") or DEFAULT_DEEPSEEK_BASE_URL).strip(),
            deepseek_max_output_tokens=_parse_int_range(
                os.getenv("DEEPSEEK_MAX_OUTPUT_TOKENS"), default=120, min_value=16, max_value=1000
            ),
            deepseek_daily_token_limit=_parse_int_range(
                os.getenv("DEEPSEEK_DAILY_TOKEN_LIMIT"), default=50_000, min_value=0, max_value=50_000_000
            ),
            deepseek_monthly_token_limit=_parse_int_range(
                os.getenv("DEEPSEEK_MONTHLY_TOKEN_LIMIT"), default=500_000, min_value=0, max_value=500_000_000
            ),
            deepseek_user_daily_request_limit=_parse_int_range(
                os.getenv("DEEPSEEK_USER_DAILY_REQUEST_LIMIT"), default=12, min_value=0, max_value=10_000
            ),
            deepseek_user_daily_token_limit=_parse_int_range(
                os.getenv("DEEPSEEK_USER_DAILY_TOKEN_LIMIT"), default=4_000, min_value=0, max_value=5_000_000
            ),
            deepseek_context_messages=_parse_int_range(
                os.getenv("DEEPSEEK_CONTEXT_MESSAGES"), default=4, min_value=0, max_value=20
            ),
            deepseek_user_cooldown_seconds=_parse_int_range(
                os.getenv("DEEPSEEK_USER_COOLDOWN_SECONDS"), default=15, min_value=0, max_value=3600
            ),
            deepseek_random_reply_ratio=_parse_float_range(
                os.getenv("DEEPSEEK_RANDOM_REPLY_RATIO"), default=0.50, min_value=0.0, max_value=1.0
            ),
            vip_target_user_id=vip_target_id,
            vip_reply_cooldown_minutes=_parse_int_range(
                os.getenv("VIP_REPLY_COOLDOWN_MINUTES"), default=4, min_value=0, max_value=1440
            ),
            vip_entrance_hours=_parse_int_range(
                os.getenv("VIP_ENTRANCE_HOURS"), default=3, min_value=1, max_value=72
            ),
            vip_reaction_chance=_parse_float_range(
                os.getenv("VIP_REACTION_CHANCE"), default=0.25, min_value=0.0, max_value=1.0
            ),
            vip_reaction_cooldown_minutes=_parse_int_range(
                os.getenv("VIP_REACTION_COOLDOWN_MINUTES"), default=3, min_value=0, max_value=1440
            ),
            vip_captcha_daily_max=_parse_int_range(
                os.getenv("VIP_CAPTCHA_DAILY_MAX"), default=2, min_value=0, max_value=20
            ),
            giphy_api_key=(os.getenv("GIPHY_API_KEY") or "").strip(),
            klipy_api_key=(os.getenv("KLIPY_API_KEY") or "").strip(),
            ai_gif_enabled=_parse_bool(os.getenv("AI_GIF_ENABLED"), default=True),
            ai_gif_chance=_parse_float_range(
                os.getenv("AI_GIF_CHANCE"), default=0.12, min_value=0.0, max_value=1.0
            ),
            ai_gif_cooldown_minutes=_parse_int_range(
                os.getenv("AI_GIF_COOLDOWN_MINUTES"), default=10, min_value=0, max_value=1440
            ),
        )


class TemplatePicker:
    """Picks random templates while avoiding recently used items in each category."""

    def __init__(self) -> None:
        self._recent: dict[str, deque[int]] = {}

    def pick(self, category: str, items: Sequence[str]) -> str:
        if not items:
            raise ValueError(f"Template pool {category!r} is empty")
        if len(items) == 1:
            return items[0]
        history_len = max(1, len(items) // 2)
        recent = self._recent.get(category)
        if recent is None or recent.maxlen != history_len:
            recent = deque(maxlen=history_len)
            self._recent[category] = recent
        candidates = [idx for idx in range(len(items)) if idx not in recent]
        chosen = random.choice(candidates if candidates else list(range(len(items))))
        recent.append(chosen)
        return items[chosen]


@dataclass
class UserYapStats:
    chars: int = 0
    messages: int = 0
    longest_message: int = 0
    last_channel_id: Optional[int] = None
    username: str = ""


@dataclass
class TimeoutPrizeToken:
    user_id: int
    used: bool = False
    granted_for_date: str = ""
    expires_at: str = ""

    def is_expired(self, now: datetime) -> bool:
        if not self.expires_at:
            return False
        try:
            expiry = datetime.fromisoformat(self.expires_at)
        except ValueError:
            return False
        return now.timestamp() >= expiry.timestamp()


@dataclass
class SixSevenShieldToken:
    user_id: int
    used: bool = False
    granted_for_date: str = ""
    expires_at: str = ""

    def is_expired(self, now: datetime) -> bool:
        if not self.expires_at:
            return False
        try:
            expiry = datetime.fromisoformat(self.expires_at)
        except ValueError:
            return False
        return now.timestamp() >= expiry.timestamp()


def is_admin_or_owner(guild: discord.Guild, member: discord.Member) -> bool:
    return member.id == guild.owner_id or member.guild_permissions.administrator


def can_timeout_member(guild: discord.Guild, member: discord.Member) -> tuple[bool, str]:
    me = guild.me
    if me is None:
        return False, "ბოტის Member ობიექტი ვერ მოიძებნა."
    if not me.guild_permissions.moderate_members:
        return False, "ბოტს არ აქვს Timeout Members (Moderate Members) უფლება."
    if member.id == guild.owner_id:
        return False, "სერვერის მფლობელზე (Owner) timeout შეუძლებელია."
    if member.guild_permissions.administrator:
        return False, "Administrator უფლების მქონე მომხმარებელზე timeout შეუძლებელია."
    if me.top_role <= member.top_role:
        return False, "ბოტის როლი უნდა იყოს სამიზნის უმაღლეს როლზე მაღლა."
    return True, ""


_MINUTES_TOKEN_RE = re.compile(r"^(-?\d+)(?:m|min|mins|წთ)?$", re.IGNORECASE)


def parse_timeout_args(raw_args: str) -> tuple[int, str]:
    """Parses optional minutes (default 10) and optional reason from command args."""
    cleaned = raw_args.strip()
    if not cleaned:
        return MAX_PRIZE_TIMEOUT_MINUTES, ""
    parts = cleaned.split(None, 1)
    match = _MINUTES_TOKEN_RE.match(parts[0])
    if match:
        minutes = int(match.group(1))
        reason = parts[1].strip() if len(parts) > 1 else ""
        return minutes, reason
    return MAX_PRIZE_TIMEOUT_MINUTES, cleaned


def _strip_discord_noise(content: str) -> str:
    text = MD_LINK_RE.sub(r"\1", content)
    text = URL_RE.sub(" ", text)
    text = TIMESTAMP_RE.sub(" ", text)
    text = CUSTOM_EMOJI_RE.sub(" ", text)
    text = MENTION_RE.sub(" ", text)
    return text


def count_text_chars(content: str) -> int:
    text = MD_LINK_RE.sub(r"\1", content)
    text = URL_RE.sub(" ", text)
    text = TIMESTAMP_RE.sub(" ", text)
    text = CUSTOM_EMOJI_RE.sub("x", text)
    text = MENTION_RE.sub(" ", text)
    text = EMOJI_MOD_RE.sub("", text)
    text = ZWJ_SEQ_RE.sub("x", text)
    text = FLAG_RE.sub("x", text)
    text = WHITESPACE_RE.sub(" ", text).strip()
    return len(text)


def compute_message_chars(message: discord.Message) -> int:
    return count_text_chars(message.content)


def contains_six_seven(content: str) -> bool:
    cleaned = _strip_discord_noise(content)
    return SIX_SEVEN_RE.search(cleaned) is not None


def next_daily_run(now: datetime, hour: int, minute: int) -> datetime:
    tz = now.tzinfo
    target_date = now.date()
    candidate = datetime(target_date.year, target_date.month, target_date.day, hour, minute, tzinfo=tz)
    if candidate <= now:
        next_date = target_date + timedelta(days=1)
        candidate = datetime(next_date.year, next_date.month, next_date.day, hour, minute, tzinfo=tz)
    return candidate


def current_round_date_label(now: datetime, announce_hour: int, announce_minute: int) -> str:
    """Returns YYYY-MM-DD for the day ending at `now`."""
    if announce_hour < 12:
        shifted = now - timedelta(hours=announce_hour, minutes=announce_minute, seconds=1)
        return shifted.strftime("%Y-%m-%d")
    return now.strftime("%Y-%m-%d")


def format_time_until(now: datetime, target: datetime) -> str:
    total_minutes = max(0, int((target.timestamp() - now.timestamp()) // 60))
    hours, minutes = divmod(total_minutes, 60)
    if hours > 0:
        return f"{hours} სთ {minutes} წთ"
    return f"{minutes} წთ"


class YapStatsStore:
    """Persists daily yap stats, all-time wins, 6-7 counters, and non-overwriting daily JSON archives."""

    def __init__(self, path: Path = STATS_FILE, history_dir: Path = HISTORY_DIR) -> None:
        self.path = path
        self.history_dir = history_dir
        self.daily: dict[int, dict[int, UserYapStats]] = {}
        self.wins: dict[int, dict[int, int]] = {}
        self.last_channel: dict[int, int] = {}
        self.six_seven_total: dict[int, dict[int, int]] = {}
        self.six_seven_daily: dict[int, dict[int, int]] = {}
        self.timeout_tokens: dict[int, TimeoutPrizeToken] = {}
        self.six_seven_shields: dict[int, SixSevenShieldToken] = {}
        self.ai_usage: AIUsageState = AIUsageState()
        self.vip_incidents: dict[int, list[dict[str, str | int]]] = {}
        self.vip_catchphrase_count: dict[int, int] = {}
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.daily = {
                int(gid): {
                    int(uid): UserYapStats(
                        chars=int(u.get("chars", 0)),
                        messages=int(u.get("messages", 0)),
                        longest_message=int(u.get("longest_message", 0)),
                        last_channel_id=int(u["last_channel_id"]) if u.get("last_channel_id") is not None else None,
                        username=str(u.get("username", "")),
                    )
                    for uid, u in users.items()
                }
                for gid, users in raw.get("daily", {}).items()
            }
            self.wins = {
                int(gid): {int(uid): int(count) for uid, count in users.items()}
                for gid, users in raw.get("wins", {}).items()
            }
            self.last_channel = {
                int(gid): int(cid) for gid, cid in raw.get("last_channel", {}).items()
            }
            self.six_seven_total = {
                int(gid): {int(uid): int(count) for uid, count in users.items()}
                for gid, users in raw.get("six_seven_total", {}).items()
            }
            self.six_seven_daily = {
                int(gid): {int(uid): int(count) for uid, count in users.items()}
                for gid, users in raw.get("six_seven_daily", {}).items()
            }
            self.timeout_tokens = {
                int(gid): TimeoutPrizeToken(
                    user_id=int(t["user_id"]),
                    used=bool(t.get("used", False)),
                    granted_for_date=str(t.get("granted_for_date", "")),
                    expires_at=str(t.get("expires_at", "")),
                )
                for gid, t in raw.get("timeout_tokens", {}).items()
                if isinstance(t, dict) and "user_id" in t
            }
            self.six_seven_shields = {
                int(gid): SixSevenShieldToken(
                    user_id=int(s["user_id"]),
                    used=bool(s.get("used", False)),
                    granted_for_date=str(s.get("granted_for_date", "")),
                    expires_at=str(s.get("expires_at", "")),
                )
                for gid, s in raw.get("six_seven_shields", {}).items()
                if isinstance(s, dict) and "user_id" in s
            }
            raw_ai = raw.get("ai_usage")
            if isinstance(raw_ai, dict):
                self.ai_usage = AIUsageState(
                    day=str(raw_ai.get("day", "")),
                    day_tokens=int(raw_ai.get("day_tokens", 0)),
                    day_requests=int(raw_ai.get("day_requests", 0)),
                    month=str(raw_ai.get("month", "")),
                    month_tokens=int(raw_ai.get("month_tokens", 0)),
                    month_requests=int(raw_ai.get("month_requests", 0)),
                    total_tokens=int(raw_ai.get("total_tokens", 0)),
                    total_requests=int(raw_ai.get("total_requests", 0)),
                    user_day_requests={
                        str(k): int(v) for k, v in (raw_ai.get("user_day_requests") or {}).items()
                    },
                    user_day_tokens={
                        str(k): int(v) for k, v in (raw_ai.get("user_day_tokens") or {}).items()
                    },
                )
            else:
                self.ai_usage = AIUsageState()
            self.vip_incidents = {
                int(gid): list(items)
                for gid, items in raw.get("vip_incidents", {}).items()
                if isinstance(items, list)
            }
            self.vip_catchphrase_count = {
                int(gid): int(count) for gid, count in raw.get("vip_catchphrase_count", {}).items()
            }
        except Exception as exc:
            logger.warning("yap_stats.json-ის წაკითხვა ვერ მოხერხდა (%s) — იწყება სუფთა სტატისტიკით.", exc)
            self.daily = {}
            self.wins = {}
            self.last_channel = {}
            self.six_seven_total = {}
            self.six_seven_daily = {}
            self.timeout_tokens = {}
            self.six_seven_shields = {}
            self.ai_usage = AIUsageState()
            self.vip_incidents = {}
            self.vip_catchphrase_count = {}

    def save(self) -> None:
        payload = {
            "daily": {
                str(gid): {str(uid): asdict(stats) for uid, stats in users.items()}
                for gid, users in self.daily.items()
            },
            "wins": {
                str(gid): {str(uid): count for uid, count in users.items()}
                for gid, users in self.wins.items()
            },
            "last_channel": {str(gid): cid for gid, cid in self.last_channel.items()},
            "six_seven_total": {
                str(gid): {str(uid): count for uid, count in users.items()}
                for gid, users in self.six_seven_total.items()
            },
            "six_seven_daily": {
                str(gid): {str(uid): count for uid, count in users.items()}
                for gid, users in self.six_seven_daily.items()
            },
            "timeout_tokens": {
                str(gid): asdict(token) for gid, token in self.timeout_tokens.items()
            },
            "six_seven_shields": {
                str(gid): asdict(shield) for gid, shield in self.six_seven_shields.items()
            },
            "ai_usage": asdict(self.ai_usage),
            "vip_incidents": {str(gid): items for gid, items in self.vip_incidents.items()},
            "vip_catchphrase_count": {str(gid): count for gid, count in self.vip_catchphrase_count.items()},
        }
        tmp_path = self.path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_path, self.path)

    def save_daily_archive(
        self,
        date_label: str,
        archived_at: str,
        guilds_archive: dict[str, dict],
    ) -> Optional[Path]:
        """Saves a completed day's snapshot into stats_history/ without ever overwriting existing files."""
        if not guilds_archive:
            return None

        self.history_dir.mkdir(parents=True, exist_ok=True)
        target_path = self.history_dir / f"{date_label}.json"
        suffix = 2
        while target_path.exists():
            target_path = self.history_dir / f"{date_label}_{suffix}.json"
            suffix += 1

        payload = {
            "date": date_label,
            "archived_at": archived_at,
            "guilds": guilds_archive,
        }
        tmp_path = target_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_path, target_path)
        logger.info("💾 დღის სტატისტიკა დაარქივდა: %s", target_path)
        return target_path

    def record_message(
        self,
        guild_id: int,
        user_id: int,
        channel_id: int,
        chars: int,
        username: str = "",
    ) -> None:
        guild_stats = self.daily.setdefault(guild_id, {})
        user_stats = guild_stats.setdefault(user_id, UserYapStats())
        user_stats.chars += chars
        user_stats.messages += 1
        if chars > user_stats.longest_message:
            user_stats.longest_message = chars
        user_stats.last_channel_id = channel_id
        if username:
            user_stats.username = username
        self.last_channel[guild_id] = channel_id
        self.save()

    def record_six_seven(self, guild_id: int, user_id: int, channel_id: int) -> tuple[int, int, int, int]:
        """Records a 6-7 use and returns (user_daily, guild_daily, user_total, guild_total)."""
        guild_total_map = self.six_seven_total.setdefault(guild_id, {})
        guild_total_map[user_id] = guild_total_map.get(user_id, 0) + 1

        guild_daily_map = self.six_seven_daily.setdefault(guild_id, {})
        guild_daily_map[user_id] = guild_daily_map.get(user_id, 0) + 1

        self.last_channel[guild_id] = channel_id
        self.save()
        return (
            guild_daily_map[user_id],
            sum(guild_daily_map.values()),
            guild_total_map[user_id],
            sum(guild_total_map.values()),
        )

    def pop_guild_daily(self, guild_id: int) -> tuple[dict[int, UserYapStats], dict[int, int]]:
        yap_data = self.daily.pop(guild_id, {})
        six_seven_data = self.six_seven_daily.pop(guild_id, {})
        self.save()
        return yap_data, six_seven_data

    def pop_all_daily(self) -> tuple[dict[int, dict[int, UserYapStats]], dict[int, dict[int, int]]]:
        yap_data = self.daily
        six_seven_data = self.six_seven_daily
        self.daily = {}
        self.six_seven_daily = {}
        self.save()
        return yap_data, six_seven_data

    def increment_win(self, guild_id: int, user_id: int) -> int:
        guild_wins = self.wins.setdefault(guild_id, {})
        guild_wins[user_id] = guild_wins.get(user_id, 0) + 1
        self.save()
        return guild_wins[user_id]

    def grant_timeout_token(
        self,
        guild_id: int,
        user_id: int,
        date_label: str,
        expires_at: datetime,
    ) -> TimeoutPrizeToken:
        token = TimeoutPrizeToken(
            user_id=user_id,
            used=False,
            granted_for_date=date_label,
            expires_at=expires_at.isoformat(timespec="seconds"),
        )
        self.timeout_tokens[guild_id] = token
        self.save()
        return token

    def mark_timeout_token_used(self, guild_id: int) -> None:
        token = self.timeout_tokens.get(guild_id)
        if token is not None:
            token.used = True
            self.save()

    def grant_six_seven_shield(
        self,
        guild_id: int,
        user_id: int,
        date_label: str,
        expires_at: datetime,
    ) -> SixSevenShieldToken:
        shield = SixSevenShieldToken(
            user_id=user_id,
            used=False,
            granted_for_date=date_label,
            expires_at=expires_at.isoformat(timespec="seconds"),
        )
        self.six_seven_shields[guild_id] = shield
        self.save()
        return shield

    def mark_six_seven_shield_used(self, guild_id: int) -> None:
        shield = self.six_seven_shields.get(guild_id)
        if shield is not None:
            shield.used = True
            self.save()

    def can_use_ai(
        self,
        now: datetime,
        daily_limit: int,
        monthly_limit: int,
        user_id: Optional[int] = None,
        user_daily_req_limit: int = 0,
        user_daily_token_limit: int = 0,
    ) -> tuple[bool, str]:
        changed = self.ai_usage.rollover(now)
        ok, reason = self.ai_usage.check_budget(
            now=now,
            daily_limit=daily_limit,
            monthly_limit=monthly_limit,
            user_id=user_id,
            user_daily_req_limit=user_daily_req_limit,
            user_daily_token_limit=user_daily_token_limit,
        )
        if changed:
            self.save()
        return ok, reason

    def record_ai_usage(self, now: datetime, tokens_used: int, user_id: Optional[int] = None) -> AIUsageState:
        self.ai_usage.record(now, tokens_used, user_id=user_id)
        self.save()
        return self.ai_usage

    def add_vip_incident(self, guild_id: int, summary: str, reported_by: str, date_str: str) -> dict[str, str | int]:
        incidents = self.vip_incidents.setdefault(guild_id, [])
        next_id = (int(incidents[-1]["id"]) + 1) if incidents else 1
        entry: dict[str, str | int] = {
            "id": next_id,
            "date": date_str,
            "summary": summary.strip()[:300],
            "reported_by": reported_by,
        }
        incidents.append(entry)
        self.save()
        return entry

    def increment_vip_catchphrase(self, guild_id: int) -> int:
        self.vip_catchphrase_count[guild_id] = self.vip_catchphrase_count.get(guild_id, 0) + 1
        self.save()
        return self.vip_catchphrase_count[guild_id]


@dataclass
class ActiveCaptcha:
    user_id: int
    spec: CaptchaSpec
    timeout_task: Optional[asyncio.Task[None]] = None


class YapLeaderboardBot(commands.Bot):
    def __init__(self, config: BotConfig) -> None:
        intents = discord.Intents.none()
        intents.guilds = True
        intents.guild_messages = True
        intents.message_content = True

        super().__init__(
            command_prefix="!",
            intents=intents,
            max_messages=None,  # Minimal RAM usage
        )
        self.config = config
        self.tz = ZoneInfo(config.timezone)
        self.store = YapStatsStore()
        self.timeout_lock = asyncio.Lock()
        self.ai_lock = asyncio.Lock()
        self.picker = TemplatePicker()
        self.deepseek = DeepSeekClient(
            api_key=config.deepseek_api_key,
            model=config.deepseek_model,
            gif_model=config.deepseek_gif_model,
            base_url=config.deepseek_base_url,
            max_output_tokens=config.deepseek_max_output_tokens,
        )
        self.gif_client = GifSearchClient(
            giphy_api_key=config.giphy_api_key,
            klipy_api_key=config.klipy_api_key,
        )
        self._scheduler_task: Optional[asyncio.Task[None]] = None
        self._spontaneous_task: Optional[asyncio.Task[None]] = None

        # Runtime state for random replies, reactions, AI context, GIFs, and spontaneous messages
        self.last_random_reply_at: dict[int, datetime] = {}
        self.last_random_reaction_at: dict[int, datetime] = {}
        self.last_ai_gif_at: dict[int, datetime] = {}
        self.last_human_message_at: dict[int, datetime] = {}
        self.dead_chat_revived: dict[int, bool] = {}
        self.last_spontaneous_at: dict[int, datetime] = {}
        self.known_active_users: dict[int, set[int]] = {}
        self._daily_spontaneous_schedule: dict[int, tuple[str, list[datetime]]] = {}
        self.channel_context: dict[int, deque[dict[str, str]]] = {}
        self.last_ai_user_at: dict[int, datetime] = {}

        # VIP target runtime state
        self.active_captchas: dict[tuple[int, int], ActiveCaptcha] = {}
        self.vip_last_message_at: dict[int, datetime] = {}
        self.vip_last_reply_at: dict[int, datetime] = {}
        self.vip_last_reaction_at: dict[int, datetime] = {}
        self.vip_captcha_daily_count: dict[int, tuple[str, int]] = {}

    async def setup_hook(self) -> None:
        self._scheduler_task = asyncio.create_task(self._daily_announce_worker())
        if self.config.random_features_enabled:
            self._spontaneous_task = asyncio.create_task(self._spontaneous_worker())

    async def close(self) -> None:
        for task in (self._scheduler_task, self._spontaneous_task):
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        for active in list(self.active_captchas.values()):
            if active.timeout_task is not None and not active.timeout_task.done():
                active.timeout_task.cancel()
        self.active_captchas.clear()
        await self.deepseek.close()
        await self.gif_client.close()
        self.store.save()
        await super().close()

    async def on_ready(self) -> None:
        now = datetime.now(self.tz)
        for guild in self.guilds:
            self.last_human_message_at.setdefault(guild.id, now)
        logger.info("ბოტი გაშვებულია როგორც: %s (ID: %s)", self.user, self.user.id if self.user else "?")
        logger.info(
            "🏆 Top Yapper ყოველდღე გამოცხადდება %02d:%02d-ზე (%s).",
            self.config.announce_hour,
            self.config.announce_minute,
            self.config.timezone,
        )
        if self.deepseek.is_configured:
            logger.info(
                "🤖 DeepSeek ჩართულია (%s | ლიმიტები: %d/პასუხი, %s/დღე, %s/თვე).",
                self.config.deepseek_model,
                self.config.deepseek_max_output_tokens,
                f"{self.config.deepseek_daily_token_limit:,}",
                f"{self.config.deepseek_monthly_token_limit:,}",
            )
        else:
            logger.info("ℹ️ DEEPSEEK_API_KEY ცარიელია — AI პასუხები გამორთულია, მუშაობს მხოლოდ შაბლონები.")
        if self.config.ai_gif_enabled and self.deepseek.is_configured and self.gif_client.is_configured:
            logger.info("🎬 AI თემატური GIF-ები ჩართულია (%s).", self.gif_client.provider_name)
        elif self.config.ai_gif_enabled:
            logger.info("ℹ️ AI GIF-ებისთვის საჭიროა DEEPSEEK_API_KEY + GIPHY_API_KEY (ან KLIPY_API_KEY).")

    async def on_message(self, message: discord.Message) -> None:
        if (
            message.author.bot
            or message.webhook_id is not None
            or message.guild is None
            or (self.user is not None and message.author.id == self.user.id)
        ):
            return

        # Process commands without counting them as yapping
        ctx = await self.get_context(message)
        if ctx.valid:
            await self.invoke(ctx)
            return

        if message.author.id in self.config.ignore_user_ids:
            return

        now = datetime.now(self.tz)
        guild_id = message.guild.id
        self.last_human_message_at[guild_id] = now
        self.dead_chat_revived[guild_id] = False
        self.store.last_channel[guild_id] = message.channel.id
        self.known_active_users.setdefault(guild_id, set()).add(message.author.id)

        author_is_admin = isinstance(message.author, discord.Member) and is_admin_or_owner(
            message.guild, message.author
        )

        msg_chars = compute_message_chars(message)
        if not author_is_admin and msg_chars > 0:
            self.store.record_message(
                guild_id=guild_id,
                user_id=message.author.id,
                channel_id=message.channel.id,
                chars=msg_chars,
                username=message.author.display_name,
            )

        triggered_six_seven = False
        if contains_six_seven(message.content):
            triggered_six_seven = True
            user_daily, guild_daily, user_total, _ = self.store.record_six_seven(
                guild_id=guild_id,
                user_id=message.author.id,
                channel_id=message.channel.id,
            )
            is_hater = message.author.id in self.config.six_seven_hater_ids
            if is_hater:
                reply_text = self.picker.pick("six_seven_hater", SIX_SEVEN_HATER_REPLIES).format(
                    mention=message.author.mention,
                    user_daily=user_daily,
                    guild_daily=guild_daily,
                    user_total=user_total,
                )
                for emoji in SIX_SEVEN_HATER_REACTIONS:
                    try:
                        await message.add_reaction(emoji)
                    except discord.HTTPException:
                        break
            else:
                reply_text = self.picker.pick("six_seven", SIX_SEVEN_REPLIES).format(
                    user_daily=user_daily,
                    guild_daily=guild_daily,
                    user_total=user_total,
                )
            try:
                await message.reply(reply_text, mention_author=is_hater)
            except discord.HTTPException as exc:
                logger.warning("6-7 პასუხის გაგზავნა ვერ მოხერხდა: %s", exc)

        # 0-token safety guard: never send self-harm/suicide content to AI or roast/GIF it
        if contains_self_harm_signal(message.content):
            if self._is_direct_bot_interaction(message):
                try:
                    await message.reply(SELF_HARM_SUPPORT_MESSAGE, mention_author=False)
                except discord.HTTPException:
                    pass
            return

        is_vip = self.is_vip_target(message.author.id)
        prev_vip_seen = self.vip_last_message_at.get(guild_id) if is_vip else None
        if is_vip:
            self.vip_last_message_at[guild_id] = now

        handled_special = False

        # VIP active CAPTCHA answer check (highest priority after 6-7)
        if not triggered_six_seven and is_vip:
            handled_special = await self.resolve_vip_captcha_if_active(message)

        # VIP signature catchphrase ("ვის არ მოსვლია")
        if not triggered_six_seven and not handled_special and is_vip and VIS_AR_MOSVLIA_RE.search(message.content):
            handled_special = await self.handle_vip_catchphrase(message, now=now)

        # Direct @bot mention or reply-to-bot AI chat
        if not triggered_six_seven and not handled_special and self._is_direct_bot_interaction(message):
            prompt_text = self._strip_bot_mention(message.content)
            handled_special = await self.handle_direct_ai_reply(message, prompt_text, now=now)

        # VIP specialized mechanics (Entrance Alert, Tech Triggers, CAPTCHA, AI Detector, Crash Logs, Anti-Purist AI)
        if not triggered_six_seven and not handled_special and is_vip and self.config.random_features_enabled:
            handled_special = await self.maybe_handle_vip_message(
                message=message,
                msg_chars=msg_chars,
                prev_vip_seen=prev_vip_seen,
                now=now,
            )

        if self.config.random_features_enabled and not handled_special and not is_vip:
            replied_random = await self.maybe_handle_random_reply_and_reaction(
                message=message,
                msg_chars=msg_chars,
                triggered_six_seven=triggered_six_seven,
                now=now,
            )
            if replied_random is not None:
                handled_special = True

        # Guaranteed AI-only thematic GIF reaction (only if no text reply was already sent)
        if not triggered_six_seven and not handled_special and self.config.ai_gif_enabled:
            await self.maybe_send_ai_gif(
                message=message,
                msg_chars=msg_chars,
                is_vip=is_vip,
                now=now,
            )

        self._append_channel_context(
            channel_id=message.channel.id,
            role="user",
            content=self._format_message_for_ai(message),
        )

    def is_vip_target(self, user_id: int) -> bool:
        return self.config.vip_target_user_id is not None and user_id == self.config.vip_target_user_id

    def vip_watermark(self, user_id: int) -> str:
        if not self.is_vip_target(user_id):
            return ""
        return "\n\n" + self.picker.pick("vip_watermark", VIP_COMMAND_WATERMARKS)

    async def launch_vip_captcha(
        self,
        channel: discord.abc.Messageable,
        guild_id: int,
        channel_id: int,
        target_user_id: int,
        now: Optional[datetime] = None,
        spec: Optional[CaptchaSpec] = None,
        reply_to: Optional[discord.Message] = None,
        timeout_seconds: float = 120.0,
    ) -> CaptchaSpec:
        now = now or datetime.now(self.tz)
        key = (guild_id, channel_id)
        old = self.active_captchas.pop(key, None)
        if old is not None and old.timeout_task is not None and not old.timeout_task.done():
            old.timeout_task.cancel()

        if spec is None:
            idx_str = self.picker.pick("vip_captcha", [str(i) for i in range(len(CAPTCHA_SPECS))])
            spec = CAPTCHA_SPECS[int(idx_str)]

        prompt = (
            f"🤖 **[LMArena Human Verification]**\n"
            f"<@{target_user_id}>, დაფიქსირდა ბოტის მსგავსი აქტივობა! დაადასტურე რომ ადამიანი ხარ (გაქვს 2 წუთი):\n"
            f"👉 {spec.question}"
        )
        allowed = discord.AllowedMentions(users=[discord.Object(id=target_user_id)])
        try:
            if reply_to is not None:
                await reply_to.reply(prompt, mention_author=True, allowed_mentions=allowed)
            else:
                await channel.send(prompt, allowed_mentions=allowed)
        except discord.HTTPException as exc:
            logger.warning("VIP CAPTCHA-ს გაგზავნა ვერ მოხერხდა: %s", exc)
            return spec

        async def _expire_captcha() -> None:
            try:
                await asyncio.sleep(timeout_seconds)
            except asyncio.CancelledError:
                return
            current = self.active_captchas.get(key)
            if current is None or current.spec is not spec:
                return
            self.active_captchas.pop(key, None)
            try:
                await channel.send(
                    f"⏰ **CAPTCHA ვადა ამოიწურა!** <@{target_user_id}> ვერ დაამტკიცა ადამიანობა — "
                    f"სტატუსი: **Confirmed LMArena Bot** 🤖 *(ვის არ მოსვლია)*",
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            except discord.HTTPException:
                pass

        task: Optional[asyncio.Task[None]] = None
        if timeout_seconds > 0:
            task = asyncio.create_task(_expire_captcha())
        self.active_captchas[key] = ActiveCaptcha(user_id=target_user_id, spec=spec, timeout_task=task)
        return spec

    async def resolve_vip_captcha_if_active(self, message: discord.Message) -> bool:
        assert message.guild is not None
        key = (message.guild.id, message.channel.id)
        active = self.active_captchas.get(key)
        if active is None or active.user_id != message.author.id:
            return False

        self.active_captchas.pop(key, None)
        if active.timeout_task is not None and not active.timeout_task.done():
            active.timeout_task.cancel()

        passed = check_captcha_answer(active.spec, message.content)
        reply_text = active.spec.success_reply if passed else active.spec.fail_reply
        try:
            await message.reply(reply_text, mention_author=False, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException as exc:
            logger.warning("CAPTCHA პასუხის გაგზავნა ვერ მოხერხდა: %s", exc)
        return True

    async def handle_vip_catchphrase(self, message: discord.Message, now: datetime) -> bool:
        assert message.guild is not None
        guild_id = message.guild.id
        count = self.store.increment_vip_catchphrase(guild_id)
        date_str = now.strftime("%Y-%m-%d")
        incident = self.store.add_vip_incident(
            guild_id=guild_id,
            summary=f"თვითონ თქვა „ვის არ მოსვლია“ (მესიჯი: {message.content[:120]})",
            reported_by=message.author.display_name,
            date_str=date_str,
        )
        reply_text = self.picker.pick("vip_catchphrase", VIS_AR_MOSVLIA_REPLIES).format(count=count)
        report = format_incident_report(
            incident_id=int(incident["id"]),
            summary=str(incident["summary"]),
            reported_by=str(incident["reported_by"]),
            date_str=date_str,
        )
        try:
            await message.reply(f"{reply_text}\n\n{report}", mention_author=False)
        except discord.HTTPException as exc:
            logger.warning("VIP catchphrase პასუხი ვერ გაიგზავნა: %s", exc)
        return True

    def _can_trigger_daily_captcha(self, guild_id: int, now: datetime) -> bool:
        if self.config.vip_captcha_daily_max <= 0:
            return False
        today = now.strftime("%Y-%m-%d")
        rec = self.vip_captcha_daily_count.get(guild_id)
        if rec is None or rec[0] != today:
            return True
        return rec[1] < self.config.vip_captcha_daily_max

    def _record_daily_captcha(self, guild_id: int, now: datetime) -> None:
        today = now.strftime("%Y-%m-%d")
        rec = self.vip_captcha_daily_count.get(guild_id)
        count = 1 if (rec is None or rec[0] != today) else rec[1] + 1
        self.vip_captcha_daily_count[guild_id] = (today, count)

    async def maybe_handle_vip_message(
        self,
        message: discord.Message,
        msg_chars: int,
        prev_vip_seen: Optional[datetime],
        now: datetime,
    ) -> bool:
        assert message.guild is not None
        guild_id = message.guild.id

        # 1. Silent VIP emoji reaction (higher chance, shorter cooldown)
        if msg_chars > 0:
            last_react = self.vip_last_reaction_at.get(guild_id)
            react_cd = timedelta(minutes=self.config.vip_reaction_cooldown_minutes)
            if (last_react is None or (now - last_react) >= react_cd) and (
                random.random() < self.config.vip_reaction_chance
            ):
                emoji = self.picker.pick("vip_reaction", VIP_REACTION_EMOJIS)
                try:
                    await message.add_reaction(emoji)
                    self.vip_last_reaction_at[guild_id] = now
                except discord.HTTPException:
                    pass

        # 2. Entrance alert after 3+ hours of silence
        if prev_vip_seen is not None and (now - prev_vip_seen) >= timedelta(hours=self.config.vip_entrance_hours):
            entrance = self.picker.pick("vip_entrance", VIP_ENTRANCE_ALERTS).format(mention=message.author.mention)
            self.vip_last_reply_at[guild_id] = now
            try:
                await message.reply(entrance, mention_author=False, allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass
            return True

        # 3. VIP reply cooldown check
        last_reply = self.vip_last_reply_at.get(guild_id)
        reply_cd = timedelta(minutes=self.config.vip_reply_cooldown_minutes)
        if last_reply is not None and (now - last_reply) < reply_cd:
            return False

        cleaned = _strip_discord_noise(message.content).strip()
        if not cleaned:
            return False

        # 3a. Personal Tech-Stack triggers (Go / Zig / CSS / JS / React / .NET / Python / AI / Square)
        for idx, (pattern, replies) in enumerate(VIP_TECH_TRIGGERS):
            if pattern.search(cleaned):
                if random.random() < 0.75:
                    self.vip_last_reply_at[guild_id] = now
                    text = self.picker.pick(f"vip_tech_{idx}", replies)
                    try:
                        await message.reply(text, mention_author=False, allowed_mentions=discord.AllowedMentions.none())
                    except discord.HTTPException:
                        pass
                    return True
                break

        # 3b. Interactive LMArena Human CAPTCHA (up to 2/day)
        if self._can_trigger_daily_captcha(guild_id, now) and random.random() < 0.15:
            self.vip_last_reply_at[guild_id] = now
            self._record_daily_captcha(guild_id, now)
            await self.launch_vip_captcha(
                channel=message.channel,
                guild_id=guild_id,
                channel_id=message.channel.id,
                target_user_id=message.author.id,
                now=now,
                reply_to=message,
            )
            return True

        # 3c. Fake AI Detector on longer/articulate messages (60+ chars)
        if msg_chars >= 60 and random.random() < 0.25:
            pct = round(random.uniform(89.3, 99.8), 1)
            human_pct = round(100.0 - pct, 1)
            text = self.picker.pick("vip_ai_detector", VIP_AI_DETECTOR_TEMPLATES).format(
                pct=pct,
                human_pct=human_pct,
            )
            self.vip_last_reply_at[guild_id] = now
            try:
                await message.reply(text, mention_author=False, allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass
            return True

        # 3d. Crash Log / Compiler Error OR Anti-Purist DeepSeek roast
        roll = random.random()
        if roll < 0.25:
            text = self.picker.pick("vip_crash_log", VIP_CRASH_LOGS)
            self.vip_last_reply_at[guild_id] = now
            try:
                await message.reply(text, mention_author=False, allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass
            return True

        if msg_chars >= 20 and len(cleaned.split()) >= 3 and self.deepseek.is_configured and roll < 0.55:
            ai_text, _ = await self.generate_ai_reply(
                channel_id=message.channel.id,
                prompt_text=self._format_message_for_ai(message),
                mode="roast",
                now=now,
                max_tokens_override=100,
                system_prompt_override=VIP_ANTI_PURIST_SYSTEM_PROMPT,
            )
            if ai_text is not None:
                self.vip_last_reply_at[guild_id] = now
                try:
                    await message.reply(ai_text, mention_author=False, allowed_mentions=discord.AllowedMentions.none())
                except discord.HTTPException:
                    pass
                return True

        return False

    def _format_message_for_ai(self, message: discord.Message, override_text: Optional[str] = None) -> str:
        body = (override_text if override_text is not None else message.content).strip()[:280]
        author = message.author.display_name
        ref = message.reference
        if ref is not None and isinstance(ref.resolved, discord.Message):
            ref_author = ref.resolved.author.display_name
            ref_body = ref.resolved.content.strip().replace("\n", " ")[:90]
            if ref_body:
                return f'{author} (replying to {ref_author}: "{ref_body}"): {body}'
        return f"{author}: {body}"

    def _append_channel_context(self, channel_id: int, role: str, content: str) -> None:
        max_ctx = self.config.deepseek_context_messages
        if max_ctx <= 0 or not content.strip():
            return
        buf = self.channel_context.get(channel_id)
        if buf is None or buf.maxlen != max_ctx:
            buf = deque(maxlen=max_ctx)
            self.channel_context[channel_id] = buf
        buf.append({"role": role, "content": content.strip()[:300]})

    def _is_direct_bot_interaction(self, message: discord.Message) -> bool:
        if self.user is None:
            return False
        if not message.mention_everyone and any(u.id == self.user.id for u in message.mentions):
            return True
        if message.reference is not None and isinstance(message.reference.resolved, discord.Message):
            if message.reference.resolved.author.id == self.user.id:
                return True
        return False

    def _strip_bot_mention(self, content: str) -> str:
        if self.user is None:
            return content.strip()
        return re.sub(rf"<@!?{self.user.id}>", "", content).strip()

    async def generate_ai_reply(
        self,
        channel_id: int,
        prompt_text: str,
        mode: str = "chat",
        now: Optional[datetime] = None,
        max_tokens_override: Optional[int] = None,
        system_prompt_override: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> tuple[Optional[str], Optional[str]]:
        """Generates a DeepSeek reply while enforcing strict server and per-user token limits.

        Returns (reply_text, limit_or_error_reason).
        """
        if not self.deepseek.is_configured:
            return None, "DEEPSEEK_API_KEY არ არის მითითებული."

        now = now or datetime.now(self.tz)
        async with self.ai_lock:
            ok, reason = self.store.can_use_ai(
                now=now,
                daily_limit=self.config.deepseek_daily_token_limit,
                monthly_limit=self.config.deepseek_monthly_token_limit,
                user_id=user_id,
                user_daily_req_limit=self.config.deepseek_user_daily_request_limit,
                user_daily_token_limit=self.config.deepseek_user_daily_token_limit,
            )
            if not ok:
                return None, reason

            context_snapshot = list(self.channel_context.get(channel_id, ()))
            result = await self.deepseek.generate_reply(
                prompt_text=prompt_text,
                context_messages=context_snapshot,
                mode=mode,
                max_tokens_override=max_tokens_override,
                system_prompt_override=system_prompt_override,
            )
            if result is None:
                return None, "DeepSeek API დროებით მიუწვდომელია."

            self.store.record_ai_usage(now=now, tokens_used=result.total_tokens, user_id=user_id)
            if not result.text:
                return None, "SKIP"
            self._append_channel_context(channel_id=channel_id, role="assistant", content=result.text)
            return result.text, None

    async def generate_thematic_gif(
        self,
        channel_id: int,
        prompt_text: str,
        now: Optional[datetime] = None,
        allow_none: bool = True,
        is_vip: bool = False,
        user_id: Optional[int] = None,
    ) -> tuple[Optional[str], Optional[str], Optional[str]]:
        """Generates a strictly AI-chosen thematic GIF URL.

        Returns (gif_url, ai_query, error_reason). Never falls back to random non-AI GIFs.
        """
        if not self.deepseek.is_configured:
            return None, None, "DEEPSEEK_API_KEY არ არის მითითებული."
        if not self.gif_client.is_configured:
            return None, None, "GIPHY_API_KEY (ან KLIPY_API_KEY) არ არის მითითებული .env-ში."

        now = now or datetime.now(self.tz)
        persona_hint = (
            "The user is a Go/Zig backend purist who hates CSS, JS, Python, React, and AI, "
            "got CAPTCHA-locked on LMArena, and sometimes forgets basic geometry."
            if is_vip
            else ""
        )

        async with self.ai_lock:
            ok, reason = self.store.can_use_ai(
                now=now,
                daily_limit=self.config.deepseek_daily_token_limit,
                monthly_limit=self.config.deepseek_monthly_token_limit,
                user_id=user_id,
                user_daily_req_limit=self.config.deepseek_user_daily_request_limit,
                user_daily_token_limit=self.config.deepseek_user_daily_token_limit,
            )
            if not ok:
                return None, None, reason

            context_snapshot = list(self.channel_context.get(channel_id, ()))
            result = await self.deepseek.generate_gif_query(
                prompt_text=prompt_text,
                context_messages=context_snapshot,
                allow_none=allow_none,
                persona_hint=persona_hint,
            )
            if result is None:
                return None, None, "DeepSeek API დროებით მიუწვდომელია."

            self.store.record_ai_usage(now=now, tokens_used=result.total_tokens, user_id=user_id)

        query = result.text.strip()
        if not query:
            return None, None, None

        gif_url = await self.gif_client.search_gif(query)
        if not gif_url:
            return None, query, f"GIF ვერ მოიძებნა ფრაზაზე `{query}`."
        return gif_url, query, None

    async def maybe_send_ai_gif(
        self,
        message: discord.Message,
        msg_chars: int,
        is_vip: bool = False,
        now: Optional[datetime] = None,
    ) -> Optional[str]:
        assert message.guild is not None
        if not (self.config.ai_gif_enabled and self.deepseek.is_configured and self.gif_client.is_configured):
            return None
        if msg_chars < 12:
            return None

        now = now or datetime.now(self.tz)
        guild_id = message.guild.id
        cooldown_mins = (
            max(1, self.config.ai_gif_cooldown_minutes // 2)
            if is_vip and self.config.ai_gif_cooldown_minutes > 0
            else self.config.ai_gif_cooldown_minutes
        )
        last_gif = self.last_ai_gif_at.get(guild_id)
        if last_gif is not None and (now - last_gif) < timedelta(minutes=cooldown_mins):
            return None

        chance = max(self.config.ai_gif_chance, 0.20) if is_vip else self.config.ai_gif_chance
        if random.random() >= chance:
            return None

        gif_url, query, _ = await self.generate_thematic_gif(
            channel_id=message.channel.id,
            prompt_text=self._format_message_for_ai(message),
            now=now,
            allow_none=True,
            is_vip=is_vip,
        )
        if not gif_url:
            return None

        self.last_ai_gif_at[guild_id] = now
        logger.info("🎬 [%s] AI GIF გაიგზავნა (query=%r)", message.guild.name, query)
        try:
            await message.reply(gif_url, mention_author=False)
        except discord.HTTPException as exc:
            logger.warning("AI GIF-ის გაგზავნა ვერ მოხერხდა: %s", exc)
            return None
        return gif_url

    async def handle_direct_ai_reply(
        self,
        message: discord.Message,
        prompt_text: str,
        now: Optional[datetime] = None,
    ) -> bool:
        now = now or datetime.now(self.tz)
        if contains_self_harm_signal(prompt_text) or contains_self_harm_signal(message.content):
            try:
                await message.reply(SELF_HARM_SUPPORT_MESSAGE, mention_author=False)
            except discord.HTTPException:
                pass
            return True

        if not self.deepseek.is_configured:
            fallback = self.picker.pick("keyword_bot_fallback", KEYWORD_TRIGGERS[0][1])
            try:
                await message.reply(fallback, mention_author=False)
            except discord.HTTPException:
                pass
            return True

        last_user = self.last_ai_user_at.get(message.author.id)
        user_cd = timedelta(seconds=self.config.deepseek_user_cooldown_seconds)
        if last_user is not None and (now - last_user) < user_cd:
            return True

        self.last_ai_user_at[message.author.id] = now
        final_prompt = (
            self._format_message_for_ai(message, override_text=prompt_text)
            if prompt_text
            else f"{message.author.display_name}-მ უბრალოდ დაგთაგა და არაფერი მოგწერა."
        )

        sys_prompt = VIP_ANTI_PURIST_SYSTEM_PROMPT if self.is_vip_target(message.author.id) else None
        watermark = self.vip_watermark(message.author.id)

        reply_text: Optional[str] = None
        err_reason: Optional[str] = None
        try:
            async with message.channel.typing():
                reply_text, err_reason = await self.generate_ai_reply(
                    channel_id=message.channel.id,
                    prompt_text=final_prompt,
                    mode="chat",
                    now=now,
                    system_prompt_override=sys_prompt,
                    user_id=message.author.id,
                )
        except (TypeError, AttributeError, discord.HTTPException):
            reply_text, err_reason = await self.generate_ai_reply(
                channel_id=message.channel.id,
                prompt_text=final_prompt,
                mode="chat",
                now=now,
                system_prompt_override=sys_prompt,
                user_id=message.author.id,
            )

        if reply_text is not None:
            try:
                await message.reply(
                    reply_text + watermark,
                    mention_author=False,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            except discord.HTTPException as exc:
                logger.warning("DeepSeek პასუხის გაგზავნა ვერ მოხერხდა: %s", exc)
            return True

        if err_reason and "ლიმიტი ამოიწურა" in err_reason:
            try:
                await message.reply(f"🔋 {err_reason}", mention_author=False)
            except discord.HTTPException:
                pass
        else:
            fallback = self.picker.pick("keyword_bot_fallback", KEYWORD_TRIGGERS[0][1])
            try:
                await message.reply(fallback, mention_author=False)
            except discord.HTTPException:
                pass
        return True

    def _select_random_reply(self, content: str, msg_chars: int, now: datetime) -> Optional[str]:
        cleaned = _strip_discord_noise(content).strip()
        if not cleaned:
            return None

        # 1. Keyword triggers
        for idx, (pattern, replies) in enumerate(KEYWORD_TRIGGERS):
            if pattern.search(cleaned):
                if random.random() < self.config.random_keyword_chance:
                    return self.picker.pick(f"keyword_{idx}", replies)
                break

        # 2. Long essay roast
        if msg_chars >= self.config.random_essay_min_chars:
            if random.random() < self.config.random_essay_chance:
                return self.picker.pick("essay", ESSAY_ROAST_REPLIES)

        # 3. Late-night roast (03:00 - 05:59 local time)
        if 3 <= now.hour < 6:
            if random.random() < self.config.random_late_night_chance:
                return self.picker.pick("late_night", LATE_NIGHT_REPLIES)

        # 4. General absurdist / fact-check / roast reply (skip 1-2 word names/greetings!)
        word_count = len(cleaned.split())
        if msg_chars >= 20 and word_count >= 3 and random.random() < self.config.random_reply_chance:
            return self.picker.pick("general_roast", GENERAL_ROAST_REPLIES)

        return None

    async def maybe_handle_random_reply_and_reaction(
        self,
        message: discord.Message,
        msg_chars: int,
        triggered_six_seven: bool,
        now: Optional[datetime] = None,
    ) -> Optional[str]:
        assert message.guild is not None
        now = now or datetime.now(self.tz)
        guild_id = message.guild.id

        # Silent random emoji reaction (independent of text reply cooldown)
        if not triggered_six_seven and msg_chars > 0:
            last_react = self.last_random_reaction_at.get(guild_id)
            react_cd = timedelta(minutes=self.config.random_reaction_cooldown_minutes)
            if (last_react is None or (now - last_react) >= react_cd) and (
                random.random() < self.config.random_reaction_chance
            ):
                emoji = self.picker.pick("reaction", RANDOM_REACTION_EMOJIS)
                try:
                    await message.add_reaction(emoji)
                    self.last_random_reaction_at[guild_id] = now
                except discord.HTTPException:
                    pass

        # Skip text reply if 6-7 already replied to avoid double-replying
        if triggered_six_seven:
            return None

        last_reply = self.last_random_reply_at.get(guild_id)
        reply_cd = timedelta(minutes=self.config.random_reply_cooldown_minutes)
        if last_reply is not None and (now - last_reply) < reply_cd:
            return None

        reply_text = self._select_random_reply(message.content, msg_chars, now)
        if reply_text is None:
            return None

        # Blend AI-generated contextual roasts with static templates (only on 3+ word messages)
        cleaned_words = len(_strip_discord_noise(message.content).strip().split())
        if (
            self.deepseek.is_configured
            and cleaned_words >= 3
            and msg_chars >= 20
            and random.random() < self.config.deepseek_random_reply_ratio
        ):
            ai_text, ai_err = await self.generate_ai_reply(
                channel_id=message.channel.id,
                prompt_text=self._format_message_for_ai(message),
                mode="roast",
                now=now,
                max_tokens_override=90,
            )
            if ai_err == "SKIP":
                return None
            if ai_text is not None:
                reply_text = ai_text

        self.last_random_reply_at[guild_id] = now
        try:
            await message.reply(
                reply_text,
                mention_author=False,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException as exc:
            logger.warning("Random პასუხის გაგზავნა ვერ მოხერხდა: %s", exc)
            return None
        return reply_text

    def _pick_random_active_user_id(self, guild_id: int) -> Optional[int]:
        pool: set[int] = set(self.known_active_users.get(guild_id, set()))
        pool.update(self.store.daily.get(guild_id, {}).keys())
        pool.update(self.store.six_seven_total.get(guild_id, {}).keys())
        pool.update(self.store.wins.get(guild_id, {}).keys())
        pool.difference_update(self.config.ignore_user_ids)
        if self.user is not None:
            pool.discard(self.user.id)
        if not pool:
            return None
        return random.choice(sorted(pool))

    def _resolve_guild_channel(self, guild: discord.Guild) -> Optional[discord.TextChannel | discord.Thread]:
        for cid in (self.config.announce_channel_id, self.store.last_channel.get(guild.id)):
            if cid is None:
                continue
            ch = guild.get_channel_or_thread(cid)
            if isinstance(ch, (discord.TextChannel, discord.Thread)):
                return ch
        if guild.system_channel is not None:
            return guild.system_channel
        return None

    def _build_spontaneous_message(
        self,
        guild_id: int,
        category: Optional[str] = None,
    ) -> tuple[str, discord.AllowedMentions]:
        if category is None:
            roll = random.random()
            if roll < 0.45:
                category = "horoscope"
            elif roll < 0.85:
                category = "debate"
            else:
                category = "panic"

        if category == "horoscope":
            uid = self._pick_random_active_user_id(guild_id)
            if uid is not None:
                text = self.picker.pick("horoscope", HOROSCOPE_VIBE_MESSAGES).format(mention=f"<@{uid}>")
                return text, discord.AllowedMentions(users=[discord.Object(id=uid)])
            category = "debate"

        if category == "panic":
            return self.picker.pick("panic", FAKE_SYSTEM_PANIC_MESSAGES), discord.AllowedMentions.none()

        if category == "dead":
            return self.picker.pick("dead_chat", DEAD_CHAT_MESSAGES), discord.AllowedMentions.none()

        return self.picker.pick("debate", DAILY_DEBATE_QUESTIONS), discord.AllowedMentions.none()

    def _ensure_daily_spontaneous_schedule(self, guild_id: int, now: datetime) -> list[datetime]:
        today_key = now.strftime("%Y-%m-%d")
        existing = self._daily_spontaneous_schedule.get(guild_id)
        if existing is not None and existing[0] == today_key:
            return existing[1]

        tz = now.tzinfo
        d = now.date()
        targets: list[datetime] = []

        # Slot 1: afternoon (12:00 - 17:30)
        slot1_min = random.randint(12 * 60, 17 * 60 + 30)
        slot1 = datetime(d.year, d.month, d.day, slot1_min // 60, slot1_min % 60, tzinfo=tz)
        if slot1 > now:
            targets.append(slot1)

        # Slot 2 (60% chance): evening (18:30 - 22:45)
        if random.random() < 0.60:
            slot2_min = random.randint(18 * 60 + 30, 22 * 60 + 45)
            slot2 = datetime(d.year, d.month, d.day, slot2_min // 60, slot2_min % 60, tzinfo=tz)
            if slot2 > now:
                targets.append(slot2)

        targets.sort()
        self._daily_spontaneous_schedule[guild_id] = (today_key, targets)
        return targets

    async def run_spontaneous_tick(self, now: Optional[datetime] = None) -> list[tuple[int, str]]:
        """Runs one check for dead-chat revives and scheduled daytime spontaneous messages."""
        if not self.config.random_features_enabled:
            return []

        now = now or datetime.now(self.tz)
        # Quiet hours guard: never send spontaneous messages between 23:00 and 10:59
        if not (11 <= now.hour < 23):
            return []

        sent: list[tuple[int, str]] = []

        for guild in self.guilds:
            guild_id = guild.id
            channel = self._resolve_guild_channel(guild)
            if channel is None:
                continue

            # 1. Dead-chat revive check
            last_human = self.last_human_message_at.get(guild_id)
            if (
                last_human is not None
                and not self.dead_chat_revived.get(guild_id, False)
                and (now - last_human) >= timedelta(hours=self.config.dead_chat_hours)
            ):
                text, mentions = self._build_spontaneous_message(guild_id, category="dead")
                try:
                    await channel.send(text, allowed_mentions=mentions)
                    self.dead_chat_revived[guild_id] = True
                    self.last_spontaneous_at[guild_id] = now
                    sent.append((guild_id, "dead"))
                    logger.info("🏜️ [%s] Dead-chat revive გაიგზავნა.", guild.name)
                except discord.HTTPException as exc:
                    logger.warning("[%s] Dead-chat revive ვერ გაიგზავნა: %s", guild.name, exc)
                continue

            # 2. Scheduled daily spontaneous event (horoscope / debate / rare fake panic)
            if not self.config.spontaneous_daily_enabled:
                continue

            targets = self._ensure_daily_spontaneous_schedule(guild_id, now)
            if not targets or now < targets[0]:
                continue

            # Pop all due targets (send at most one)
            while targets and targets[0] <= now:
                targets.pop(0)

            last_spont = self.last_spontaneous_at.get(guild_id)
            if last_spont is not None and (now - last_spont) < timedelta(hours=2):
                continue

            text, mentions = self._build_spontaneous_message(guild_id)
            try:
                await channel.send(text, allowed_mentions=mentions)
                self.last_spontaneous_at[guild_id] = now
                sent.append((guild_id, "spontaneous"))
                logger.info("🎲 [%s] სპონტანური მესიჯი გაიგზავნა.", guild.name)
            except discord.HTTPException as exc:
                logger.warning("[%s] სპონტანური მესიჯი ვერ გაიგზავნა: %s", guild.name, exc)

        return sent

    async def _spontaneous_worker(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            await asyncio.sleep(600)  # Check every 10 minutes
            if self.is_closed():
                break
            try:
                await self.run_spontaneous_tick()
            except Exception:
                logger.exception("შეცდომა სპონტანური მესიჯის შემოწმებისას")

    async def _daily_announce_worker(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            now = datetime.now(self.tz)
            target = next_daily_run(now, self.config.announce_hour, self.config.announce_minute)
            sleep_seconds = max(1.0, target.timestamp() - now.timestamp())
            logger.info(
                "⏰ შემდეგი Top Yapper გამოცხადება: %s (%s-ში)",
                target.strftime("%Y-%m-%d %H:%M %Z"),
                format_time_until(now, target),
            )
            await asyncio.sleep(sleep_seconds)

            # Guard against waking a few milliseconds before target time
            while not self.is_closed() and datetime.now(self.tz).timestamp() < target.timestamp():
                await asyncio.sleep(0.5)

            if self.is_closed():
                break

            try:
                await self.announce_daily_top_yappers()
            except Exception:
                logger.exception("შეცდომა ყოველდღიური Top Yapper-ის გამოცხადებისას")

    async def is_admin_or_owner_id(self, guild: discord.Guild, user_id: int) -> bool:
        if user_id == guild.owner_id:
            return True
        member = guild.get_member(user_id)
        if member is None:
            try:
                member = await guild.fetch_member(user_id)
            except (discord.NotFound, discord.HTTPException):
                return False
        return member.guild_permissions.administrator

    def _resolve_announce_channel(
        self,
        guild: discord.Guild,
        winner_stats: UserYapStats,
    ) -> Optional[discord.TextChannel | discord.Thread]:
        candidate_ids = [
            self.config.announce_channel_id,
            self.store.last_channel.get(guild.id),
            winner_stats.last_channel_id,
        ]
        for cid in candidate_ids:
            if cid is None:
                continue
            ch = guild.get_channel_or_thread(cid)
            if isinstance(ch, (discord.TextChannel, discord.Thread)):
                return ch
        if guild.system_channel is not None:
            return guild.system_channel
        return None

    async def announce_daily_top_yappers(self, guild_filter_id: Optional[int] = None) -> Optional[str]:
        now = datetime.now(self.tz)
        date_label = current_round_date_label(now, self.config.announce_hour, self.config.announce_minute)

        if guild_filter_id is not None:
            yap_data, six_seven_data = self.store.pop_guild_daily(guild_filter_id)
            snapshot = {guild_filter_id: yap_data}
            six_seven_snapshot = {guild_filter_id: six_seven_data}
        else:
            snapshot, six_seven_snapshot = self.store.pop_all_daily()

        last_summary: Optional[str] = None
        guilds_archive: dict[str, dict] = {}
        all_guild_ids = set(snapshot.keys()) | set(six_seven_snapshot.keys())

        for guild_id in all_guild_ids:
            users_map = snapshot.get(guild_id, {})
            daily_67 = six_seven_snapshot.get(guild_id, {})
            if not users_map and not daily_67:
                continue

            guild = self.get_guild(guild_id)
            guild_name = guild.name if guild is not None else str(guild_id)

            raw_ranked = sorted(
                (
                    (uid, stats)
                    for uid, stats in users_map.items()
                    if stats.chars >= self.config.yap_min_chars
                    and uid not in self.config.ignore_user_ids
                ),
                key=lambda item: (item[1].chars, item[1].longest_message),
                reverse=True,
            )

            ranked: list[tuple[int, UserYapStats]] = []
            for uid, stats in raw_ranked:
                if guild is not None and await self.is_admin_or_owner_id(guild, uid):
                    logger.info("[%s] გამოტოვებულია Admin/Owner Top Yapper-დან: ID=%s", guild.name, uid)
                    continue
                ranked.append((uid, stats))

            winner_id: Optional[int] = ranked[0][0] if ranked else None
            leaderboard_archive = []
            for rank_idx, (uid, stats) in enumerate(ranked, start=1):
                username = stats.username
                if not username and guild is not None:
                    member = guild.get_member(uid)
                    if member is not None:
                        username = member.display_name
                leaderboard_archive.append(
                    {
                        "rank": rank_idx,
                        "user_id": str(uid),
                        "username": username,
                        "chars": stats.chars,
                        "messages": stats.messages,
                        "longest_message": stats.longest_message,
                    }
                )

            guilds_archive[str(guild_id)] = {
                "guild_name": guild_name,
                "winner_user_id": str(winner_id) if winner_id is not None else None,
                "yap_leaderboard": leaderboard_archive,
                "six_seven": {
                    "total": sum(daily_67.values()),
                    "by_user": {str(uid): count for uid, count in sorted(daily_67.items(), key=lambda x: x[1], reverse=True)},
                },
            }

            if guild is None or not ranked:
                if guild is not None and not ranked:
                    logger.info("[%s] დღეს არავის ჰქონდა მინიმუმ %d სიმბოლო.", guild.name, self.config.yap_min_chars)
                continue

            winner_id, winner_stats = ranked[0]
            total_wins = self.store.increment_win(guild_id, winner_id)
            next_expiry = next_daily_run(now, self.config.announce_hour, self.config.announce_minute)
            self.store.grant_timeout_token(
                guild_id=guild_id,
                user_id=winner_id,
                date_label=date_label,
                expires_at=next_expiry,
            )

            logger.info(
                "🏆 [%s] დღის Top Yapper: ID=%s (%d სიმბოლო, %d მესიჯი, მაქს=%d, სულ მოგებები=%d)",
                guild.name,
                winner_id,
                winner_stats.chars,
                winner_stats.messages,
                winner_stats.longest_message,
                total_wins,
            )

            lines = [
                f"🏆🗣️ **დღის Top Yapper არის <@{winner_id}>!**",
                f"დღეს ყველაზე გრძელი ტექსტები დაწერა — ჯამში **{winner_stats.chars}** სიმბოლო "
                f"(**{winner_stats.messages}** მესიჯი, ყველაზე გრძელი: `{winner_stats.longest_message}` სიმბოლო).",
                f"👑 სულ მოგებული დღეები: **{total_wins}**",
                f"🔨 **პრიზი:** შემდეგ რაუნდამდე გაქვს **1 timeout** (მაქს. {MAX_PRIZE_TIMEOUT_MINUTES} წთ) ნებისმიერის წინააღმდეგ! "
                f"გამოყენება: `!timeout @მომხმარებელი [წუთები 1-{MAX_PRIZE_TIMEOUT_MINUTES}] [მიზეზი]`",
            ]

            if len(ranked) > 1:
                lines.append("")
                lines.append("📊 **დღის ტოპ 5:**")
                for idx, (uid, stats) in enumerate(ranked[:5], start=1):
                    prefix = MEDALS[idx - 1] if idx <= len(MEDALS) else f"{idx}."
                    lines.append(
                        f"{prefix} <@{uid}> — **{stats.chars}** სიმბოლო "
                        f"(მაქს. მესიჯი: `{stats.longest_message}`, მესიჯები: {stats.messages})"
                    )

            top_67_uid: Optional[int] = None
            top_67_count = 0
            sorted_67 = sorted(
                (
                    (uid, count)
                    for uid, count in daily_67.items()
                    if uid not in self.config.ignore_user_ids and count > 0
                ),
                key=lambda item: item[1],
                reverse=True,
            )
            daily_67_total = sum(count for _, count in sorted_67)
            for uid, count in sorted_67:
                if await self.is_admin_or_owner_id(guild, uid):
                    logger.info("[%s] გამოტოვებულია Admin/Owner 6-7 ფარიდან: ID=%s", guild.name, uid)
                    continue
                top_67_uid = uid
                top_67_count = count
                break

            if top_67_uid is not None:
                self.store.grant_six_seven_shield(
                    guild_id=guild_id,
                    user_id=top_67_uid,
                    date_label=date_label,
                    expires_at=next_expiry,
                )
                lines.append("")
                lines.append(
                    f"🤷‍♂️ **დღის 6-7 ლიდერი:** <@{top_67_uid}> (**{top_67_count}-ჯერ** | დღეს სულ: **{daily_67_total}-ჯერ**)"
                )
                lines.append(
                    "🛡️ **6-7 პრიზი:** შემდეგ რაუნდამდე გაქვს **1x Uno Reverse ფარი** — თუ Top Yapper-მა `!timeout` დაგადო, უკან მას დაუბრუნდება! 🔄"
                )

            lines.append("")
            lines.append("🔄 დღის ლიდერბორდი განულდა — ახალი რაუნდი დაიწყო!")

            last_summary = f"<@{winner_id}> ({winner_stats.chars} სიმბოლო)"

            channel = self._resolve_announce_channel(guild, winner_stats)
            if channel is None:
                logger.warning("[%s] გამოცხადების არხი ვერ მოიძებნა — მიუთითე ANNOUNCE_CHANNEL_ID .env-ში.", guild.name)
                continue

            # Ping only the winners (Top Yapper and 6-7 Leader), not the rest of the leaderboard
            ping_ids = {winner_id}
            if top_67_uid is not None:
                ping_ids.add(top_67_uid)
            allowed_mentions = discord.AllowedMentions(users=[discord.Object(id=uid) for uid in ping_ids])
            try:
                await channel.send("\n".join(lines), allowed_mentions=allowed_mentions)
            except discord.HTTPException as exc:
                logger.warning("[%s] Top Yapper-ის გამოცხადება ვერ გაიგზავნა: %s", guild.name, exc)

        self.store.save_daily_archive(
            date_label=date_label,
            archived_at=now.isoformat(timespec="seconds"),
            guilds_archive=guilds_archive,
        )

        return last_summary


def register_commands(bot: YapLeaderboardBot) -> None:
    @bot.command(name="yapboard")
    async def yapboard(ctx: commands.Context[YapLeaderboardBot]) -> None:
        if ctx.guild is None:
            return

        now = datetime.now(bot.tz)
        next_run = next_daily_run(now, bot.config.announce_hour, bot.config.announce_minute)
        remaining = format_time_until(now, next_run)

        guild_stats = bot.store.daily.get(ctx.guild.id, {})
        prize_lines: list[str] = []
        token = bot.store.timeout_tokens.get(ctx.guild.id)
        if token is not None and not token.is_expired(now):
            status_text = "გამოყენებულია ✅" if token.used else "აქტიურია 🔥"
            prize_lines.append(f"🔨 დღის timeout უფლება: <@{token.user_id}> ({status_text})")
        shield = bot.store.six_seven_shields.get(ctx.guild.id)
        if shield is not None and not shield.is_expired(now):
            shield_status = "გამოყენებულია ✅" if shield.used else "აქტიურია 🛡️"
            prize_lines.append(f"🔄 6-7 Uno Reverse ფარი: <@{shield.user_id}> ({shield_status})")
        token_line = ("\n" + "\n".join(prize_lines)) if prize_lines else ""

        sorted_stats = sorted(
            guild_stats.items(),
            key=lambda item: (item[1].chars, item[1].longest_message),
            reverse=True,
        )
        top: list[tuple[int, UserYapStats]] = []
        for uid, stats in sorted_stats:
            if uid in bot.config.ignore_user_ids:
                continue
            if await bot.is_admin_or_owner_id(ctx.guild, uid):
                continue
            top.append((uid, stats))
            if len(top) >= 10:
                break

        watermark = bot.vip_watermark(ctx.author.id)
        if not top:
            await ctx.send(
                f"🤫 დღეს ჯერჯერობით არავინ yap-ავს.\n"
                f"⏰ Top Yapper გამოვლინდება **{bot.config.announce_hour:02d}:{bot.config.announce_minute:02d}**-ზე ({remaining}-ში).{token_line}{watermark}",
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return

        lines = ["🗣️ **დღის Yap ლიდერბორდი (სიმბოლოების მიხედვით):**"]
        for idx, (uid, stats) in enumerate(top, start=1):
            prefix = MEDALS[idx - 1] if idx <= len(MEDALS) else f"{idx}."
            lines.append(
                f"{prefix} <@{uid}> — **{stats.chars}** სიმბოლო "
                f"(ყველაზე გრძელი მესიჯი: `{stats.longest_message}`, მესიჯები: {stats.messages})"
            )
        lines.append(
            f"\n⏰ Top Yapper გამოვლინდება **{bot.config.announce_hour:02d}:{bot.config.announce_minute:02d}**-ზე ({remaining}-ში).{token_line}{watermark}"
        )
        await ctx.send("\n".join(lines), allowed_mentions=discord.AllowedMentions.none())

    @bot.command(name="yapwins")
    async def yapwins(ctx: commands.Context[YapLeaderboardBot]) -> None:
        if ctx.guild is None:
            return

        watermark = bot.vip_watermark(ctx.author.id)
        guild_wins = bot.store.wins.get(ctx.guild.id, {})
        if not guild_wins:
            await ctx.send(f"👑 ჯერ არცერთი დღის Top Yapper არ გამოვლენილა.{watermark}")
            return

        top = sorted(guild_wins.items(), key=lambda item: item[1], reverse=True)[:10]
        lines = ["👑 **ყველა დროის Top Yapper ჩემპიონები:**"]
        for idx, (uid, count) in enumerate(top, start=1):
            prefix = MEDALS[idx - 1] if idx <= len(MEDALS) else f"{idx}."
            lines.append(f"{prefix} <@{uid}> — **{count}** მოგება")
        await ctx.send("\n".join(lines) + watermark, allowed_mentions=discord.AllowedMentions.none())

    @bot.command(name="67", aliases=["sixseven", "67board"])
    async def six_seven_board(ctx: commands.Context[YapLeaderboardBot]) -> None:
        if ctx.guild is None:
            return

        now = datetime.now(bot.tz)
        next_run = next_daily_run(now, bot.config.announce_hour, bot.config.announce_minute)
        remaining = format_time_until(now, next_run)

        daily_map = bot.store.six_seven_daily.get(ctx.guild.id, {})
        total_map = bot.store.six_seven_total.get(ctx.guild.id, {})

        shield = bot.store.six_seven_shields.get(ctx.guild.id)
        shield_line = ""
        if shield is not None and not shield.is_expired(now):
            shield_status = "გამოყენებულია ✅" if shield.used else "აქტიურია 🛡️"
            shield_line = f"\n🔄 6-7 Uno Reverse ფარი: <@{shield.user_id}> ({shield_status})"

        sorted_daily = sorted(daily_map.items(), key=lambda item: item[1], reverse=True)
        eligible: list[tuple[int, int]] = []
        for uid, count in sorted_daily:
            if uid in bot.config.ignore_user_ids or count <= 0:
                continue
            if await bot.is_admin_or_owner_id(ctx.guild, uid):
                continue
            eligible.append((uid, count))

        top = eligible[:10]
        guild_daily = sum(count for _, count in eligible)
        guild_total = sum(total_map.values())

        watermark = bot.vip_watermark(ctx.author.id)
        if not top:
            total_note = f" *(სულ ისტორიაში: {guild_total}-ჯერ — ნახე `!67all`)*" if guild_total > 0 else ""
            await ctx.send(
                f"🤷‍♂️ დღეს ჯერ არავის გამოუყენებია **6-7**.{total_note}\n"
                f"⏰ დღის 6-7 ლიდერი გამოვლინდება **{bot.config.announce_hour:02d}:{bot.config.announce_minute:02d}**-ზე ({remaining}-ში).{shield_line}{watermark}",
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return

        lines = [
            f"🤷‍♂️ **დღის 6-7 ლიდერბორდი** (დღეს: **{guild_daily}-ჯერ** | სულ ისტორიაში: **{guild_total}-ჯერ**):"
        ]
        for idx, (uid, count) in enumerate(top, start=1):
            prefix = MEDALS[idx - 1] if idx <= len(MEDALS) else f"{idx}."
            user_all = total_map.get(uid, count)
            lines.append(f"{prefix} <@{uid}> — **{count}-ჯერ** *(სულ: {user_all})*")
        lines.append(
            f"\n⏰ დღის 6-7 ლიდერი გამოვლინდება **{bot.config.announce_hour:02d}:{bot.config.announce_minute:02d}**-ზე ({remaining}-ში).{shield_line}{watermark}"
        )
        await ctx.send("\n".join(lines), allowed_mentions=discord.AllowedMentions.none())

    @bot.command(name="67all")
    async def six_seven_all(ctx: commands.Context[YapLeaderboardBot]) -> None:
        if ctx.guild is None:
            return

        watermark = bot.vip_watermark(ctx.author.id)
        total_map = bot.store.six_seven_total.get(ctx.guild.id, {})
        if not total_map:
            await ctx.send(f"🤷‍♂️ ჯერ არავის გამოუყენებია **6-7** ამ სერვერზე.{watermark}")
            return

        guild_total = sum(total_map.values())
        top = sorted(total_map.items(), key=lambda item: item[1], reverse=True)[:10]
        lines = [f"🏆 **6-7 ყველა დროის სტატისტიკა** (სულ სერვერზე: **{guild_total}-ჯერ**):"]
        for idx, (uid, count) in enumerate(top, start=1):
            prefix = MEDALS[idx - 1] if idx <= len(MEDALS) else f"{idx}."
            lines.append(f"{prefix} <@{uid}> — **{count}-ჯერ**")
        await ctx.send("\n".join(lines) + watermark, allowed_mentions=discord.AllowedMentions.none())

    @bot.command(name="timeout", aliases=["to"])
    async def prize_timeout(
        ctx: commands.Context[YapLeaderboardBot],
        member: discord.Member,
        *,
        args: str = "",
    ) -> None:
        if ctx.guild is None:
            return

        async with bot.timeout_lock:
            now = datetime.now(bot.tz)
            token = bot.store.timeout_tokens.get(ctx.guild.id)

            if token is None or token.is_expired(now):
                await ctx.send("❌ ამჟამად არავის აქვს აქტიური Top Yapper-ის timeout უფლება.")
                return

            if token.user_id != ctx.author.id:
                if token.used:
                    await ctx.send(
                        f"🚫 ეს უფლება წინა დღის Top Yapper-ს (<@{token.user_id}>) ჰქონდა და უკვე გამოყენებულია.",
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                else:
                    await ctx.send(
                        f"🚫 timeout-ის უფლება ახლა მხოლოდ Top Yapper-ს (<@{token.user_id}>) აქვს!",
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                return

            if token.used:
                await ctx.send("❌ შენი 1 timeout უკვე გამოყენებული გაქვს — დაელოდე შემდეგ გამარჯვებას!")
                return

            minutes, reason = parse_timeout_args(args)
            if minutes < 1 or minutes > MAX_PRIZE_TIMEOUT_MINUTES:
                await ctx.send(
                    f"⚠️ ხანგრძლივობა უნდა იყოს **1-დან {MAX_PRIZE_TIMEOUT_MINUTES} წუთამდე** "
                    f"(შენი timeout უფლება არ დახარჯულა)."
                )
                return

            if member.bot:
                await ctx.send("🤖 ბოტზე timeout-ს ვერ დაადებ (უფლება არ დახარჯულა).")
                return

            if member.id == ctx.author.id:
                await ctx.send("😅 საკუთარ თავზე timeout რად გინდა? (უფლება არ დახარჯულა).")
                return

            if member.is_timed_out():
                await ctx.send(f"ℹ️ {member.mention} უკვე timeout-ზეა (უფლება არ დახარჯულა).", allowed_mentions=discord.AllowedMentions.none())
                return

            # Check if target holds an active 6-7 Uno Reverse Shield!
            shield = bot.store.six_seven_shields.get(ctx.guild.id)
            if (
                shield is not None
                and not shield.is_expired(now)
                and not shield.used
                and shield.user_id == member.id
            ):
                bot.store.mark_six_seven_shield_used(ctx.guild.id)
                bot.store.mark_timeout_token_used(ctx.guild.id)

                reflected = False
                reflect_err = ""
                if isinstance(ctx.author, discord.Member):
                    can_reflect, reflect_err = can_timeout_member(ctx.guild, ctx.author)
                    if can_reflect:
                        try:
                            await ctx.author.timeout(
                                timedelta(minutes=minutes),
                                reason=f"6-7 Uno Reverse Shield ({member})",
                            )
                            reflected = True
                        except discord.Forbidden:
                            reflect_err = "Discord-მა დაბლოკა timeout (როლების იერარქია/უფლება)."
                        except discord.HTTPException as exc:
                            logger.error("HTTP შეცდომა Uno Reverse timeout-ის დროს: %s", exc)
                            reflect_err = "Discord API შეცდომა."

                logger.info(
                    "🔄 [%s] 6-7 Uno Reverse! %s-ს ფარმა აისხლიტა %s-ს %d წთ timeout (reflected=%s)",
                    ctx.guild.name,
                    member,
                    ctx.author,
                    minutes,
                    reflected,
                )
                if reflected:
                    await ctx.send(
                        f"🔄🛡️ **6-7 UNO REVERSE!**\n"
                        f"{ctx.author.mention}-მ სცადა {member.mention}-ზე timeout-ის დადება, მაგრამ **6-7 ფარმა** აისხლიტა!\n"
                        f"🔨 **{minutes} წუთიანი timeout** უკან დაუბრუნდა {ctx.author.mention}-ს! 😂🔇"
                    )
                else:
                    await ctx.send(
                        f"🔄🛡️ **6-7 UNO REVERSE!**\n"
                        f"{member.mention}-ს **6-7 ფარმა** დაბლოკა {ctx.author.mention}-ს timeout!\n"
                        f"*(უკან დაგიბრუნებდი {minutes} წუთით, მაგრამ {reflect_err} — სამაგიეროდ შენი timeout უფლება მაინც დაიწვა 😂)*"
                    )
                return

            ok, err_reason = can_timeout_member(ctx.guild, member)
            if not ok:
                await ctx.send(
                    f"❌ {member.mention}-ზე timeout ვერ დაიდება: {err_reason}\n"
                    f"*(შენი timeout უფლება არ დახარჯულა — შეგიძლია სხვაზე გამოიყენო.)*",
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                return

            audit_reason = (
                f"Top Yapper ({ctx.author}) prize timeout: {reason}"
                if reason
                else f"Top Yapper ({ctx.author}) prize timeout"
            )
            try:
                await member.timeout(timedelta(minutes=minutes), reason=audit_reason)
            except discord.Forbidden:
                await ctx.send(
                    "❌ Discord-მა დაბლოკა timeout — გადაამოწმე ბოტის უფლება და როლის პოზიცია (უფლება არ დახარჯულა)."
                )
                return
            except discord.HTTPException as exc:
                logger.error("HTTP შეცდომა !timeout-ის დროს: %s", exc)
                await ctx.send("❌ Discord API შეცდომა — სცადე თავიდან (უფლება არ დახარჯულა).")
                return

            bot.store.mark_timeout_token_used(ctx.guild.id)
            logger.info(
                "🔨 [%s] Top Yapper %s-მ timeout დაადო %s-ს (%d წთ, მიზეზი=%r)",
                ctx.guild.name,
                ctx.author,
                member,
                minutes,
                reason,
            )

            reason_line = f"\n💬 მიზეზი: *{reason}*" if reason else ""
            await ctx.send(
                f"🔨👑 **Top Yapper-ის ძალა ამოქმედდა!**\n"
                f"{ctx.author.mention}-მ {member.mention}-ს დაადო **{minutes} წუთიანი timeout** 🔇{reason_line}"
            )

    @bot.command(name="ask")
    async def ask_ai(ctx: commands.Context[YapLeaderboardBot], *, question: str = "") -> None:
        if ctx.guild is None:
            return
        if not question.strip():
            await ctx.send("ℹ️ გამოყენება: `!ask შენი კითხვა` *(ან უბრალოდ დამთაგე `@`)*")
            return
        await bot.handle_direct_ai_reply(ctx.message, question.strip())

    @bot.command(name="gif")
    async def send_ai_gif(ctx: commands.Context[YapLeaderboardBot], *, topic: str = "") -> None:
        if ctx.guild is None:
            return
        if contains_self_harm_signal(topic):
            await ctx.send(SELF_HARM_SUPPORT_MESSAGE)
            return
        now = datetime.now(bot.tz)
        last_user = bot.last_ai_user_at.get(ctx.author.id)
        user_cd = timedelta(seconds=bot.config.deepseek_user_cooldown_seconds)
        if last_user is not None and (now - last_user) < user_cd:
            return
        bot.last_ai_user_at[ctx.author.id] = now

        prompt_text = (
            f"{ctx.author.display_name} wants a reaction GIF for: {topic.strip()}"
            if topic.strip()
            else f"{ctx.author.display_name} wants a funny reaction GIF matching the recent chat conversation."
        )
        gif_url, _, err = await bot.generate_thematic_gif(
            channel_id=ctx.channel.id,
            prompt_text=prompt_text,
            now=now,
            allow_none=False,
            is_vip=bot.is_vip_target(ctx.author.id),
            user_id=ctx.author.id,
        )
        if gif_url:
            await ctx.send(gif_url)
        elif err:
            await ctx.send(f"❌ {err}")
        else:
            await ctx.send("🤷‍♂️ ამ თემაზე შესაბამისი GIF ვერ შეირჩა.")

    @bot.command(name="aiusage", aliases=["aistats", "aitokens", "aiusers"])
    async def ai_usage(ctx: commands.Context[YapLeaderboardBot]) -> None:
        now = datetime.now(bot.tz)
        if bot.store.ai_usage.rollover(now):
            bot.store.save()
        u = bot.store.ai_usage
        status = f"ჩართულია ✅ (`{bot.config.deepseek_model}` | GIF: `{bot.config.deepseek_gif_model}`)" if bot.deepseek.is_configured else "გამორთულია ❌ (`DEEPSEEK_API_KEY` ცარიელია)"
        gif_status = (
            f"ჩართულია ✅ (`{bot.gif_client.provider_name}`)"
            if (bot.config.ai_gif_enabled and bot.deepseek.is_configured and bot.gif_client.is_configured)
            else "გამორთულია ❌ (საჭიროა `DEEPSEEK_API_KEY` + `GIPHY_API_KEY` ან `KLIPY_API_KEY`)"
        )
        daily_lim = f"{bot.config.deepseek_daily_token_limit:,}" if bot.config.deepseek_daily_token_limit > 0 else "ულიმიტო"
        monthly_lim = f"{bot.config.deepseek_monthly_token_limit:,}" if bot.config.deepseek_monthly_token_limit > 0 else "ულიმიტო"
        uid_key = str(ctx.author.id)
        u_reqs = u.user_day_requests.get(uid_key, 0)
        u_toks = u.user_day_tokens.get(uid_key, 0)
        u_req_lim = f"{bot.config.deepseek_user_daily_request_limit}" if bot.config.deepseek_user_daily_request_limit > 0 else "∞"
        u_tok_lim = f"{bot.config.deepseek_user_daily_token_limit:,}" if bot.config.deepseek_user_daily_token_limit > 0 else "∞"
        watermark = bot.vip_watermark(ctx.author.id)

        lines = [
            f"🤖 **DeepSeek AI სტატუსი:** {status}",
            f"🎬 **AI GIF-ები:** {gif_status}",
            f"📅 **სერვერი დღეს ({u.day}):** `{u.day_tokens:,}` / `{daily_lim}` ტოკენი ({u.day_requests} მოთხოვნა)",
            f"👤 **შენ დღეს:** `{u_reqs}` / `{u_req_lim}` მოთხოვნა | `{u_toks:,}` / `{u_tok_lim}` ტოკენი",
            f"🗓️ **თვეში ({u.month}):** `{u.month_tokens:,}` / `{monthly_lim}` ტოკენი ({u.month_requests} მოთხოვნა)",
            f"🔒 **მაქს. პასუხი:** `{bot.config.deepseek_max_output_tokens}` ტოკენი | **სულ ისტორიაში:** `{u.total_tokens:,}` ტოკენი",
        ]

        if u.user_day_requests:
            ranked_users = sorted(
                u.user_day_requests.items(),
                key=lambda item: (item[1], u.user_day_tokens.get(item[0], 0)),
                reverse=True,
            )[:10]
            lines.append("")
            lines.append("👥 **დღეს თითო იუზერზე (პირდაპირი AI მოთხოვნები):**")
            for idx, (uid_str, req_count) in enumerate(ranked_users, start=1):
                tok_count = u.user_day_tokens.get(uid_str, 0)
                lines.append(
                    f"{idx}. <@{uid_str}> — **{req_count}** / `{u_req_lim}` მოთხოვნა (`{tok_count:,}` ტოკენი)"
                )

        await ctx.send("\n".join(lines) + watermark, allowed_mentions=discord.AllowedMentions.none())

    @bot.command(name="incident")
    async def log_incident(ctx: commands.Context[YapLeaderboardBot], *, summary: str = "") -> None:
        if ctx.guild is None:
            return
        if not summary.strip():
            await ctx.send("ℹ️ გამოყენება: `!incident <რა დაემართა>` (მაგ. `!incident კვადრატის ფართობი ვერ დათვალა`)")
            return
        now = datetime.now(bot.tz)
        date_str = now.strftime("%Y-%m-%d")
        entry = bot.store.add_vip_incident(
            guild_id=ctx.guild.id,
            summary=summary.strip(),
            reported_by=ctx.author.display_name,
            date_str=date_str,
        )
        report = format_incident_report(
            incident_id=int(entry["id"]),
            summary=str(entry["summary"]),
            reported_by=str(entry["reported_by"]),
            date_str=date_str,
        )
        await ctx.send(report + bot.vip_watermark(ctx.author.id), allowed_mentions=discord.AllowedMentions.none())

    @bot.command(name="incidents")
    async def list_incidents(ctx: commands.Context[YapLeaderboardBot]) -> None:
        if ctx.guild is None:
            return
        incidents = bot.store.vip_incidents.get(ctx.guild.id, [])
        catch_count = bot.store.vip_catchphrase_count.get(ctx.guild.id, 0)
        watermark = bot.vip_watermark(ctx.author.id)
        if not incidents and catch_count == 0:
            await ctx.send(f"📋 ჯერ არცერთი Post-Mortem ინციდენტი არ დაფიქსირებულა.{watermark}")
            return

        lines = [
            f"📋 **Post-Mortem ინციდენტების არქივი** (სულ: **{len(incidents)}** | *„ვის არ მოსვლია“*: **{catch_count}-ჯერ**):"
        ]
        for item in incidents[-10:]:
            lines.append(f"`#{item['id']}` [{item['date']}] **{item['summary']}** *(ჩაწერა: {item['reported_by']})*")
        await ctx.send("\n".join(lines) + watermark, allowed_mentions=discord.AllowedMentions.none())

    @bot.command(name="viptest")
    @commands.has_permissions(administrator=True)
    async def vip_test(ctx: commands.Context[YapLeaderboardBot], mode: str = "") -> None:
        if ctx.guild is None:
            return
        target_id = bot.config.vip_target_user_id or ctx.author.id
        m = mode.strip().lower()
        if m == "captcha":
            await bot.launch_vip_captcha(
                channel=ctx.channel,
                guild_id=ctx.guild.id,
                channel_id=ctx.channel.id,
                target_user_id=target_id,
            )
        elif m == "crash":
            await ctx.send(bot.picker.pick("vip_crash_log", VIP_CRASH_LOGS))
        elif m == "detector":
            pct = round(random.uniform(89.3, 99.8), 1)
            await ctx.send(
                bot.picker.pick("vip_ai_detector", VIP_AI_DETECTOR_TEMPLATES).format(
                    pct=pct,
                    human_pct=round(100.0 - pct, 1),
                )
            )
        elif m == "entrance":
            await ctx.send(
                bot.picker.pick("vip_entrance", VIP_ENTRANCE_ALERTS).format(mention=f"<@{target_id}>"),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        elif m == "tech":
            _, replies = random.choice(VIP_TECH_TRIGGERS)
            await ctx.send(random.choice(replies))
        elif m == "watermark":
            await ctx.send(bot.picker.pick("vip_watermark", VIP_COMMAND_WATERMARKS))
        elif m == "ai":
            text, err = await bot.generate_ai_reply(
                channel_id=ctx.channel.id,
                prompt_text="Go და Zig ჯობია ყველაფერს, CSS და Python ნაგავია.",
                mode="roast",
                system_prompt_override=VIP_ANTI_PURIST_SYSTEM_PROMPT,
            )
            await ctx.send(text or f"❌ {err}", allowed_mentions=discord.AllowedMentions.none())
        else:
            await ctx.send(
                "ℹ️ კატეგორიები: `!viptest [captcha | crash | detector | entrance | tech | watermark | ai]`"
            )

    @bot.command(name="yapnow")
    @commands.has_permissions(administrator=True)
    async def yapnow(ctx: commands.Context[YapLeaderboardBot]) -> None:
        if ctx.guild is None:
            return
        result = await bot.announce_daily_top_yappers(guild_filter_id=ctx.guild.id)
        if result is None:
            await ctx.send("ℹ️ დღეს ჯერ არავინ იყო ლიდერბორდში.")

    @bot.command(name="yapreset")
    @commands.has_permissions(administrator=True)
    async def yapreset(ctx: commands.Context[YapLeaderboardBot]) -> None:
        if ctx.guild is None:
            return
        bot.store.pop_guild_daily(ctx.guild.id)
        await ctx.send("🔄 დღის ლიდერბორდი გასუფთავდა.")

    @bot.command(name="randomtest")
    @commands.has_permissions(administrator=True)
    async def randomtest(ctx: commands.Context[YapLeaderboardBot], category: str = "") -> None:
        if ctx.guild is None:
            return
        cat = category.strip().lower()
        if cat in {"roast", "general"}:
            await ctx.send(bot.picker.pick("general_roast", GENERAL_ROAST_REPLIES))
        elif cat == "essay":
            await ctx.send(bot.picker.pick("essay", ESSAY_ROAST_REPLIES))
        elif cat in {"night", "late"}:
            await ctx.send(bot.picker.pick("late_night", LATE_NIGHT_REPLIES))
        elif cat in {"swear", "gineba"}:
            await ctx.send(bot.picker.pick("keyword_swear", KEYWORD_TRIGGERS[-1][1]))
        elif cat in {"dead", "horoscope", "debate", "panic", ""}:
            text, mentions = bot._build_spontaneous_message(ctx.guild.id, category=cat or None)
            await ctx.send(text, allowed_mentions=mentions)
        else:
            await ctx.send(
                "ℹ️ კატეგორიები: `!randomtest [roast | essay | night | swear | dead | horoscope | debate | panic]`"
            )

    @bot.event
    async def on_command_error(ctx: commands.Context[YapLeaderboardBot], error: commands.CommandError) -> None:
        if isinstance(error, commands.CommandNotFound):
            return
        if isinstance(error, commands.MissingPermissions):
            await ctx.send("🚫 ამ ბრძანებისთვის Administrator უფლებაა საჭირო.")
            return
        if isinstance(error, commands.MissingRequiredArgument) and ctx.command and ctx.command.name == "timeout":
            await ctx.send(
                f"ℹ️ გამოყენება: `!timeout @მომხმარებელი [წუთები 1-{MAX_PRIZE_TIMEOUT_MINUTES}] [მიზეზი]`"
            )
            return
        if isinstance(error, commands.MemberNotFound):
            await ctx.send("❌ ეგეთი მომხმარებელი ვერ მოიძებნა — დათაგე `@`-ით (მაგ. `!timeout @user 10`).")
            return
        logger.error("ბრძანების შეცდომა (%s): %s", ctx.command, error)


def main() -> None:
    config = BotConfig.from_env()
    bot = YapLeaderboardBot(config)
    register_commands(bot)
    try:
        bot.run(config.token)
    except discord.PrivilegedIntentsRequired:
        logger.error(
            "Discord Developer Portal -> Bot-ში ჩართე 'Message Content Intent', "
            "რომ ბოტმა მესიჯების სიგრძე დაითვალოს!"
        )
        raise SystemExit(1)


if __name__ == "__main__":
    main()
