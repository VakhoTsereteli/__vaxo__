"""Persistent JSON store for Discord Bot v2.0 (Economy, Bets, Court, Quotes, Daily Recap)."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from deepseek_client import AIUsageState

logger = logging.getLogger("bot-v2")

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "v2_data.json"
HISTORY_DIR = BASE_DIR / "v2_history"

STARTING_BALANCE = 1_000
CURRENCY = "₾"

SHOP_ITEMS: dict[str, dict[str, Any]] = {
    "shield": {
        "name": "🛡️ ძარცვის ფარი",
        "price": 800,
        "description": "ერთჯერადად ბლოკავს `!rob`-ს და მძარცველს ჯარიმას უკან უბრუნებს.",
    },
    "lawyer": {
        "name": "👨‍💼 პირადი ადვოკატი",
        "price": 1_000,
        "description": "სასამართლოში წაგებისას ჯარიმას 50%-ით ამცირებს (ერთჯერადი).",
    },
    "nick": {
        "name": "🏷️ ნიკნეიმის შეცვლის ბილეთი",
        "price": 1_500,
        "description": "გამოყენება: `!setnick @user ახალი_სახელი` (არა-ადმინზე).",
    },
    "jail": {
        "name": "🔨 1-წუთიანი ციხის ბილეთი",
        "price": 2_500,
        "description": "გამოყენება: `!jail @user` — 1-წუთიანი timeout (არა-ადმინზე).",
    },
}


@dataclass
class UserProfile:
    balance: int = STARTING_BALANCE
    last_daily_date: str = ""
    daily_streak: int = 0
    last_work_at: str = ""
    last_rob_at: str = ""
    casino_wins: int = 0
    casino_losses: int = 0
    casino_net: int = 0
    court_guilty: int = 0
    court_not_guilty: int = 0
    items: dict[str, int] = field(default_factory=dict)


@dataclass
class PredictionMarket:
    id: int
    guild_id: int
    channel_id: int
    creator_id: int
    question: str
    created_at: str
    status: str = "open"  # open | resolved | cancelled
    winner: Optional[str] = None  # "yes" | "no"
    yes_bets: dict[str, int] = field(default_factory=dict)
    no_bets: dict[str, int] = field(default_factory=dict)

    @property
    def total_yes(self) -> int:
        return sum(self.yes_bets.values())

    @property
    def total_no(self) -> int:
        return sum(self.no_bets.values())

    @property
    def total_pool(self) -> int:
        return self.total_yes + self.total_no


@dataclass
class QuoteEntry:
    id: int
    author_id: int
    author_name: str
    text: str
    saved_by: str
    date: str
    message_url: str = ""


@dataclass
class CourtCase:
    id: int
    plaintiff_id: int
    defendant_id: int
    charge: str
    guilty_votes: int
    not_guilty_votes: int
    verdict: str  # "guilty" | "not_guilty"
    fine: int
    judge_comment: str
    date: str


@dataclass
class ScapegoatStats:
    total_blames: int = 0
    total_pardons: int = 0
    asm_tickets_created: int = 0
    asm_accepted: int = 0
    asm_refused: int = 0
    last_asm_reward_at: str = ""


@dataclass
class DailyRecapStats:
    messages_by_user: dict[str, int] = field(default_factory=dict)
    casino_rounds: int = 0
    biggest_win_user_id: Optional[int] = None
    biggest_win_amount: int = 0
    biggest_loss_user_id: Optional[int] = None
    biggest_loss_amount: int = 0
    court_cases: int = 0
    quotes_added: int = 0
    bets_resolved: int = 0
    scapegoat_blames: int = 0
    scapegoat_asm_tickets: int = 0


class V2Store:
    """Thread-safe/atomic JSON persistence for Bot v2.0."""

    def __init__(self, path: Path = DATA_FILE, history_dir: Path = HISTORY_DIR) -> None:
        self.path = path
        self.history_dir = history_dir
        self.users: dict[int, dict[int, UserProfile]] = {}
        self.predictions: dict[int, list[PredictionMarket]] = {}
        self.quotes: dict[int, list[QuoteEntry]] = {}
        self.cases: dict[int, list[CourtCase]] = {}
        self.daily: dict[int, DailyRecapStats] = {}
        self.scapegoat: dict[int, ScapegoatStats] = {}
        self.last_channel: dict[int, int] = {}
        self.ai_usage: AIUsageState = AIUsageState()
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.users = {
                int(gid): {
                    int(uid): UserProfile(
                        balance=int(u.get("balance", STARTING_BALANCE)),
                        last_daily_date=str(u.get("last_daily_date", "")),
                        daily_streak=int(u.get("daily_streak", 0)),
                        last_work_at=str(u.get("last_work_at", "")),
                        last_rob_at=str(u.get("last_rob_at", "")),
                        casino_wins=int(u.get("casino_wins", 0)),
                        casino_losses=int(u.get("casino_losses", 0)),
                        casino_net=int(u.get("casino_net", 0)),
                        court_guilty=int(u.get("court_guilty", 0)),
                        court_not_guilty=int(u.get("court_not_guilty", 0)),
                        items={str(k): int(v) for k, v in (u.get("items") or {}).items() if int(v) > 0},
                    )
                    for uid, u in umap.items()
                }
                for gid, umap in (raw.get("users") or {}).items()
            }
            self.predictions = {
                int(gid): [
                    PredictionMarket(
                        id=int(p["id"]),
                        guild_id=int(p.get("guild_id", gid)),
                        channel_id=int(p.get("channel_id", 0)),
                        creator_id=int(p["creator_id"]),
                        question=str(p["question"]),
                        created_at=str(p.get("created_at", "")),
                        status=str(p.get("status", "open")),
                        winner=p.get("winner"),
                        yes_bets={str(k): int(v) for k, v in (p.get("yes_bets") or {}).items()},
                        no_bets={str(k): int(v) for k, v in (p.get("no_bets") or {}).items()},
                    )
                    for p in plist
                ]
                for gid, plist in (raw.get("predictions") or {}).items()
            }
            self.quotes = {
                int(gid): [
                    QuoteEntry(
                        id=int(q["id"]),
                        author_id=int(q["author_id"]),
                        author_name=str(q.get("author_name", "")),
                        text=str(q["text"]),
                        saved_by=str(q.get("saved_by", "")),
                        date=str(q.get("date", "")),
                        message_url=str(q.get("message_url", "")),
                    )
                    for q in qlist
                ]
                for gid, qlist in (raw.get("quotes") or {}).items()
            }
            self.cases = {
                int(gid): [
                    CourtCase(
                        id=int(c["id"]),
                        plaintiff_id=int(c["plaintiff_id"]),
                        defendant_id=int(c["defendant_id"]),
                        charge=str(c["charge"]),
                        guilty_votes=int(c.get("guilty_votes", 0)),
                        not_guilty_votes=int(c.get("not_guilty_votes", 0)),
                        verdict=str(c.get("verdict", "not_guilty")),
                        fine=int(c.get("fine", 0)),
                        judge_comment=str(c.get("judge_comment", "")),
                        date=str(c.get("date", "")),
                    )
                    for c in clist
                ]
                for gid, clist in (raw.get("cases") or {}).items()
            }
            self.daily = {
                int(gid): DailyRecapStats(
                    messages_by_user={str(k): int(v) for k, v in (d.get("messages_by_user") or {}).items()},
                    casino_rounds=int(d.get("casino_rounds", 0)),
                    biggest_win_user_id=int(d["biggest_win_user_id"]) if d.get("biggest_win_user_id") is not None else None,
                    biggest_win_amount=int(d.get("biggest_win_amount", 0)),
                    biggest_loss_user_id=int(d["biggest_loss_user_id"]) if d.get("biggest_loss_user_id") is not None else None,
                    biggest_loss_amount=int(d.get("biggest_loss_amount", 0)),
                    court_cases=int(d.get("court_cases", 0)),
                    quotes_added=int(d.get("quotes_added", 0)),
                    bets_resolved=int(d.get("bets_resolved", 0)),
                    scapegoat_blames=int(d.get("scapegoat_blames", 0)),
                    scapegoat_asm_tickets=int(d.get("scapegoat_asm_tickets", 0)),
                )
                for gid, d in (raw.get("daily") or {}).items()
            }
            self.scapegoat = {
                int(gid): ScapegoatStats(
                    total_blames=int(s.get("total_blames", 0)),
                    total_pardons=int(s.get("total_pardons", 0)),
                    asm_tickets_created=int(s.get("asm_tickets_created", 0)),
                    asm_accepted=int(s.get("asm_accepted", 0)),
                    asm_refused=int(s.get("asm_refused", 0)),
                    last_asm_reward_at=str(s.get("last_asm_reward_at", "")),
                )
                for gid, s in (raw.get("scapegoat") or {}).items()
            }
            self.last_channel = {int(gid): int(cid) for gid, cid in (raw.get("last_channel") or {}).items()}
            raw_ai = raw.get("ai_usage") or {}
            self.ai_usage = AIUsageState(
                day=str(raw_ai.get("day", "")),
                day_tokens=int(raw_ai.get("day_tokens", 0)),
                day_requests=int(raw_ai.get("day_requests", 0)),
                month=str(raw_ai.get("month", "")),
                month_tokens=int(raw_ai.get("month_tokens", 0)),
                month_requests=int(raw_ai.get("month_requests", 0)),
                total_tokens=int(raw_ai.get("total_tokens", 0)),
                total_requests=int(raw_ai.get("total_requests", 0)),
                user_day_requests={str(k): int(v) for k, v in (raw_ai.get("user_day_requests") or {}).items()},
                user_day_tokens={str(k): int(v) for k, v in (raw_ai.get("user_day_tokens") or {}).items()},
            )
        except Exception as exc:
            logger.warning("v2_data.json-ის წაკითხვა ვერ მოხერხდა (%s) — იწყება სუფთა ბაზით.", exc)

    def save(self) -> None:
        payload = {
            "users": {
                str(gid): {str(uid): asdict(profile) for uid, profile in umap.items()}
                for gid, umap in self.users.items()
            },
            "predictions": {
                str(gid): [asdict(p) for p in plist] for gid, plist in self.predictions.items()
            },
            "quotes": {
                str(gid): [asdict(q) for q in qlist] for gid, qlist in self.quotes.items()
            },
            "cases": {
                str(gid): [asdict(c) for c in clist] for gid, clist in self.cases.items()
            },
            "daily": {str(gid): asdict(d) for gid, d in self.daily.items()},
            "scapegoat": {str(gid): asdict(s) for gid, s in self.scapegoat.items()},
            "last_channel": {str(gid): cid for gid, cid in self.last_channel.items()},
            "ai_usage": asdict(self.ai_usage),
        }
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    # --- Economy ---
    def get_user(self, guild_id: int, user_id: int) -> UserProfile:
        guild_users = self.users.setdefault(guild_id, {})
        if user_id not in guild_users:
            guild_users[user_id] = UserProfile(balance=STARTING_BALANCE)
            self.save()
        return guild_users[user_id]

    def adjust_balance(self, guild_id: int, user_id: int, delta: int) -> int:
        profile = self.get_user(guild_id, user_id)
        profile.balance = max(0, profile.balance + delta)
        self.save()
        return profile.balance

    def add_item(self, guild_id: int, user_id: int, item_key: str, count: int = 1) -> int:
        profile = self.get_user(guild_id, user_id)
        profile.items[item_key] = profile.items.get(item_key, 0) + count
        self.save()
        return profile.items[item_key]

    def consume_item(self, guild_id: int, user_id: int, item_key: str) -> bool:
        profile = self.get_user(guild_id, user_id)
        current = profile.items.get(item_key, 0)
        if current <= 0:
            return False
        if current == 1:
            profile.items.pop(item_key, None)
        else:
            profile.items[item_key] = current - 1
        self.save()
        return True

    def record_casino_result(self, guild_id: int, user_id: int, net_delta: int) -> None:
        profile = self.get_user(guild_id, user_id)
        daily = self.daily.setdefault(guild_id, DailyRecapStats())
        daily.casino_rounds += 1
        profile.casino_net += net_delta
        if net_delta > 0:
            profile.casino_wins += 1
            if net_delta > daily.biggest_win_amount:
                daily.biggest_win_amount = net_delta
                daily.biggest_win_user_id = user_id
        elif net_delta < 0:
            profile.casino_losses += 1
            loss = abs(net_delta)
            if loss > daily.biggest_loss_amount:
                daily.biggest_loss_amount = loss
                daily.biggest_loss_user_id = user_id
        self.save()

    # --- Predictions / Friend Bets ---
    def create_prediction(
        self,
        guild_id: int,
        channel_id: int,
        creator_id: int,
        question: str,
        now: datetime,
    ) -> PredictionMarket:
        plist = self.predictions.setdefault(guild_id, [])
        next_id = (plist[-1].id + 1) if plist else 1
        market = PredictionMarket(
            id=next_id,
            guild_id=guild_id,
            channel_id=channel_id,
            creator_id=creator_id,
            question=question.strip()[:220],
            created_at=now.isoformat(timespec="seconds"),
        )
        plist.append(market)
        self.save()
        return market

    def get_prediction(self, guild_id: int, market_id: int) -> Optional[PredictionMarket]:
        for market in self.predictions.get(guild_id, []):
            if market.id == market_id:
                return market
        return None

    def place_prediction_bet(
        self,
        guild_id: int,
        market_id: int,
        user_id: int,
        side: str,
        amount: int,
    ) -> tuple[bool, str]:
        if amount <= 0:
            return False, "ფსონი 0-ზე მეტი უნდა იყოს."
        market = self.get_prediction(guild_id, market_id)
        if market is None:
            return False, f"ფსონი `#{market_id}` ვერ მოიძებნა."
        if market.status != "open":
            return False, "ეს ფსონი უკვე დახურულია."

        uid_key = str(user_id)
        other_side = market.no_bets if side == "yes" else market.yes_bets
        if uid_key in other_side:
            return False, "ორივე მხარეს ერთდროულად ფსონს ვერ დადებ!"

        profile = self.get_user(guild_id, user_id)
        if profile.balance < amount:
            return False, f"არასაკმარისი ბალანსი (გაქვს `{profile.balance:,}{CURRENCY}`)."

        profile.balance -= amount
        target_side = market.yes_bets if side == "yes" else market.no_bets
        target_side[uid_key] = target_side.get(uid_key, 0) + amount
        self.save()
        return True, ""

    def resolve_prediction(
        self,
        guild_id: int,
        market_id: int,
        winner: Optional[str],
    ) -> tuple[bool, str, dict[int, int]]:
        """Resolves a prediction ('yes', 'no', or None to cancel/refund). Returns (ok, msg, payouts_by_uid)."""
        market = self.get_prediction(guild_id, market_id)
        if market is None:
            return False, f"ფსონი `#{market_id}` ვერ მოიძებნა.", {}
        if market.status != "open":
            return False, "ეს ფსონი უკვე დახურულია.", {}

        payouts: dict[int, int] = {}

        if winner is None:
            market.status = "cancelled"
            for uid_str, amt in list(market.yes_bets.items()) + list(market.no_bets.items()):
                uid = int(uid_str)
                self.get_user(guild_id, uid).balance += amt
                payouts[uid] = payouts.get(uid, 0) + amt
            self.save()
            return True, "ფსონი გაუქმდა და ყველას თანხა დაუბრუნდა.", payouts

        winning_bets = market.yes_bets if winner == "yes" else market.no_bets
        losing_bets = market.no_bets if winner == "yes" else market.yes_bets
        win_pool = sum(winning_bets.values())
        total_pool = win_pool + sum(losing_bets.values())

        market.status = "resolved"
        market.winner = winner

        if win_pool == 0:
            # Nobody bet on the winning side -> refund everyone fairly
            for uid_str, amt in losing_bets.items():
                uid = int(uid_str)
                self.get_user(guild_id, uid).balance += amt
                payouts[uid] = amt
            self.daily.setdefault(guild_id, DailyRecapStats()).bets_resolved += 1
            self.save()
            return True, "გამარჯვებულ მხარეს არავის ჰქონდა ფსონი — თანხა ყველას დაუბრუნდა.", payouts

        for uid_str, stake in winning_bets.items():
            uid = int(uid_str)
            share = max(stake, int(round(total_pool * (stake / win_pool))))
            self.get_user(guild_id, uid).balance += share
            payouts[uid] = share

        self.daily.setdefault(guild_id, DailyRecapStats()).bets_resolved += 1
        self.save()
        return True, "გამარჯვებულებს მოგება ჩაერიცხათ!", payouts

    # --- Quotes ---
    def add_quote(
        self,
        guild_id: int,
        author_id: int,
        author_name: str,
        text: str,
        saved_by: str,
        date_str: str,
        message_url: str = "",
    ) -> QuoteEntry:
        qlist = self.quotes.setdefault(guild_id, [])
        next_id = (qlist[-1].id + 1) if qlist else 1
        entry = QuoteEntry(
            id=next_id,
            author_id=author_id,
            author_name=author_name,
            text=text.strip()[:500],
            saved_by=saved_by,
            date=date_str,
            message_url=message_url,
        )
        qlist.append(entry)
        self.daily.setdefault(guild_id, DailyRecapStats()).quotes_added += 1
        self.save()
        return entry

    # --- Court Cases ---
    def add_court_case(
        self,
        guild_id: int,
        plaintiff_id: int,
        defendant_id: int,
        charge: str,
        guilty_votes: int,
        not_guilty_votes: int,
        verdict: str,
        fine: int,
        judge_comment: str,
        date_str: str,
    ) -> CourtCase:
        clist = self.cases.setdefault(guild_id, [])
        next_id = (clist[-1].id + 1) if clist else 1
        case = CourtCase(
            id=next_id,
            plaintiff_id=plaintiff_id,
            defendant_id=defendant_id,
            charge=charge.strip()[:220],
            guilty_votes=guilty_votes,
            not_guilty_votes=not_guilty_votes,
            verdict=verdict,
            fine=fine,
            judge_comment=judge_comment.strip()[:500],
            date=date_str,
        )
        clist.append(case)
        defendant = self.get_user(guild_id, defendant_id)
        if verdict == "guilty":
            defendant.court_guilty += 1
        else:
            defendant.court_not_guilty += 1
        self.daily.setdefault(guild_id, DailyRecapStats()).court_cases += 1
        self.save()
        return case

    # --- Scapegoat & Assembly Ticket Stats ---
    def get_scapegoat_stats(self, guild_id: int) -> ScapegoatStats:
        return self.scapegoat.setdefault(guild_id, ScapegoatStats())

    def record_scapegoat_blame(self, guild_id: int) -> int:
        stats = self.get_scapegoat_stats(guild_id)
        stats.total_blames += 1
        self.daily.setdefault(guild_id, DailyRecapStats()).scapegoat_blames += 1
        self.save()
        return stats.total_blames

    def record_scapegoat_pardon(self, guild_id: int) -> int:
        stats = self.get_scapegoat_stats(guild_id)
        stats.total_pardons += 1
        self.save()
        return stats.total_pardons

    def create_asm_ticket_number(self, guild_id: int) -> int:
        stats = self.get_scapegoat_stats(guild_id)
        stats.asm_tickets_created += 1
        self.daily.setdefault(guild_id, DailyRecapStats()).scapegoat_asm_tickets += 1
        self.save()
        return stats.asm_tickets_created

    def record_asm_outcome(
        self,
        guild_id: int,
        accepted: bool,
        reward_timestamp: Optional[str] = None,
    ) -> ScapegoatStats:
        stats = self.get_scapegoat_stats(guild_id)
        if accepted:
            stats.asm_accepted += 1
            if reward_timestamp is not None:
                stats.last_asm_reward_at = reward_timestamp
        else:
            stats.asm_refused += 1
        self.save()
        return stats

    # --- Silent Daily Activity + Non-overwriting Archive ---
    def record_human_message(self, guild_id: int, user_id: int, channel_id: int) -> None:
        daily = self.daily.setdefault(guild_id, DailyRecapStats())
        uid_key = str(user_id)
        daily.messages_by_user[uid_key] = daily.messages_by_user.get(uid_key, 0) + 1
        self.last_channel[guild_id] = channel_id
        # Give a tiny silent +5 coin trickle? Keep balance purely command-driven or +2/msg?
        # Keeping balance cleanly driven by !daily, !work, casino, bets, court, !who avoids message-spam farming!
        self.save()

    def pop_daily_stats(self, guild_id: Optional[int] = None) -> dict[int, DailyRecapStats]:
        if guild_id is not None:
            data = {guild_id: self.daily.pop(guild_id, DailyRecapStats())}
        else:
            data = self.daily
            self.daily = {}
        self.save()
        return data

    def save_daily_archive(self, date_label: str, archived_at: str, summary_by_guild: dict[str, dict]) -> Optional[Path]:
        if not summary_by_guild:
            return None
        self.history_dir.mkdir(parents=True, exist_ok=True)
        target = self.history_dir / f"{date_label}.json"
        suffix = 2
        while target.exists():
            target = self.history_dir / f"{date_label}_{suffix}.json"
            suffix += 1
        payload = {"date": date_label, "archived_at": archived_at, "guilds": summary_by_guild}
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, target)
        return target

    # --- AI Budget ---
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

