"""Discord Bot v2.0 — Casino, Economy, Friend Bets, AI Court & Quote Museum.

Zero unsolicited chat spam: responds only to explicit commands/buttons plus a
single concise daily recap at 23:59 (Asia/Tbilisi), archived to v2_history/.
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import re
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord
from discord.ext import commands
from dotenv import load_dotenv

from casino_views import (
    WORK_JOBS,
    BlackjackView,
    DuelView,
    PredictionView,
    build_prediction_embed,
    evaluate_roulette,
    hand_value,
    parse_coin_side,
    parse_roulette_choice,
    roulette_color,
)
from court_views import (
    JUDGE_SYSTEM_PROMPT,
    CourtTrialView,
    WhoSaidItView,
    build_quote_embed,
    pick_who_said_it_round,
)
from deepseek_client import (
    DEFAULT_DEEPSEEK_BASE_URL,
    DEFAULT_DEEPSEEK_MODEL,
    SELF_HARM_SUPPORT_MESSAGE,
    DeepSeekClient,
    contains_self_harm_signal,
)
from scapegoat_views import (
    ASM_WORK_JOBS,
    DEFAULT_ASM_PROJECTS,
    DEFAULT_BLAME_REASONS,
    DEFAULT_SCAPEGOAT_NAME,
    DEFAULT_SCAPEGOAT_USER_ID,
    AsmTicketView,
    BlameOrderView,
    pick_asm_punishment,
)
from trade_views import (
    RARITY_STYLE,
    TradeOfferView,
    format_crate_odds,
    roll_bonus_drop,
    roll_crate_item,
)
from v2_store import ALL_ITEMS, CRATE_PRICE, CURRENCY, SHOP_ITEMS, DailyRecapStats, V2Store

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("bot-v2")

MIN_BET = 10
DAILY_BASE_REWARD = 500
DAILY_STREAK_STEP = 50
DAILY_STREAK_MAX_BONUS = 350
WORK_COOLDOWN_SECONDS = 30 * 60
ROB_COOLDOWN_SECONDS = 60 * 60
SUE_COOLDOWN_SECONDS = 60
BLAME_COOLDOWN_SECONDS = 30
ASM_COOLDOWN_SECONDS = 30
ROB_SHIELD_FINE = 250
ROB_REFLECT_FINE = 500
DAILY_BONUS_DROP_CHANCE = 0.20
WORK_BONUS_DROP_CHANCE = 0.15


def next_daily_run(now: datetime, hour: int, minute: int) -> datetime:
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target


def current_round_date_label(now: datetime, announce_hour: int) -> str:
    """Labels the daily recap archive YYYY-MM-DD (shifts back 1 day only if recap is after midnight)."""
    if announce_hour < 12:
        return (now - timedelta(days=1)).strftime("%Y-%m-%d")
    return now.strftime("%Y-%m-%d")


def parse_bet_amount(raw: str, balance: int, min_bet: int = MIN_BET) -> tuple[Optional[int], str]:
    """Parses numeric bet, 'all'/'ყველა', or 'half'/'ნახევარი'."""
    cleaned = raw.strip().lower().replace(",", "").replace("_", "").replace(CURRENCY, "")
    if cleaned in {"all", "max", "ყველა", "მთლიანი"}:
        amount = balance
    elif cleaned in {"half", "ნახევარი"}:
        amount = balance // 2
    elif cleaned.isdigit():
        amount = int(cleaned)
    else:
        return None, f"მიუთითე სწორი თანხა (მაგ: `100`, `half` ან `all`)."

    if amount < min_bet:
        return None, f"მინიმალური ფსონი არის `{min_bet:,}{CURRENCY}`."
    if amount > balance:
        return None, f"არასაკმარისი ბალანსი (გაქვს `{balance:,}{CURRENCY}`)."
    return amount, ""


def format_duration_short(seconds: int) -> str:
    seconds = max(1, int(seconds))
    mins, secs = divmod(seconds, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours} სთ {mins} წთ"
    if mins > 0:
        return f"{mins} წთ {secs} წმ"
    return f"{secs} წმ"


def _parse_yes_no_side(raw: str) -> Optional[str]:
    cleaned = raw.strip().lower()
    if cleaned in {"yes", "y", "კი", "ki", "დიახ"}:
        return "yes"
    if cleaned in {"no", "n", "არა", "ara"}:
        return "no"
    return None


def _parse_int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _parse_optional_int_env(name: str) -> Optional[int]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _can_bot_moderate(guild: discord.Guild, target: discord.Member, permission: str) -> tuple[bool, str]:
    me = guild.me
    if me is None:
        return False, "ბოტის პროფილი სერვერზე ვერ მოიძებნა."
    if target.bot:
        return False, "ბოტზე ამ მოქმედების გამოყენება არ შეიძლება."
    if target.id == guild.owner_id or target.guild_permissions.administrator:
        return False, "Administrator-ზე ან სერვერის მფლობელზე ეს მოქმედება არ მოქმედებს."
    if not getattr(me.guild_permissions, permission, False):
        return False, f"ბოტს არ აქვს `{permission}` უფლება."
    if me.top_role <= target.top_role:
        return False, "ბოტის როლი უნდა იყოს სამიზნის უმაღლეს როლზე მაღლა."
    return True, ""


class FriendBotV2(commands.Bot):
    def __init__(
        self,
        store: Optional[V2Store] = None,
        announce_hour: int = 23,
        announce_minute: int = 59,
        tz_name: str = "Asia/Tbilisi",
        announce_channel_id: Optional[int] = None,
        deepseek: Optional[DeepSeekClient] = None,
        ai_daily_token_limit: int = 50_000,
        ai_monthly_token_limit: int = 500_000,
        ai_user_daily_request_limit: int = 12,
        ai_user_daily_token_limit: int = 4_000,
        ai_user_cooldown_seconds: int = 15,
        scapegoat_user_id: Optional[int] = DEFAULT_SCAPEGOAT_USER_ID,
        scapegoat_name: str = DEFAULT_SCAPEGOAT_NAME,
    ) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        intents.guilds = True
        intents.guild_messages = True

        super().__init__(command_prefix="!", intents=intents, help_command=None)

        self.store = store or V2Store()
        self.announce_hour = announce_hour
        self.announce_minute = announce_minute
        self.tz_name = tz_name
        try:
            self.tz = ZoneInfo(tz_name)
        except ZoneInfoNotFoundError:
            logger.warning("Timezone '%s' ვერ მოიძებნა — ვიყენებ UTC-ს.", tz_name)
            self.tz = ZoneInfo("UTC")

        self.announce_channel_id = announce_channel_id
        self.deepseek = deepseek
        self.ai_daily_token_limit = max(0, ai_daily_token_limit)
        self.ai_monthly_token_limit = max(0, ai_monthly_token_limit)
        self.ai_user_daily_request_limit = max(0, ai_user_daily_request_limit)
        self.ai_user_daily_token_limit = max(0, ai_user_daily_token_limit)
        self.ai_user_cooldown_seconds = max(0, ai_user_cooldown_seconds)
        self.scapegoat_user_id = scapegoat_user_id if (scapegoat_user_id and scapegoat_user_id > 0) else None
        self.scapegoat_name = scapegoat_name.strip() or DEFAULT_SCAPEGOAT_NAME

        self._ai_user_last_call: dict[int, datetime] = {}
        self._sue_user_last_call: dict[int, datetime] = {}
        self._blame_user_last_call: dict[int, datetime] = {}
        self._asm_user_last_call: dict[int, datetime] = {}
        self._active_trials: set[int] = set()
        self._recap_task: Optional[asyncio.Task] = None

        self._register_commands()

    def now(self) -> datetime:
        return datetime.now(self.tz)

    async def setup_hook(self) -> None:
        if self._recap_task is None or self._recap_task.done():
            self._recap_task = asyncio.create_task(self._daily_recap_worker())

    async def close(self) -> None:
        if self._recap_task is not None and not self._recap_task.done():
            self._recap_task.cancel()
        if self.deepseek is not None:
            await self.deepseek.close()
        await super().close()

    async def on_ready(self) -> None:
        assert self.user is not None
        logger.info("ბოტი v2.0 გაშვებულია როგორც: %s (ID: %s)", self.user, self.user.id)
        logger.info(
            "🌙 დღის შეჯამება: ყოველდღე %02d:%02d (%s) | ჩატის სპამი: გამორთულია ✅",
            self.announce_hour,
            self.announce_minute,
            self.tz_name,
        )
        if self.deepseek and self.deepseek.is_configured:
            logger.info(
                "🤖 DeepSeek ჩართულია (%s | დღე: %s, თვე: %s, წევრი/დღე: %s მოთხ. / %s ტოკ.)",
                self.deepseek.model,
                f"{self.ai_daily_token_limit:,}",
                f"{self.ai_monthly_token_limit:,}",
                self.ai_user_daily_request_limit,
                f"{self.ai_user_daily_token_limit:,}",
            )
        await self.change_presence(
            activity=discord.Game(name="v2.0 • !help | 🎰 ⚖️ 📜")
        )

    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.webhook_id is not None or message.guild is None:
            return

        ctx = await self.get_context(message)
        if ctx.valid:
            self.store.last_channel[message.guild.id] = message.channel.id
            await self.invoke(ctx)
            return

        # Completely silent in regular chat: only track message count for the 23:59 recap.
        self.store.record_human_message(message.guild.id, message.author.id, message.channel.id)

    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        if isinstance(error, commands.CommandNotFound):
            return
        if isinstance(error, commands.NoPrivateMessage):
            await ctx.reply("ეს ბრძანება მხოლოდ სერვერზე მუშაობს.")
            return
        if isinstance(error, commands.MissingPermissions):
            await ctx.reply("🚫 ამ ბრძანებისთვის საჭიროა Administrator უფლება.")
            return
        if isinstance(error, commands.MemberNotFound):
            await ctx.reply("❌ მომხმარებელი ვერ მოიძებნა — მონიშნე `@user`-ით.")
            return
        if isinstance(error, (commands.MissingRequiredArgument, commands.BadArgument)):
            await ctx.reply(f"❓ არასწორი ფორმატი. ბრძანებების სანახავად დაწერე `!help`.")
            return
        if isinstance(error, commands.CommandOnCooldown):
            await ctx.reply(f"⏳ დაელოდე {format_duration_short(int(error.retry_after))}.")
            return
        logger.exception("ბრძანების შეცდომა (%s): %s", ctx.command, error)

    # ------------------------------------------------------------------
    # Daily Recap (23:59)
    # ------------------------------------------------------------------
    async def _daily_recap_worker(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            now = self.now()
            nxt = next_daily_run(now, self.announce_hour, self.announce_minute)
            wait_sec = max(1.0, (nxt - now).total_seconds())
            logger.info(
                "⏰ შემდეგი დღის შეჯამება: %s (%s-ში)",
                nxt.strftime("%Y-%m-%d %H:%M %Z"),
                format_duration_short(int(wait_sec)),
            )
            await asyncio.sleep(wait_sec)
            try:
                await self.run_daily_recap()
            except Exception as exc:
                logger.exception("დღის შეჯამების შეცდომა: %s", exc)
            await asyncio.sleep(2.0)

    def _resolve_recap_channel(self, guild: discord.Guild) -> Optional[discord.TextChannel]:
        if self.announce_channel_id is not None:
            ch = guild.get_channel(self.announce_channel_id)
            if isinstance(ch, discord.TextChannel) and ch.permissions_for(guild.me).send_messages:
                return ch
        last_cid = self.store.last_channel.get(guild.id)
        if last_cid is not None:
            ch = guild.get_channel(last_cid)
            if isinstance(ch, discord.TextChannel) and ch.permissions_for(guild.me).send_messages:
                return ch
        for ch in guild.text_channels:
            if ch.permissions_for(guild.me).send_messages:
                return ch
        return None

    def _build_recap_embed(
        self,
        guild_id: int,
        stats: DailyRecapStats,
        date_label: str,
    ) -> discord.Embed:
        embed = discord.Embed(
            title=f"🌙 დღის შეჯამება — {date_label}",
            color=0x5865F2,
        )

        # Activity
        total_msgs = sum(stats.messages_by_user.values())
        if total_msgs > 0:
            top_uid_str, top_count = max(stats.messages_by_user.items(), key=lambda x: x[1])
            embed.add_field(
                name="💬 ჩატის ლიდერი",
                value=f"<@{top_uid_str}> — **{top_count:,}** მესიჯი (სულ სერვერზე: `{total_msgs:,}`)",
                inline=False,
            )

        # Casino
        if stats.casino_rounds > 0:
            casino_lines = [f"ითამაშეს **{stats.casino_rounds}** რაუნდი"]
            if stats.biggest_win_user_id is not None and stats.biggest_win_amount > 0:
                casino_lines.append(
                    f"🏆 დღის მოგება: <@{stats.biggest_win_user_id}> (**+{stats.biggest_win_amount:,}{CURRENCY}**)"
                )
            if stats.biggest_loss_user_id is not None and stats.biggest_loss_amount > 0:
                casino_lines.append(
                    f"💀 დღის წაგება: <@{stats.biggest_loss_user_id}> (**-{stats.biggest_loss_amount:,}{CURRENCY}**)"
                )
            embed.add_field(name="🎰 კაზინო", value="\n".join(casino_lines), inline=False)

        # Court, Quotes, Predictions
        activity_parts: list[str] = []
        if stats.court_cases > 0:
            activity_parts.append(f"⚖️ სასამართლო: **{stats.court_cases}** საქმე")
        if stats.quotes_added > 0:
            activity_parts.append(f"📜 ახალი ციტატა: **{stats.quotes_added}**")
        if stats.bets_resolved > 0:
            activity_parts.append(f"📊 დახურული ფსონი: **{stats.bets_resolved}**")
        if stats.trades_completed > 0:
            activity_parts.append(f"🤝 გარიგება: **{stats.trades_completed}**")
        if activity_parts:
            embed.add_field(name="🏛️ დღის მოვლენები", value=" • ".join(activity_parts), inline=False)

        if self.scapegoat_user_id and (stats.scapegoat_blames > 0 or stats.scapegoat_asm_tickets > 0):
            sg_parts: list[str] = []
            if stats.scapegoat_blames > 0:
                sg_parts.append(f"დაისაჯა **{stats.scapegoat_blames}**-ჯერ")
            if stats.scapegoat_asm_tickets > 0:
                sg_parts.append(f"Assembly დავალება: **{stats.scapegoat_asm_tickets}**")
            embed.add_field(
                name=f"🐐 {self.scapegoat_name}-ის დღის ანგარიში",
                value=" • ".join(sg_parts),
                inline=False,
            )

        # Richest member
        guild_users = self.store.users.get(guild_id, {})
        if guild_users:
            richest_uid, richest_profile = max(guild_users.items(), key=lambda kv: kv[1].balance)
            embed.add_field(
                name="👑 სერვერის ყველაზე მდიდარი",
                value=f"<@{richest_uid}> — **{richest_profile.balance:,}{CURRENCY}**",
                inline=False,
            )

        embed.set_footer(text="Bot v2.0 • დაწერე !help თამაშების სანახავად")
        return embed

    async def run_daily_recap(self, guild_id: Optional[int] = None) -> int:
        """Posts daily recap embed for active guilds and archives to v2_history/."""
        now = self.now()
        date_label = current_round_date_label(now, self.announce_hour)
        popped = self.store.pop_daily_stats(guild_id=guild_id)
        archive_payload: dict[str, dict] = {}
        sent_count = 0

        for gid, stats in popped.items():
            has_activity = (
                bool(stats.messages_by_user)
                or stats.casino_rounds > 0
                or stats.court_cases > 0
                or stats.quotes_added > 0
                or stats.bets_resolved > 0
                or stats.trades_completed > 0
                or stats.scapegoat_blames > 0
                or stats.scapegoat_asm_tickets > 0
            )
            if not has_activity:
                continue

            archive_payload[str(gid)] = {
                "total_messages": sum(stats.messages_by_user.values()),
                "messages_by_user": stats.messages_by_user,
                "casino_rounds": stats.casino_rounds,
                "biggest_win_user_id": stats.biggest_win_user_id,
                "biggest_win_amount": stats.biggest_win_amount,
                "biggest_loss_user_id": stats.biggest_loss_user_id,
                "biggest_loss_amount": stats.biggest_loss_amount,
                "court_cases": stats.court_cases,
                "quotes_added": stats.quotes_added,
                "bets_resolved": stats.bets_resolved,
                "trades_completed": stats.trades_completed,
                "scapegoat_blames": stats.scapegoat_blames,
                "scapegoat_asm_tickets": stats.scapegoat_asm_tickets,
            }

            guild = self.get_guild(gid)
            if guild is None:
                continue
            channel = self._resolve_recap_channel(guild)
            if channel is None:
                continue

            embed = self._build_recap_embed(gid, stats, date_label)
            try:
                await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
                sent_count += 1
            except discord.HTTPException as exc:
                logger.warning("დღის შეჯამების გაგზავნა ვერ მოხერხდა (guild=%s): %s", gid, exc)

        if archive_payload:
            saved_path = self.store.save_daily_archive(
                date_label=date_label,
                archived_at=now.isoformat(timespec="seconds"),
                summary_by_guild=archive_payload,
            )
            if saved_path:
                logger.info("📦 დღის არქივი შენახულია: %s", saved_path.name)

        return sent_count

    # ------------------------------------------------------------------
    # DeepSeek AI Judge helper
    # ------------------------------------------------------------------
    async def _generate_judge_comment(
        self,
        requester_id: int,
        charge: str,
        verdict: str,
        guilty_votes: int,
        not_guilty_votes: int,
        fine: int,
        used_lawyer: bool,
        is_scapegoat_defendant: bool = False,
    ) -> Optional[str]:
        if self.deepseek is None or not self.deepseek.is_configured:
            return None
        now = self.now()
        ok, _ = self.store.can_use_ai(
            now=now,
            daily_limit=self.ai_daily_token_limit,
            monthly_limit=self.ai_monthly_token_limit,
            user_id=requester_id,
            user_daily_req_limit=self.ai_user_daily_request_limit,
            user_daily_token_limit=self.ai_user_daily_token_limit,
        )
        if not ok:
            return None

        verdict_label = "GUILTY" if verdict == "guilty" else "NOT GUILTY (false accusation)"
        lawyer_note = " Defendant used a private lawyer to cut the fine in half." if used_lawyer else ""
        scapegoat_note = (
            f" Running friend-group inside joke: the defendant ({self.scapegoat_name}) is always blamed for absurd things "
            "and playfully told to rewrite apps/websites in Assembly — weave a lighthearted Assembly joke into the verdict."
            if is_scapegoat_defendant
            else ""
        )
        prompt = (
            f"Charge: {charge}\n"
            f"Jury votes: {guilty_votes} guilty vs {not_guilty_votes} not guilty.\n"
            f"Verdict: {verdict_label}. Fine transferred: {fine} {CURRENCY}.{lawyer_note}{scapegoat_note}\n"
            "Deliver the judge's funny 2-sentence verdict commentary in Georgian."
        )
        result = await self.deepseek.generate_reply(
            prompt_text=prompt,
            mode="chat",
            max_tokens_override=120,
            system_prompt_override=JUDGE_SYSTEM_PROMPT,
        )
        if result is None:
            return None
        self.store.record_ai_usage(now, result.total_tokens, user_id=requester_id)
        return result.text or None

    # ------------------------------------------------------------------
    # Commands Registration
    # ------------------------------------------------------------------
    def _register_commands(self) -> None:
        # ---- HELP ----
        @self.command(name="help", aliases=["ჰელპ", "ბრძანებები"])
        async def help_cmd(ctx: commands.Context) -> None:
            embed = discord.Embed(
                title="🤖 ბოტი v2.0 — ბრძანებების სია",
                description="ჩატში სპამი გამორთულია — ბოტი მხოლოდ ბრძანებებზე და ღილაკებზე მუშაობს (+ 23:59 დღის შეჯამება).",
                color=0x5865F2,
            )
            # embed.add_field(
            #     name="💰 ეკონომიკა, მაღაზია და ვაჭრობა",
            #     value=(
            #         "`!bal [@user]` — ბალანსი და ინვენტარი\n"
            #         "`!daily` / `!work` — შემოსავალი (+ იშვიათი ნივთის drop შანსი)\n"
            #         "`!pay @user <თანხა>` • `!rob @user` • `!rich`\n"
            #         "`!shop` / `!buy <item>` — დღიურად ლიმიტირებული მაღაზია\n"
            #         f"`!crate` — საიდუმლო სკივრი (`{CRATE_PRICE}{CURRENCY}`, Rare/Epic ნივთებით)\n"
            #         "`!market` • `!sell <item> <ფასი>` • `!buyitem <id>` • `!cancelsell <id>` — ბაზარი\n"
            #         "`!trade @user <ჩემი_ნივთი> <ფასი|ნივთი>` — პირდაპირი გაცვლა (P2P)\n"
            #         "`!setnick @user <სახელი>` • `!jail @user` (1წთ) • `!superjail @user` (5წთ)"
            #     ),
            #     inline=False,
            # )
            # embed.add_field(
            #     name="🎰 კაზინო, დუელი და ფსონები",
            #     value=(
            #         "`!bj <თანხა|all|half>` — ბლექჯეკი (ღილაკებით)\n"
            #         "`!rl <თანხა> <წითელი|შავი|მწვანე|ლუწი|კენტი|0-36>` — რულეტკა\n"
            #         "`!cf <თანხა> [არიოლი|რეშკა]` — მონეტა 50/50\n"
            #         "`!duel @user <თანხა>` — 1v1 დუელი ღილაკებით\n"
            #         "`!bet <კითხვა>` — მეგობრული ფსონი (კი/არა)\n"
            #         "`!betin <id> <კი|არა> <თანხა>` • `!betclose <id> <კი|არა|გაუქმება>` • `!bets`"
            #     ),
            #     inline=False,
            # )
            embed.add_field(
                name="⚖️ სასამართლო",
                value=(
                    "`!sue @user <ბრალდება>` — სხდომის გახსნა (60 წმ ხმის მიცემა + AI განაჩენი)\n"
                    "`!cases` — ბოლო საქმეების არქივი\n"
                    f"`!blame [მიზეზი]` — დასჯის ორდერი (+ მრიცხველი)\n"
                    f"`!asm [პროექტი]` — „დაწერე Assembly-ში“ Jira ბილეთი ({self.scapegoat_name}-ზე)"
                ),
                inline=False,
            )
            # embed.add_field(
            #     name="📜 ციტატების მუზეუმი",
            #     value=(
            #         "`!quote` (მესიჯზე Reply-ით) ან `!quote @user <ტექსტი>` — შენახვა\n"
            #         "`!q [id]` — შემთხვევითი (ან კონკრეტული) ციტატა\n"
            #         "`!quotes [გვერდი]` — ყველა ციტატა\n"
            #         "`!who` — გამოიცანი ვინ თქვა (+150₾)"
            #     ),
            #     inline=False,
            # )
            embed.add_field(
                name="🤖 AI & სისტემა",
                value=(
                    "`!ask <კითხვა>` — DeepSeek AI-სთან კითხვა\n"
                    "`!aiusage` — AI ტოკენების და მომხმარებლების სტატისტიკა\n"
                    "`!recapnow` — დღის შეჯამების ხელით გაშვება (Admin)"
                ),
                inline=False,
            )
            await ctx.send(embed=embed)

        # ---- ECONOMY ----
        @self.command(name="balance", aliases=["bal", "ფული", "ბალანსი"])
        @commands.guild_only()
        async def balance_cmd(ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
            assert ctx.guild is not None
            target = member or ctx.author
            if target.bot:
                await ctx.reply("🤖 ბოტებს საბანკო ანგარიში არ აქვთ.")
                return
            profile = self.store.get_user(ctx.guild.id, target.id)
            net_sign = "+" if profile.casino_net >= 0 else ""
            inv_lines = [
                f"{ALL_ITEMS[k]['name']} (`{k}`) **×{qty}**"
                for k, qty in profile.items.items()
                if k in ALL_ITEMS and qty > 0
            ]
            embed = discord.Embed(
                title=f"💳 {target.display_name}-ის პროფილი",
                color=0x2ECC71,
            )
            embed.add_field(name="💰 ბალანსი", value=f"**{profile.balance:,}{CURRENCY}**", inline=True)
            embed.add_field(name="🔥 Daily Streak", value=f"**{profile.daily_streak}** დღე", inline=True)
            embed.add_field(
                name="🎰 კაზინო",
                value=f"მოგება: **{profile.casino_wins}** | წაგება: **{profile.casino_losses}** | ნეტო: `{net_sign}{profile.casino_net:,}{CURRENCY}`",
                inline=False,
            )
            embed.add_field(
                name="⚖️ სასამართლო",
                value=f"დამნაშავე: **{profile.court_guilty}** | გამართლებული: **{profile.court_not_guilty}**",
                inline=True,
            )
            embed.add_field(
                name="🎒 ინვენტარი",
                value="\n".join(inv_lines) if inv_lines else "*ცარიელია (`!shop`)*",
                inline=False,
            )
            if self.scapegoat_user_id and target.id == self.scapegoat_user_id:
                sg = self.store.get_scapegoat_stats(ctx.guild.id)
                embed.add_field(
                    name="🐐 სასჯელები & Assembly",
                    value=(
                        f"დასჯილია: **{sg.total_blames}** | შეწყალებულია: **{sg.total_pardons}**\n"
                        f"ASM ბილეთები: აღებული **{sg.asm_accepted}** • Segfault **{sg.asm_refused}**"
                    ),
                    inline=False,
                )
            await ctx.send(embed=embed)

        @self.command(name="daily", aliases=["დღიური"])
        @commands.guild_only()
        async def daily_cmd(ctx: commands.Context) -> None:
            assert ctx.guild is not None
            now = self.now()
            today_str = now.strftime("%Y-%m-%d")
            yesterday_str = (now - timedelta(days=1)).strftime("%Y-%m-%d")
            profile = self.store.get_user(ctx.guild.id, ctx.author.id)

            if profile.last_daily_date == today_str:
                tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
                rem = int((tomorrow - now).total_seconds())
                await ctx.reply(f"⏳ დღევანდელი ბონუსი უკვე აიღე! შემდეგი ხელმისაწვდომია `{format_duration_short(rem)}`-ში.")
                return

            if profile.last_daily_date == yesterday_str:
                profile.daily_streak += 1
            else:
                profile.daily_streak = 1

            bonus = min(DAILY_STREAK_MAX_BONUS, (profile.daily_streak - 1) * DAILY_STREAK_STEP)
            reward = DAILY_BASE_REWARD + bonus
            profile.last_daily_date = today_str
            profile.balance += reward
            drop_line = ""
            if random.random() < DAILY_BONUS_DROP_CHANCE:
                dropped = roll_bonus_drop()
                profile.items[dropped] = profile.items.get(dropped, 0) + 1
                drop_line = (
                    f"\n🎁 **ბონუს Drop:** მიიღე {ALL_ITEMS[dropped]['name']} (`{dropped}`)! "
                    "*(გამოიყენე ან გაყიდე `!sell`-ით)*"
                )
            self.store.save()

            streak_txt = f" (🔥 სტრიქი: **{profile.daily_streak}** დღე, ბონუსი `+{bonus}{CURRENCY}`)" if bonus > 0 else ""
            await ctx.reply(
                f"🎁 დაგერიცხა **+{reward:,}{CURRENCY}**{streak_txt}!\n"
                f"💳 ახალი ბალანსი: **{profile.balance:,}{CURRENCY}**{drop_line}"
            )

        @self.command(name="work", aliases=["მუშაობა"])
        @commands.guild_only()
        async def work_cmd(ctx: commands.Context) -> None:
            assert ctx.guild is not None
            now = self.now()
            profile = self.store.get_user(ctx.guild.id, ctx.author.id)
            if profile.last_work_at:
                try:
                    last_dt = datetime.fromisoformat(profile.last_work_at)
                    elapsed = (now - last_dt).total_seconds()
                    if elapsed < WORK_COOLDOWN_SECONDS:
                        rem = int(WORK_COOLDOWN_SECONDS - elapsed)
                        await ctx.reply(f"😴 ცოტა დაისვენე — შემდეგი `!work` `{format_duration_short(rem)}`-ში.")
                        return
                except ValueError:
                    pass

            if self.scapegoat_user_id and ctx.author.id == self.scapegoat_user_id and random.random() < 0.60:
                job_desc, low, high = random.choice(ASM_WORK_JOBS)
            else:
                job_desc, low, high = random.choice(WORK_JOBS)
            earned = random.randint(low, high)
            profile.balance += earned
            profile.last_work_at = now.isoformat(timespec="seconds")
            drop_line = ""
            if random.random() < WORK_BONUS_DROP_CHANCE:
                dropped = roll_bonus_drop()
                profile.items[dropped] = profile.items.get(dropped, 0) + 1
                drop_line = (
                    f"\n🎁 **იშვიათი ნაპოვნი:** იპოვე {ALL_ITEMS[dropped]['name']} (`{dropped}`)!"
                )
            self.store.save()
            await ctx.reply(
                f"💼 {job_desc} და გამოიმუშავე **+{earned:,}{CURRENCY}**!\n"
                f"💳 ბალანსი: **{profile.balance:,}{CURRENCY}**{drop_line}"
            )

        @self.command(name="pay", aliases=["give", "გადარიცხვა"])
        @commands.guild_only()
        async def pay_cmd(ctx: commands.Context, member: discord.Member, amount: int) -> None:
            assert ctx.guild is not None
            if member.bot or member.id == ctx.author.id:
                await ctx.reply("❌ საკუთარ თავს ან ბოტს ფულს ვერ გადაურიცხავ.")
                return
            if amount <= 0:
                await ctx.reply("❌ თანხა 0-ზე მეტი უნდა იყოს.")
                return
            sender = self.store.get_user(ctx.guild.id, ctx.author.id)
            if sender.balance < amount:
                await ctx.reply(f"❌ არასაკმარისი ბალანსი (გაქვს `{sender.balance:,}{CURRENCY}`).")
                return
            self.store.adjust_balance(ctx.guild.id, ctx.author.id, -amount)
            self.store.adjust_balance(ctx.guild.id, member.id, amount)
            await ctx.reply(
                f"💸 {ctx.author.mention}-მ გადაურიცხა **{amount:,}{CURRENCY}** → {member.mention}-ს!"
            )

        @self.command(name="rob", aliases=["ძარცვა"])
        @commands.guild_only()
        async def rob_cmd(ctx: commands.Context, target: discord.Member) -> None:
            assert ctx.guild is not None
            if target.bot or target.id == ctx.author.id:
                await ctx.reply("❌ საკუთარ თავს ან ბოტს ვერ გაძარცვავ.")
                return
            now = self.now()
            robber = self.store.get_user(ctx.guild.id, ctx.author.id)
            if robber.last_rob_at:
                try:
                    last_dt = datetime.fromisoformat(robber.last_rob_at)
                    elapsed = (now - last_dt).total_seconds()
                    if elapsed < ROB_COOLDOWN_SECONDS:
                        rem = int(ROB_COOLDOWN_SECONDS - elapsed)
                        await ctx.reply(f"🚔 პოლიცია ჯერ კიდევ გეძებს — სცადე `{format_duration_short(rem)}`-ში.")
                        return
                except ValueError:
                    pass

            victim = self.store.get_user(ctx.guild.id, target.id)
            if robber.balance < 100:
                await ctx.reply(f"❌ ძარცვისთვის მინიმუმ `100{CURRENCY}` უნდა გქონდეს (ჯარიმის რისკისთვის).")
                return
            if victim.balance < 100:
                await ctx.reply(f"😬 {target.display_name}-ს თითქმის არაფერი აქვს (`{victim.balance:,}{CURRENCY}`) — შეეშვი.")
                return

            robber.last_rob_at = now.isoformat(timespec="seconds")
            self.store.save()

            # Check Reflect Mirror first (double fine!), then Shield
            if self.store.consume_item(ctx.guild.id, target.id, "reflect"):
                fine = min(ROB_REFLECT_FINE, robber.balance)
                self.store.adjust_balance(ctx.guild.id, ctx.author.id, -fine)
                self.store.adjust_balance(ctx.guild.id, target.id, fine)
                await ctx.reply(
                    f"🪞 **{target.display_name}-ის სარკემ ძარცვა ორმაგად დაგიბრუნა!**\n"
                    f"ჯარიმად გადაუხადე **`{fine:,}{CURRENCY}`** → {target.mention}-ს!"
                )
                return

            if self.store.consume_item(ctx.guild.id, target.id, "shield"):
                fine = min(ROB_SHIELD_FINE, robber.balance)
                self.store.adjust_balance(ctx.guild.id, ctx.author.id, -fine)
                self.store.adjust_balance(ctx.guild.id, target.id, fine)
                await ctx.reply(
                    f"🛡️ **{target.display_name}-ის დაცვის ფარი გააქტიურდა!**\n"
                    f"ჩავარდი და ჯარიმად გადაუხადე **`{fine:,}{CURRENCY}`** → {target.mention}-ს!"
                )
                return

            if random.random() < 0.45:
                pct = random.uniform(0.10, 0.25)
                stolen = min(1_500, max(50, int(victim.balance * pct)))
                stolen = min(stolen, victim.balance)
                self.store.adjust_balance(ctx.guild.id, target.id, -stolen)
                self.store.adjust_balance(ctx.guild.id, ctx.author.id, stolen)
                await ctx.reply(
                    f"🥷 **წარმატებული ძარცვა!** {target.mention}-ს ჯიბიდან აწაპნე **+{stolen:,}{CURRENCY}**!"
                )
            else:
                fine = min(random.randint(150, 300), robber.balance)
                self.store.adjust_balance(ctx.guild.id, ctx.author.id, -fine)
                self.store.adjust_balance(ctx.guild.id, target.id, fine)
                await ctx.reply(
                    f"🚨 **დაგიჭირეს!** {target.mention}-მ შეგნიშნა და კომპენსაციად გადაუხადე **`{fine:,}{CURRENCY}`**!"
                )

        @self.command(name="rich", aliases=["top", "მდიდრები", "lb"])
        @commands.guild_only()
        async def rich_cmd(ctx: commands.Context) -> None:
            assert ctx.guild is not None
            g_users = self.store.users.get(ctx.guild.id, {})
            if not g_users:
                await ctx.reply("ჯერ არავის აქვს ბალანსი — დაწერე `!daily`!")
                return
            ranked = sorted(g_users.items(), key=lambda kv: kv[1].balance, reverse=True)[:10]
            medals = ["🥇", "🥈", "🥉"]
            lines = []
            for idx, (uid, prof) in enumerate(ranked):
                badge = medals[idx] if idx < 3 else f"`#{idx + 1}`"
                net_sign = "+" if prof.casino_net >= 0 else ""
                lines.append(
                    f"{badge} <@{uid}> — **{prof.balance:,}{CURRENCY}** *(კაზინო: `{net_sign}{prof.casino_net:,}{CURRENCY}`)*"
                )
            embed = discord.Embed(
                title="👑 სერვერის ყველაზე მდიდრები",
                description="\n".join(lines),
                color=0xF1C40F,
            )
            await ctx.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())

        @self.command(name="shop", aliases=["მაღაზია"])
        @commands.guild_only()
        async def shop_cmd(ctx: commands.Context) -> None:
            assert ctx.guild is not None
            today_str = self.now().strftime("%Y-%m-%d")
            stock = self.store.get_shop_stock(ctx.guild.id, today_str)
            embed = discord.Embed(
                title="🛒 სერვერის მაღაზია (დღიური ლიმიტით)",
                description=(
                    "საყიდლად: `!buy <კოდი>` • მარაგი ყოველდღე 00:00-ზე ივსება.\n"
                    "თუ რამე გათავდა, შედი წევრების ბაზარზე (`!market`) ან გაცვალე (`!trade @user`)."
                ),
                color=0x3498DB,
            )
            for key, info in SHOP_ITEMS.items():
                rem = stock.get(key, 0)
                stock_badge = f"მარაგი: `{rem}/{info['daily_stock']}`" if rem > 0 else "🔴 ამოიწურა (`!market`)"
                embed.add_field(
                    name=f"{info['name']} — `{info['price']:,}{CURRENCY}` (`{key}`) • {stock_badge}",
                    value=info["description"],
                    inline=False,
                )

            exclusives = [
                f"{info['name']} (`{k}`) — {info['description']}"
                for k, info in ALL_ITEMS.items()
                if info.get("price") is None
            ]
            embed.add_field(
                name=f"🎁 საიდუმლო სკივრი (`!crate` — `{CRATE_PRICE:,}{CURRENCY}`) • ექსკლუზიური ნივთები:",
                value="\n".join(exclusives),
                inline=False,
            )
            embed.set_footer(text="წევრების ბაზარი: !market • გაყიდვა: !sell <item> <ფასი> • გაცვლა: !trade @user")
            await ctx.send(embed=embed)

        @self.command(name="buy", aliases=["ყიდვა"])
        @commands.guild_only()
        async def buy_cmd(ctx: commands.Context, item_key: str) -> None:
            assert ctx.guild is not None
            today_str = self.now().strftime("%Y-%m-%d")
            ok, err, qty = self.store.buy_from_shop(ctx.guild.id, ctx.author.id, item_key, today_str)
            if not ok:
                await ctx.reply(f"❌ {err}")
                return
            key = item_key.strip().lower()
            info = SHOP_ITEMS[key]
            stock = self.store.get_shop_stock(ctx.guild.id, today_str)
            await ctx.reply(
                f"✅ იყიდე **{info['name']}** `{info['price']:,}{CURRENCY}`-ად! "
                f"(ინვენტარში: `×{qty}` • მაღაზიაში დარჩა: `{stock.get(key, 0)}/{info['daily_stock']}`)"
            )

        @self.command(name="crate", aliases=["სკივრი", "ყუთი"])
        @commands.guild_only()
        async def crate_cmd(ctx: commands.Context) -> None:
            assert ctx.guild is not None
            profile = self.store.get_user(ctx.guild.id, ctx.author.id)
            if profile.balance < CRATE_PRICE:
                await ctx.reply(
                    f"❌ სკივრი ღირს `{CRATE_PRICE:,}{CURRENCY}` (გაქვს `{profile.balance:,}{CURRENCY}`)."
                )
                return
            self.store.adjust_balance(ctx.guild.id, ctx.author.id, -CRATE_PRICE)
            won_key = roll_crate_item()
            qty = self.store.add_item(ctx.guild.id, ctx.author.id, won_key, 1)
            info = ALL_ITEMS[won_key]
            rarity_label, color = RARITY_STYLE.get(info.get("rarity", "common"), ("⚪ ჩვეულებრივი", 0x95A5A6))
            new_bal = self.store.get_user(ctx.guild.id, ctx.author.id).balance

            embed = discord.Embed(
                title=f"🎁 სკივრი გაიხსნა — {info['name']}!",
                description=(
                    f"**იშვიათობა:** {rarity_label}\n"
                    f"**კოდი:** `{won_key}` *(ინვენტარში გაქვს: `×{qty}`)*\n\n"
                    f"{info['description']}\n\n"
                    f"💡 შეგიძლია გაყიდო ბაზარზე (`!sell {won_key} <ფასი>`) ან გაცვალო (`!trade @user {won_key} ...`)!"
                ),
                color=color,
            )
            embed.set_footer(text=f"ბალანსი: {new_bal:,}{CURRENCY} • შანსები: {format_crate_odds()[:180]}")
            await ctx.send(embed=embed)

        # ---- PLAYER MARKETPLACE & P2P TRADE ----
        @self.command(name="market", aliases=["ბაზარი", "ah"])
        @commands.guild_only()
        async def market_cmd(ctx: commands.Context) -> None:
            assert ctx.guild is not None
            mlist = self.store.market.get(ctx.guild.id, [])
            if not mlist:
                await ctx.reply(
                    "🏪 წევრების ბაზარი ჯერ ცარიელია!\n"
                    "დადე შენი ნივთი გასაყიდად: `!sell <კოდი> <ფასი>` (მაგ: `!sell shield 1100`)."
                )
                return
            lines = []
            for m in sorted(mlist, key=lambda x: x.price)[:15]:
                info = ALL_ITEMS.get(m.item_key)
                if info is None:
                    continue
                rarity_badge = " 💎" if info.get("rarity") == "rare" else (" 🌟" if info.get("rarity") == "epic" else "")
                lines.append(
                    f"`#{m.id}` {info['name']}{rarity_badge} (`{m.item_key}`) — "
                    f"**{m.price:,}{CURRENCY}** • გამყიდველი: <@{m.seller_id}>"
                )
            embed = discord.Embed(
                title="🏪 წევრების ბაზარი (P2P Market)",
                description="\n".join(lines),
                color=0x2ECC71,
            )
            embed.set_footer(text="ყიდვა: !buyitem <id> • გაყიდვა: !sell <item> <ფასი> • გაუქმება: !cancelsell <id>")
            await ctx.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())

        @self.command(name="sell", aliases=["გაყიდვა"])
        @commands.guild_only()
        async def sell_cmd(ctx: commands.Context, item_key: str, price: int) -> None:
            assert ctx.guild is not None
            listing, err = self.store.create_listing(ctx.guild.id, ctx.author.id, item_key, price, self.now())
            if listing is None:
                await ctx.reply(f"❌ {err}")
                return
            info = ALL_ITEMS[listing.item_key]
            await ctx.reply(
                f"🏷️ დაიდო ბაზარზე `#{listing.id}`: **{info['name']}** (`{listing.item_key}`) — "
                f"**{listing.price:,}{CURRENCY}**!\n"
                f"სხვები იყიდიან `!buyitem {listing.id}`-ით, გასაუქმებლად: `!cancelsell {listing.id}`."
            )

        @self.command(name="buyitem", aliases=["mbuy", "ბაზრიდანყიდვა"])
        @commands.guild_only()
        async def buyitem_cmd(ctx: commands.Context, listing_id: int) -> None:
            assert ctx.guild is not None
            ok, err, listing = self.store.buy_listing(ctx.guild.id, listing_id, ctx.author.id)
            if not ok or listing is None:
                await ctx.reply(f"❌ {err}")
                return
            info = ALL_ITEMS[listing.item_key]
            await ctx.reply(
                f"🤝 {ctx.author.mention}-მ იყიდა **{info['name']}** (`{listing.item_key}`) "
                f"**{listing.price:,}{CURRENCY}**-ად <@{listing.seller_id}>-სგან!",
                allowed_mentions=discord.AllowedMentions.none(),
            )

        @self.command(name="cancelsell", aliases=["unsell", "გაუქმებაბაზრის"])
        @commands.guild_only()
        async def cancelsell_cmd(ctx: commands.Context, listing_id: int) -> None:
            assert ctx.guild is not None
            is_admin = isinstance(ctx.author, discord.Member) and ctx.author.guild_permissions.administrator
            ok, err, listing = self.store.cancel_listing(ctx.guild.id, listing_id, ctx.author.id, is_admin=is_admin)
            if not ok or listing is None:
                await ctx.reply(f"❌ {err}")
                return
            info = ALL_ITEMS[listing.item_key]
            await ctx.reply(
                f"↩️ განცხადება `#{listing.id}` გაუქმდა — **{info['name']}** დაბრუნდა ინვენტარში."
            )

        @self.command(name="trade", aliases=["გაცვლა", "ვაჭრობა"])
        @commands.guild_only()
        async def trade_cmd(
            ctx: commands.Context,
            target: discord.Member,
            offer_item_raw: str,
            want_raw: str,
        ) -> None:
            assert ctx.guild is not None
            if target.bot or target.id == ctx.author.id:
                await ctx.reply("❌ საკუთარ თავთან ან ბოტთან ვერ ივაჭრებ.")
                return

            offer_item = offer_item_raw.strip().lower()
            if offer_item not in ALL_ITEMS:
                keys_str = ", ".join(f"`{k}`" for k in ALL_ITEMS)
                await ctx.reply(f"❌ უცნობი ნივთი `{offer_item}`. კოდები: {keys_str}")
                return

            sender_prof = self.store.get_user(ctx.guild.id, ctx.author.id)
            if sender_prof.items.get(offer_item, 0) <= 0:
                await ctx.reply(f"❌ ინვენტარში არ გაქვს **{ALL_ITEMS[offer_item]['name']}** (`{offer_item}`).")
                return

            cleaned_want = want_raw.strip().lower().replace(",", "").replace("_", "").replace(CURRENCY, "")
            ask_coins: Optional[int] = None
            ask_item: Optional[str] = None

            if cleaned_want.isdigit():
                ask_coins = int(cleaned_want)
                if ask_coins < 1:
                    await ctx.reply("❌ ფასი მინიმუმ `1₾` უნდა იყოს.")
                    return
                recv_bal = self.store.get_user(ctx.guild.id, target.id).balance
                if recv_bal < ask_coins:
                    await ctx.reply(
                        f"❌ {target.display_name}-ს არ ჰყოფნის `{ask_coins:,}{CURRENCY}` (აქვს `{recv_bal:,}{CURRENCY}`)."
                    )
                    return
            elif cleaned_want in ALL_ITEMS:
                ask_item = cleaned_want
                recv_prof = self.store.get_user(ctx.guild.id, target.id)
                if recv_prof.items.get(ask_item, 0) <= 0:
                    await ctx.reply(
                        f"❌ {target.display_name}-ს ინვენტარში არ აქვს **{ALL_ITEMS[ask_item]['name']}** (`{ask_item}`)."
                    )
                    return
            else:
                await ctx.reply(
                    "❌ მესამე არგუმენტი უნდა იყოს ფასი ან ნივთის კოდი.\n"
                    "მაგ: `!trade @user shield 1200` (ფულზე) ან `!trade @user lawyer shield` (ბარტერი)."
                )
                return

            view = TradeOfferView(
                store=self.store,
                guild_id=ctx.guild.id,
                sender=ctx.author,
                receiver=target,
                offer_item=offer_item,
                ask_coins=ask_coins,
                ask_item=ask_item,
            )
            msg = await ctx.send(
                content=target.mention,
                embed=view.build_offer_embed(),
                view=view,
            )
            view.message = msg

        @self.command(name="setnick", aliases=["ნიკი"])
        @commands.guild_only()
        async def setnick_cmd(ctx: commands.Context, target: discord.Member, *, new_nick: str) -> None:
            assert ctx.guild is not None
            profile = self.store.get_user(ctx.guild.id, ctx.author.id)
            if profile.items.get("nick", 0) <= 0:
                await ctx.reply("❌ ნიკნეიმის ბილეთი არ გაქვს! იყიდე მაღაზიაში: `!buy nick`.")
                return
            cleaned_nick = new_nick.strip()
            if not (1 <= len(cleaned_nick) <= 32):
                await ctx.reply("❌ ნიკნეიმი უნდა იყოს 1-დან 32 სიმბოლომდე.")
                return
            ok, reason = _can_bot_moderate(ctx.guild, target, "manage_nicknames")
            if not ok:
                await ctx.reply(f"❌ {reason} *(ბილეთი არ დახარჯულა)*")
                return
            try:
                await target.edit(nick=cleaned_nick, reason=f"!setnick by {ctx.author}")
            except discord.HTTPException:
                await ctx.reply("❌ ნიკნეიმის შეცვლა ვერ მოხერხდა *(ბილეთი არ დახარჯულა)*.")
                return
            self.store.consume_item(ctx.guild.id, ctx.author.id, "nick")
            await ctx.reply(f"🏷️ {target.mention}-ს ნიკნეიმი შეიცვალა → **`{cleaned_nick}`**!")

        async def _execute_jail(
            ctx: commands.Context,
            target: discord.Member,
            item_key: str,
            minutes: int,
        ) -> None:
            assert ctx.guild is not None
            if target.id == ctx.author.id:
                await ctx.reply("❌ საკუთარ თავს ციხეში ვერ ჩასვამ.")
                return
            profile = self.store.get_user(ctx.guild.id, ctx.author.id)
            if profile.items.get(item_key, 0) <= 0:
                hint = "`!buy jail`" if item_key == "jail" else "`!crate` ან `!market`"
                await ctx.reply(f"❌ **{ALL_ITEMS[item_key]['name']}** არ გაქვს! იშოვე: {hint}.")
                return
            ok, reason = _can_bot_moderate(ctx.guild, target, "moderate_members")
            if not ok:
                await ctx.reply(f"❌ {reason} *(ბილეთი არ დახარჯულა)*")
                return

            # 1) Check Reflect Mirror (bounces timeout back onto attacker!)
            if self.store.consume_item(ctx.guild.id, target.id, "reflect"):
                self.store.consume_item(ctx.guild.id, ctx.author.id, item_key)
                bounced = False
                if isinstance(ctx.author, discord.Member):
                    can_bounce, _ = _can_bot_moderate(ctx.guild, ctx.author, "moderate_members")
                    if can_bounce:
                        try:
                            await ctx.author.timeout(timedelta(minutes=1), reason=f"Reflected {item_key} by {target}")
                            bounced = True
                        except discord.HTTPException:
                            bounced = False
                if bounced:
                    await ctx.reply(
                        f"🪞 **{target.mention}-ის სარკემ ციხის ბილეთი უკან აისხლიტა!**\n"
                        f"🔨 {ctx.author.mention} თვითონ წავიდა **1-წუთიან ციხეში**!"
                    )
                else:
                    await ctx.reply(
                        f"🪞 **{target.mention}-ის სარკემ ციხის ბილეთი გაანადგურა!** timeout დაიბლოკა."
                    )
                return

            # 2) Check Shield (blocks timeout completely!)
            if self.store.consume_item(ctx.guild.id, target.id, "shield"):
                self.store.consume_item(ctx.guild.id, ctx.author.id, item_key)
                await ctx.reply(
                    f"🛡️ **{target.mention}-ის დაცვის ფარმა {minutes}-წუთიანი ციხე დაბლოკა!**\n"
                    f"ბილეთი დაიხარჯა, timeout კი გაუქმდა."
                )
                return

            try:
                await target.timeout(timedelta(minutes=minutes), reason=f"!{item_key} ticket by {ctx.author}")
            except discord.HTTPException:
                await ctx.reply("❌ timeout-ის დადება ვერ მოხერხდა *(ბილეთი არ დახარჯულა)*.")
                return
            self.store.consume_item(ctx.guild.id, ctx.author.id, item_key)
            await ctx.reply(
                f"🔨 {target.mention} გაიგზავნა **{minutes}-წუთიან ციხეში** {ctx.author.mention}-ის ბილეთით!"
            )

        @self.command(name="jail", aliases=["ციხე"])
        @commands.guild_only()
        async def jail_cmd(ctx: commands.Context, target: discord.Member) -> None:
            await _execute_jail(ctx, target, "jail", 1)

        @self.command(name="superjail", aliases=["ვიპციხე"])
        @commands.guild_only()
        async def superjail_cmd(ctx: commands.Context, target: discord.Member) -> None:
            await _execute_jail(ctx, target, "superjail", 5)

        # ---- CASINO & DUELS & BETS ----
        @self.command(name="bj", aliases=["blackjack", "ბლექჯეკი"])
        @commands.guild_only()
        async def blackjack_cmd(ctx: commands.Context, bet_raw: str) -> None:
            assert ctx.guild is not None
            profile = self.store.get_user(ctx.guild.id, ctx.author.id)
            bet, err = parse_bet_amount(bet_raw, profile.balance)
            if bet is None:
                await ctx.reply(f"❌ {err}")
                return

            self.store.adjust_balance(ctx.guild.id, ctx.author.id, -bet)
            view = BlackjackView(self.store, ctx.guild.id, ctx.author, bet)

            if hand_value(view.player_hand) == 21:
                embed = view.settle(natural_check=True)
                await ctx.send(embed=embed, view=view)
                return

            msg = await ctx.send(embed=view.build_embed(), view=view)
            view.message = msg

        @self.command(name="rl", aliases=["roulette", "რულეტკა"])
        @commands.guild_only()
        async def roulette_cmd(ctx: commands.Context, bet_raw: str, choice: str) -> None:
            assert ctx.guild is not None
            profile = self.store.get_user(ctx.guild.id, ctx.author.id)
            bet, err = parse_bet_amount(bet_raw, profile.balance)
            if bet is None:
                await ctx.reply(f"❌ {err}")
                return
            parsed = parse_roulette_choice(choice)
            if parsed is None:
                await ctx.reply(
                    "❌ აირჩიე: `წითელი`/`red`, `შავი`/`black`, `მწვანე`/`green`, `ლუწი`/`even`, `კენტი`/`odd` ან რიცხვი `0-36`."
                )
                return

            choice_type, choice_val = parsed
            self.store.adjust_balance(ctx.guild.id, ctx.author.id, -bet)
            rolled = random.randint(0, 36)
            _, dot = roulette_color(rolled)
            payout = evaluate_roulette(choice_type, choice_val, rolled, bet)

            if payout > 0:
                profit = payout - bet
                self.store.adjust_balance(ctx.guild.id, ctx.author.id, payout)
                self.store.record_casino_result(ctx.guild.id, ctx.author.id, profit)
                lucky_bonus = self.store.apply_lucky_bonus(ctx.guild.id, ctx.author.id, profit)
                lucky_txt = f"\n🍀 *იღბლიანმა თილისმამ მოგებას **+{lucky_bonus:,}{CURRENCY}** დაამატა!*" if lucky_bonus > 0 else ""
                new_bal = self.store.get_user(ctx.guild.id, ctx.author.id).balance
                embed = discord.Embed(
                    title=f"🎡 რულეტკა — დაჯდა {dot} **{rolled}**!",
                    description=f"🏆 მოიგე **+{profit:,}{CURRENCY}** (სულ დაგერიცხა `{payout:,}{CURRENCY}`)!{lucky_txt}",
                    color=0x57F287,
                )
            else:
                new_bal = self.store.get_user(ctx.guild.id, ctx.author.id).balance
                self.store.record_casino_result(ctx.guild.id, ctx.author.id, -bet)
                embed = discord.Embed(
                    title=f"🎡 რულეტკა — დაჯდა {dot} **{rolled}**!",
                    description=f"💀 წააგე `{bet:,}{CURRENCY}`.",
                    color=0xED4245,
                )
            embed.set_footer(text=f"{ctx.author.display_name} • ბალანსი: {new_bal:,}{CURRENCY}")
            await ctx.send(embed=embed)

        @self.command(name="cf", aliases=["coinflip", "მონეტა"])
        @commands.guild_only()
        async def coinflip_cmd(ctx: commands.Context, bet_raw: str, side: str = "heads") -> None:
            assert ctx.guild is not None
            profile = self.store.get_user(ctx.guild.id, ctx.author.id)
            bet, err = parse_bet_amount(bet_raw, profile.balance)
            if bet is None:
                await ctx.reply(f"❌ {err}")
                return
            chosen = parse_coin_side(side)
            if chosen is None:
                await ctx.reply("❌ აირჩიე `არიოლი` (`heads`) ან `რეშკა` (`tails`).")
                return

            self.store.adjust_balance(ctx.guild.id, ctx.author.id, -bet)
            landed = random.choice(["heads", "tails"])
            landed_ka = "არიოლი 🪙" if landed == "heads" else "რეშკა 🪙"

            if landed == chosen:
                self.store.adjust_balance(ctx.guild.id, ctx.author.id, bet * 2)
                self.store.record_casino_result(ctx.guild.id, ctx.author.id, bet)
                lucky_bonus = self.store.apply_lucky_bonus(ctx.guild.id, ctx.author.id, bet)
                lucky_txt = f"\n🍀 *იღბლიანმა თილისმამ მოგებას **+{lucky_bonus:,}{CURRENCY}** დაამატა!*" if lucky_bonus > 0 else ""
                new_bal = self.store.get_user(ctx.guild.id, ctx.author.id).balance
                embed = discord.Embed(
                    title=f"🪙 მონეტა — დაჯდა {landed_ka}",
                    description=f"🎉 მოიგე **+{bet:,}{CURRENCY}**!{lucky_txt}",
                    color=0x57F287,
                )
            else:
                new_bal = self.store.get_user(ctx.guild.id, ctx.author.id).balance
                self.store.record_casino_result(ctx.guild.id, ctx.author.id, -bet)
                embed = discord.Embed(
                    title=f"🪙 მონეტა — დაჯდა {landed_ka}",
                    description=f"💀 წააგე `{bet:,}{CURRENCY}`.",
                    color=0xED4245,
                )
            embed.set_footer(text=f"{ctx.author.display_name} • ბალანსი: {new_bal:,}{CURRENCY}")
            await ctx.send(embed=embed)

        @self.command(name="duel", aliases=["დუელი"])
        @commands.guild_only()
        async def duel_cmd(ctx: commands.Context, opponent: discord.Member, bet_raw: str) -> None:
            assert ctx.guild is not None
            if opponent.bot or opponent.id == ctx.author.id:
                await ctx.reply("❌ საკუთარ თავს ან ბოტს დუელში ვერ გამოიწვევ.")
                return
            c_bal = self.store.get_user(ctx.guild.id, ctx.author.id).balance
            bet, err = parse_bet_amount(bet_raw, c_bal)
            if bet is None:
                await ctx.reply(f"❌ {err}")
                return
            o_bal = self.store.get_user(ctx.guild.id, opponent.id).balance
            if o_bal < bet:
                await ctx.reply(
                    f"❌ {opponent.display_name}-ს არ ჰყოფნის `{bet:,}{CURRENCY}` (აქვს `{o_bal:,}{CURRENCY}`)."
                )
                return

            view = DuelView(self.store, ctx.guild.id, ctx.author, opponent, bet)
            msg = await ctx.send(
                content=opponent.mention,
                embed=view.build_challenge_embed(),
                view=view,
            )
            view.message = msg

        @self.command(name="bet", aliases=["ფსონი"])
        @commands.guild_only()
        async def bet_cmd(ctx: commands.Context, *, question: str) -> None:
            assert ctx.guild is not None
            cleaned = question.strip()
            if len(cleaned) < 4:
                await ctx.reply("❌ კითხვა ძალიან მოკლეა — მაგ: `!bet დააგვიანებს თუ არა ნიკა დღეს?`")
                return
            market = self.store.create_prediction(
                guild_id=ctx.guild.id,
                channel_id=ctx.channel.id,
                creator_id=ctx.author.id,
                question=cleaned,
                now=self.now(),
            )
            view = PredictionView(self.store, ctx.guild.id, market.id)
            await ctx.send(embed=build_prediction_embed(market), view=view)

        @self.command(name="betin")
        @commands.guild_only()
        async def betin_cmd(ctx: commands.Context, market_id: int, side_raw: str, amount_raw: str) -> None:
            assert ctx.guild is not None
            side = _parse_yes_no_side(side_raw)
            if side is None:
                await ctx.reply("❌ მხარე მიუთითე როგორც `კი` (`yes`) ან `არა` (`no`).")
                return
            bal = self.store.get_user(ctx.guild.id, ctx.author.id).balance
            amount, err = parse_bet_amount(amount_raw, bal)
            if amount is None:
                await ctx.reply(f"❌ {err}")
                return
            ok, place_err = self.store.place_prediction_bet(
                guild_id=ctx.guild.id,
                market_id=market_id,
                user_id=ctx.author.id,
                side=side,
                amount=amount,
            )
            if not ok:
                await ctx.reply(f"❌ {place_err}")
                return
            market = self.store.get_prediction(ctx.guild.id, market_id)
            side_ka = "✅ კი" if side == "yes" else "❌ არა"
            assert market is not None
            await ctx.reply(
                f"🎟️ დაიდო **`{amount:,}{CURRENCY}`** ფსონზე `#{market_id}` ({side_ka})! "
                f"საერთო ბანკი: `{market.total_pool:,}{CURRENCY}`."
            )

        @self.command(name="betclose")
        @commands.guild_only()
        async def betclose_cmd(ctx: commands.Context, market_id: int, result_raw: str) -> None:
            assert ctx.guild is not None
            market = self.store.get_prediction(ctx.guild.id, market_id)
            if market is None:
                await ctx.reply(f"❌ ფსონი `#{market_id}` ვერ მოიძებნა.")
                return
            is_admin = isinstance(ctx.author, discord.Member) and ctx.author.guild_permissions.administrator
            if ctx.author.id != market.creator_id and not is_admin:
                await ctx.reply("🚫 ფსონის დახურვა მხოლოდ შემქმნელს ან Administrator-ს შეუძლია.")
                return

            cleaned = result_raw.strip().lower()
            if cleaned in {"cancel", "refund", "გაუქმება"}:
                winner: Optional[str] = None
            else:
                winner = _parse_yes_no_side(cleaned)
                if winner is None:
                    await ctx.reply("❌ მიუთითე `კი`, `არა` ან `გაუქმება`.")
                    return

            ok, err, payouts = self.store.resolve_prediction(ctx.guild.id, market_id, winner)
            if not ok:
                await ctx.reply(f"❌ {err}")
                return
            await ctx.send(embed=build_prediction_embed(market, payouts=payouts))

        @self.command(name="bets", aliases=["ფსონები"])
        @commands.guild_only()
        async def bets_cmd(ctx: commands.Context) -> None:
            assert ctx.guild is not None
            open_markets = [
                m for m in self.store.predictions.get(ctx.guild.id, []) if m.status == "open"
            ]
            if not open_markets:
                await ctx.reply("📊 ღია ფსონები არ არის — შექმენი ახალი: `!bet <კითხვა>`")
                return
            lines = [
                f"`#{m.id}` **{m.question}** — 💰 `{m.total_pool:,}{CURRENCY}` (✅ `{m.total_yes:,}` / ❌ `{m.total_no:,}`)"
                for m in open_markets[-10:]
            ]
            embed = discord.Embed(
                title="📊 ღია ფსონები",
                description="\n".join(lines),
                color=0x5865F2,
            )
            embed.set_footer(text="მონაწილეობა: !betin <id> <კი|არა> <თანხა>")
            await ctx.send(embed=embed)

        # ---- SERVER COURT (AI JUDGE) ----
        @self.command(name="sue", aliases=["სასამართლო", "ჩივილი"])
        @commands.guild_only()
        async def sue_cmd(ctx: commands.Context, defendant: discord.Member, *, charge: str) -> None:
            assert ctx.guild is not None
            if defendant.bot or defendant.id == ctx.author.id:
                await ctx.reply("❌ საკუთარ თავს ან ბოტს ვერ უჩივლებ.")
                return
            cleaned_charge = charge.strip()
            if len(cleaned_charge) < 3:
                await ctx.reply("❌ ბრალდება ჩაწერე — მაგ: `!sue @user დააგვიანა თამაშზე`")
                return
            if contains_self_harm_signal(cleaned_charge):
                await ctx.reply(SELF_HARM_SUPPORT_MESSAGE, allowed_mentions=discord.AllowedMentions.none())
                return

            now = self.now()
            last_sue = self._sue_user_last_call.get(ctx.author.id)
            if last_sue is not None:
                elapsed = (now - last_sue).total_seconds()
                if elapsed < SUE_COOLDOWN_SECONDS:
                    rem = int(SUE_COOLDOWN_SECONDS - elapsed)
                    await ctx.reply(f"⚖️ შემდეგი სარჩელის შეტანა შეგიძლია `{rem}` წამში.")
                    return

            if ctx.channel.id in self._active_trials:
                await ctx.reply("⚖️ ამ არხში უკვე მიმდინარეობს სასამართლო სხდომა — დაელოდე განაჩენს!")
                return

            self._sue_user_last_call[ctx.author.id] = now
            self._active_trials.add(ctx.channel.id)

            is_sg_defendant = self.scapegoat_user_id is not None and defendant.id == self.scapegoat_user_id

            async def _judge_cb(
                c_charge: str,
                c_verdict: str,
                c_guilty: int,
                c_not_guilty: int,
                c_fine: int,
                c_lawyer: bool,
            ) -> Optional[str]:
                try:
                    return await self._generate_judge_comment(
                        requester_id=ctx.author.id,
                        charge=c_charge,
                        verdict=c_verdict,
                        guilty_votes=c_guilty,
                        not_guilty_votes=c_not_guilty,
                        fine=c_fine,
                        used_lawyer=c_lawyer,
                        is_scapegoat_defendant=is_sg_defendant,
                    )
                finally:
                    self._active_trials.discard(ctx.channel.id)

            view = CourtTrialView(
                store=self.store,
                guild_id=ctx.guild.id,
                plaintiff=ctx.author,
                defendant=defendant,
                charge=cleaned_charge,
                date_str=now.strftime("%Y-%m-%d"),
                judge_callback=_judge_cb,
                scapegoat_id=self.scapegoat_user_id,
                scapegoat_name=self.scapegoat_name,
                timeout=60.0,
            )
            try:
                msg = await ctx.send(
                    content=f"⚖️ {defendant.mention}, შენზე საჩივარი შემოვიდა!",
                    embed=view.build_trial_embed(),
                    view=view,
                )
                view.message = msg
            except Exception:
                self._active_trials.discard(ctx.channel.id)
                raise

        @self.command(name="cases", aliases=["საქმეები"])
        @commands.guild_only()
        async def cases_cmd(ctx: commands.Context) -> None:
            assert ctx.guild is not None
            clist = self.store.cases.get(ctx.guild.id, [])
            if not clist:
                await ctx.reply("⚖️ სასამართლო არქივი ჯერ ცარიელია — გახსენი საქმე: `!sue @user <ბრალდება>`")
                return
            lines = []
            for case in reversed(clist[-8:]):
                badge = "🔨 დამნაშავე" if case.verdict == "guilty" else "🕊️ გამართლდა"
                lines.append(
                    f"`#{case.id}` ({case.date}) {badge} • <@{case.defendant_id}> "
                    f"(მოსარჩელე <@{case.plaintiff_id}>) — *{case.charge[:80]}* "
                    f"[`{case.guilty_votes}:{case.not_guilty_votes}`, `{case.fine:,}{CURRENCY}`]"
                )
            embed = discord.Embed(
                title="⚖️ ბოლო სასამართლო საქმეები",
                description="\n".join(lines),
                color=0xE67E22,
            )
            await ctx.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())

        # ---- SCAPEGOAT (!blame) & ASSEMBLY TICKET (!asm) ----
        @self.command(name="blame", aliases=["დაისაჯოს", "იკოლოზი", "დაბრალება"])
        @commands.guild_only()
        async def blame_cmd(ctx: commands.Context, *, reason: str = "") -> None:
            assert ctx.guild is not None
            if not self.scapegoat_user_id:
                await ctx.reply("ℹ️ განტევების ვაცი გამორთულია (`SCAPEGOAT_USER_ID`).")
                return
            now = self.now()
            last_call = self._blame_user_last_call.get(ctx.author.id)
            if last_call is not None:
                elapsed = (now - last_call).total_seconds()
                if elapsed < BLAME_COOLDOWN_SECONDS:
                    rem = max(1, int(BLAME_COOLDOWN_SECONDS - elapsed))
                    await ctx.reply(f"⏳ ცოტა ამოასუნთქე {self.scapegoat_name} — შემდეგი `!blame` `{rem}` წამში.")
                    return

            cleaned_reason = reason.strip() or random.choice(DEFAULT_BLAME_REASONS)
            if contains_self_harm_signal(cleaned_reason):
                await ctx.reply(SELF_HARM_SUPPORT_MESSAGE, allowed_mentions=discord.AllowedMentions.none())
                return

            self._blame_user_last_call[ctx.author.id] = now
            blame_num = self.store.record_scapegoat_blame(ctx.guild.id)
            view = BlameOrderView(
                store=self.store,
                guild_id=ctx.guild.id,
                accuser=ctx.author,
                scapegoat_id=self.scapegoat_user_id,
                scapegoat_name=self.scapegoat_name,
                reason=cleaned_reason,
                punishment=pick_asm_punishment(),
                blame_number=blame_num,
            )
            msg = await ctx.send(
                embed=view.build_embed(),
                view=view,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            view.message = msg

        @self.command(name="asm", aliases=["assembly", "ასემბლი"])
        @commands.guild_only()
        async def asm_cmd(ctx: commands.Context, *, project: str = "") -> None:
            assert ctx.guild is not None
            if not self.scapegoat_user_id:
                await ctx.reply("ℹ️ Assembly ბილეთების სამიზნე გამორთულია (`SCAPEGOAT_USER_ID`).")
                return
            now = self.now()
            last_call = self._asm_user_last_call.get(ctx.author.id)
            if last_call is not None:
                elapsed = (now - last_call).total_seconds()
                if elapsed < ASM_COOLDOWN_SECONDS:
                    rem = max(1, int(ASM_COOLDOWN_SECONDS - elapsed))
                    await ctx.reply(f"⏳ ბექლოგი უკვე სავსეა — შემდეგი `!asm` ბილეთი `{rem}` წამში.")
                    return

            cleaned_project = project.strip() or random.choice(DEFAULT_ASM_PROJECTS)
            if contains_self_harm_signal(cleaned_project):
                await ctx.reply(SELF_HARM_SUPPORT_MESSAGE, allowed_mentions=discord.AllowedMentions.none())
                return

            self._asm_user_last_call[ctx.author.id] = now
            ticket_num = self.store.create_asm_ticket_number(ctx.guild.id)
            view = AsmTicketView(
                store=self.store,
                guild_id=ctx.guild.id,
                requester=ctx.author,
                scapegoat_id=self.scapegoat_user_id,
                scapegoat_name=self.scapegoat_name,
                ticket_number=ticket_num,
                project=cleaned_project,
                now_provider=self.now,
            )
            msg = await ctx.send(
                embed=view.build_embed(),
                view=view,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            view.message = msg

        # ---- QUOTE MUSEUM & WHO SAID IT ----
        @self.command(name="quote", aliases=["ციტატა"])
        @commands.guild_only()
        async def quote_cmd(ctx: commands.Context, *, args: str = "") -> None:
            assert ctx.guild is not None
            now_date = self.now().strftime("%Y-%m-%d")

            # Mode 1: Reply to an existing message
            if ctx.message.reference and ctx.message.reference.message_id:
                ref_msg = ctx.message.reference.resolved
                if not isinstance(ref_msg, discord.Message):
                    try:
                        ref_msg = await ctx.channel.fetch_message(ctx.message.reference.message_id)
                    except discord.HTTPException:
                        ref_msg = None
                if ref_msg is None:
                    await ctx.reply("❌ მესიჯის წაკითხვა ვერ მოხერხდა.")
                    return
                if ref_msg.author.bot:
                    await ctx.reply("🤖 ბოტის მესიჯები მუზეუმში არ ინახება.")
                    return
                quote_text = ref_msg.clean_content.strip()
                if not quote_text:
                    await ctx.reply("❌ ამ მესიჯში ტექსტი არ არის.")
                    return

                entry = self.store.add_quote(
                    guild_id=ctx.guild.id,
                    author_id=ref_msg.author.id,
                    author_name=ref_msg.author.display_name,
                    text=quote_text,
                    saved_by=ctx.author.display_name,
                    date_str=now_date,
                    message_url=ref_msg.jump_url,
                )
                await ctx.send(content="✅ ციტატა შეინახა მუზეუმში!", embed=build_quote_embed(entry))
                return

            # Mode 2: Manual `!quote @user <text>`
            if not ctx.message.mentions:
                await ctx.reply(
                    "❓ გამოყენება: უპასუხე (Reply) მესიჯს `!quote`-ით, ან დაწერე `!quote @user ციტატის ტექსტი`."
                )
                return
            target = ctx.message.mentions[0]
            if target.bot:
                await ctx.reply("🤖 ბოტის ციტატები მუზეუმში არ ინახება.")
                return
            cleaned_text = re.sub(rf"<@!?{target.id}>", "", args).strip().strip('"\'«»')
            if not cleaned_text:
                await ctx.reply("❌ ციტატის ტექსტი ცარიელია.")
                return

            entry = self.store.add_quote(
                guild_id=ctx.guild.id,
                author_id=target.id,
                author_name=target.display_name,
                text=cleaned_text,
                saved_by=ctx.author.display_name,
                date_str=now_date,
            )
            await ctx.send(content="✅ ციტატა შეინახა მუზეუმში!", embed=build_quote_embed(entry))

        @self.command(name="q", aliases=["randomquote", "ციტ"])
        @commands.guild_only()
        async def random_quote_cmd(ctx: commands.Context, quote_id: Optional[int] = None) -> None:
            assert ctx.guild is not None
            qlist = self.store.quotes.get(ctx.guild.id, [])
            if not qlist:
                await ctx.reply("📜 მუზეუმი ჯერ ცარიელია — უპასუხე მესიჯს `!quote`-ით!")
                return
            if quote_id is not None:
                entry = next((q for q in qlist if q.id == quote_id), None)
                if entry is None:
                    await ctx.reply(f"❌ ციტატა `#{quote_id}` ვერ მოიძებნა.")
                    return
            else:
                entry = random.choice(qlist)
            await ctx.send(embed=build_quote_embed(entry), allowed_mentions=discord.AllowedMentions.none())

        @self.command(name="quotes", aliases=["ციტატები"])
        @commands.guild_only()
        async def quotes_list_cmd(ctx: commands.Context, page: int = 1) -> None:
            assert ctx.guild is not None
            qlist = list(reversed(self.store.quotes.get(ctx.guild.id, [])))
            if not qlist:
                await ctx.reply("📜 მუზეუმი ჯერ ცარიელია — დაამატე `!quote`-ით!")
                return
            per_page = 8
            total_pages = max(1, (len(qlist) + per_page - 1) // per_page)
            page = max(1, min(page, total_pages))
            chunk = qlist[(page - 1) * per_page : page * per_page]
            lines = [
                f"`#{q.id}` *\"{q.text[:90]}{'…' if len(q.text) > 90 else ''}\"* — **{q.author_name}**"
                for q in chunk
            ]
            embed = discord.Embed(
                title=f"📜 ციტატების მუზეუმი (გვერდი {page}/{total_pages})",
                description="\n".join(lines),
                color=0xF1C40F,
            )
            embed.set_footer(text=f"სულ {len(qlist)} ციტატა • ნახვა: !q <id> • თამაში: !who")
            await ctx.send(embed=embed)

        @self.command(name="who", aliases=["ვინთქვა"])
        @commands.guild_only()
        async def who_cmd(ctx: commands.Context) -> None:
            assert ctx.guild is not None
            qlist = self.store.quotes.get(ctx.guild.id, [])
            picked = pick_who_said_it_round(qlist)
            if picked is None:
                await ctx.reply(
                    "📜 თამაშისთვის საჭიროა მინიმუმ **2 სხვადასხვა ადამიანის** ციტატა! "
                    "დაამატე მესიჯზე Reply-ით (`!quote`)."
                )
                return
            quote, candidates = picked
            view = WhoSaidItView(self.store, ctx.guild.id, quote, candidates)
            msg = await ctx.send(embed=view.build_question_embed(), view=view)
            view.message = msg

        # ---- AI (!ask, !aiusage) & ADMIN ----
        @self.command(name="ask", aliases=["ai", "ბოტ"])
        @commands.guild_only()
        async def ask_cmd(ctx: commands.Context, *, question: str) -> None:
            if contains_self_harm_signal(question):
                await ctx.reply(SELF_HARM_SUPPORT_MESSAGE, allowed_mentions=discord.AllowedMentions.none())
                return
            if self.deepseek is None or not self.deepseek.is_configured:
                await ctx.reply("🤖 DeepSeek AI გამორთულია (`.env`-ში `DEEPSEEK_API_KEY` არ არის მითითებული).")
                return

            now = self.now()
            last_call = self._ai_user_last_call.get(ctx.author.id)
            if last_call is not None and self.ai_user_cooldown_seconds > 0:
                elapsed = (now - last_call).total_seconds()
                if elapsed < self.ai_user_cooldown_seconds:
                    rem = max(1, int(self.ai_user_cooldown_seconds - elapsed))
                    await ctx.reply(f"⏳ დაელოდე `{rem}` წამი შემდეგ `!ask`-ამდე.")
                    return

            ok, reason = self.store.can_use_ai(
                now=now,
                daily_limit=self.ai_daily_token_limit,
                monthly_limit=self.ai_monthly_token_limit,
                user_id=ctx.author.id,
                user_daily_req_limit=self.ai_user_daily_request_limit,
                user_daily_token_limit=self.ai_user_daily_token_limit,
            )
            if not ok:
                await ctx.reply(f"🚫 {reason}")
                return

            self._ai_user_last_call[ctx.author.id] = now
            async with ctx.typing():
                result = await self.deepseek.generate_reply(
                    prompt_text=f"{ctx.author.display_name}: {question.strip()}",
                    mode="chat",
                )
            if result is None or not result.text:
                await ctx.reply("❌ DeepSeek API დროებით მიუწვდომელია.")
                return

            self.store.record_ai_usage(now, result.total_tokens, user_id=ctx.author.id)
            await ctx.reply(result.text, allowed_mentions=discord.AllowedMentions.none())

        @self.command(name="aiusage", aliases=["aistats", "aiusers"])
        @commands.guild_only()
        async def aiusage_cmd(ctx: commands.Context) -> None:
            now = self.now()
            if self.store.ai_usage.rollover(now):
                self.store.save()
            u = self.store.ai_usage
            enabled = self.deepseek is not None and self.deepseek.is_configured
            model_name = self.deepseek.model if enabled and self.deepseek else "გამორთულია"

            embed = discord.Embed(
                title="🤖 DeepSeek AI სტატისტიკა",
                color=0x5865F2 if enabled else 0x95A5A6,
            )
            embed.add_field(name="მოდელი", value=f"`{model_name}`", inline=True)
            embed.add_field(
                name=f"დღეს ({u.day})",
                value=f"`{u.day_tokens:,}` / `{self.ai_daily_token_limit:,}` ტოკ. ({u.day_requests} მოთხ.)",
                inline=True,
            )
            embed.add_field(
                name=f"თვეში ({u.month})",
                value=f"`{u.month_tokens:,}` / `{self.ai_monthly_token_limit:,}` ტოკ. ({u.month_requests} მოთხ.)",
                inline=True,
            )
            embed.add_field(
                name="წევრის დღიური ლიმიტი",
                value=f"`{self.ai_user_daily_request_limit}` მოთხოვნა • `{self.ai_user_daily_token_limit:,}` ტოკენი",
                inline=False,
            )

            if u.user_day_requests:
                top_users = sorted(
                    u.user_day_requests.items(),
                    key=lambda kv: (kv[1], u.user_day_tokens.get(kv[0], 0)),
                    reverse=True,
                )[:10]
                lines = [
                    f"<@{uid}> — **{reqs}** მოთხოვნა (`{u.user_day_tokens.get(uid, 0):,}` ტოკ.)"
                    for uid, reqs in top_users
                ]
                embed.add_field(name="👥 დღევანდელი მომხმარებლები", value="\n".join(lines), inline=False)
            else:
                embed.add_field(name="👥 დღევანდელი მომხმარებლები", value="*დღეს ჯერ არავის გამოუყენებია*", inline=False)

            await ctx.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())

        @self.command(name="recapnow")
        @commands.guild_only()
        @commands.has_permissions(administrator=True)
        async def recapnow_cmd(ctx: commands.Context) -> None:
            assert ctx.guild is not None
            sent = await self.run_daily_recap(guild_id=ctx.guild.id)
            if sent == 0:
                await ctx.reply("ℹ️ დღეს ამ სერვერზე დასაჯამებელი აქტივობა ჯერ არ დაგროვილა.")


def build_bot_from_env() -> FriendBotV2:
    load_dotenv()
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    deepseek = (
        DeepSeekClient(
            api_key=api_key,
            model=os.getenv("DEEPSEEK_MODEL", DEFAULT_DEEPSEEK_MODEL).strip() or DEFAULT_DEEPSEEK_MODEL,
            base_url=os.getenv("DEEPSEEK_BASE_URL", DEFAULT_DEEPSEEK_BASE_URL).strip() or DEFAULT_DEEPSEEK_BASE_URL,
            max_output_tokens=_parse_int_env("DEEPSEEK_MAX_OUTPUT_TOKENS", 120),
        )
        if api_key
        else None
    )
    return FriendBotV2(
        announce_hour=_parse_int_env("ANNOUNCE_HOUR", 23),
        announce_minute=_parse_int_env("ANNOUNCE_MINUTE", 59),
        tz_name=os.getenv("TIMEZONE", "Asia/Tbilisi").strip() or "Asia/Tbilisi",
        announce_channel_id=_parse_optional_int_env("ANNOUNCE_CHANNEL_ID"),
        deepseek=deepseek,
        ai_daily_token_limit=_parse_int_env("DEEPSEEK_DAILY_TOKEN_LIMIT", 50_000),
        ai_monthly_token_limit=_parse_int_env("DEEPSEEK_MONTHLY_TOKEN_LIMIT", 500_000),
        ai_user_daily_request_limit=_parse_int_env("DEEPSEEK_USER_DAILY_REQUEST_LIMIT", 12),
        ai_user_daily_token_limit=_parse_int_env("DEEPSEEK_USER_DAILY_TOKEN_LIMIT", 4_000),
        ai_user_cooldown_seconds=_parse_int_env("DEEPSEEK_USER_COOLDOWN_SECONDS", 15),
        scapegoat_user_id=_parse_int_env("SCAPEGOAT_USER_ID", DEFAULT_SCAPEGOAT_USER_ID),
        scapegoat_name=os.getenv("SCAPEGOAT_NAME", DEFAULT_SCAPEGOAT_NAME).strip() or DEFAULT_SCAPEGOAT_NAME,
    )


def main() -> None:
    load_dotenv()
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise RuntimeError("DISCORD_TOKEN არ არის მითითებული .env ფაილში!")
    bot = build_bot_from_env()
    bot.run(token)


if __name__ == "__main__":
    main()
