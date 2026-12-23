"""Server Court (AI Judge + Jury Buttons) and Quote Museum ('Who Said It?') views."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from typing import Optional

import discord

from scapegoat_views import pick_asm_punishment
from v2_store import CURRENCY, QuoteEntry, V2Store

JUDGE_SYSTEM_PROMPT = (
    "You are a witty, theatrical, fair Georgian courtroom judge in a friend-group Discord server. "
    "Deliver a funny, punchy 2-sentence verdict commentary in natural colloquial Georgian based on the "
    "charge, jury vote count, and verdict. Stay playful and lighthearted. "
    "Never output @everyone or @here, no markdown headers or bullet lists."
)

GUILTY_FALLBACKS: tuple[str, ...] = (
    "სასამართლომ მოისმინა მტკიცებულებები და დაადგინა: აშკარად დამნაშავეა, აქ სადავო არაფერია! 🔨",
    "ნაფიცი მსაჯულების ვერდიქტი უმკაცრესია — ჩაქუჩი დაერტყა, ჯარიმა გადახდას ექვემდებარება! ⚖️",
    "მტკიცებულებები იმდენად მძიმეა, რომ სერვერის იურიდიული განყოფილებაც გაოგნებულია. განაჩენი ძალაშია! 🔨",
    "დაცვის მხარემ ვერაფერი მოახერხა — სასამართლო ჯარიმას უწესებს და შემდეგ ჯერზე მეტ სიფრთხილეს ურჩევს. ⚖️",
)

NOT_GUILTY_FALLBACKS: tuple[str, ...] = (
    "მტკიცებულებები არასაკმარისია! ბრალდებული გამართლებულია, მოსარჩელეს კი ცრუ საჩივრის ჯარიმა ეკისრება. 🕊️",
    "სასამართლო ადგენს უდანაშაულობას — ტყუილად დაიკავეთ დარბაზი და მოსამართლის დრო! ⚖️",
    "ნაფიცმა მსაჯულებმა ვერ დაინახეს დანაშაული. ბრალდებული თავისუფალია და კომპენსაციასაც იღებს! 🕊️",
    "ბრალდება ჩაფლავდა — მოსარჩელე იხდის მორალური ზიანის ანაზღაურებას. სხდომა დახურულია! 🔨",
)

FALSE_ACCUSATION_FINE = 200
WHO_SAID_IT_REWARD = 150

JudgeCallback = Callable[[str, str, int, int, int, bool], Awaitable[Optional[str]]]


def compute_court_verdict(guilty_votes: int, not_guilty_votes: int) -> str:
    """Presumption of innocence: guilty only if guilty votes strictly outnumber not-guilty votes."""
    return "guilty" if guilty_votes > not_guilty_votes else "not_guilty"


class CourtTrialView(discord.ui.View):
    """Interactive 60-second jury trial with AI Judge verdict."""

    def __init__(
        self,
        store: V2Store,
        guild_id: int,
        plaintiff: discord.abc.User,
        defendant: discord.abc.User,
        charge: str,
        date_str: str,
        judge_callback: Optional[JudgeCallback] = None,
        scapegoat_id: Optional[int] = None,
        scapegoat_name: str = "იკოლოზი",
        timeout: float = 60.0,
    ) -> None:
        super().__init__(timeout=timeout)
        self.store = store
        self.guild_id = guild_id
        self.plaintiff = plaintiff
        self.defendant = defendant
        self.charge = charge.strip()[:220]
        self.date_str = date_str
        self.judge_callback = judge_callback
        self.scapegoat_id = scapegoat_id
        self.scapegoat_name = scapegoat_name
        self.guilty_voters: set[int] = set()
        self.not_guilty_voters: set[int] = set()
        self.finished = False
        self.message: Optional[discord.Message] = None
        self._lock = asyncio.Lock()

    def _disable_all(self) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

    def build_trial_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title="⚖️ სერვერის სასამართლო — სხდომა გახსნილია!",
            description=(
                f"**მოსარჩელე:** {self.plaintiff.mention}\n"
                f"**ბრალდებული:** {self.defendant.mention}\n"
                f"**ბრალდება:** *{self.charge}*"
            ),
            color=0xE67E22,
        )
        embed.add_field(
            name="⚖️ დამნაშავეა",
            value=f"**{len(self.guilty_voters)}** ხმა",
            inline=True,
        )
        embed.add_field(
            name="🕊️ უდანაშაულოა",
            value=f"**{len(self.not_guilty_voters)}** ხმა",
            inline=True,
        )
        embed.set_footer(text="ხმის მიცემა ღიაა 60 წამით • ფრე = უდანაშაულოა • მოსარჩელე/ადმინი ხურავს 🔨 ღილაკით")
        return embed

    async def finalize(self) -> Optional[discord.Embed]:
        async with self._lock:
            if self.finished:
                return None
            self.finished = True
            self._disable_all()
            self.stop()

            guilty_count = len(self.guilty_voters)
            not_guilty_count = len(self.not_guilty_voters)
            verdict = compute_court_verdict(guilty_count, not_guilty_count)

            used_lawyer = False
            if verdict == "guilty":
                base_fine = random.randint(250, 550)
                used_lawyer = self.store.consume_item(self.guild_id, self.defendant.id, "lawyer")
                if used_lawyer:
                    base_fine = max(50, base_fine // 2)
                def_bal = self.store.get_user(self.guild_id, self.defendant.id).balance
                actual_fine = min(base_fine, def_bal)
                if actual_fine > 0:
                    self.store.adjust_balance(self.guild_id, self.defendant.id, -actual_fine)
                    self.store.adjust_balance(self.guild_id, self.plaintiff.id, actual_fine)
            else:
                p_bal = self.store.get_user(self.guild_id, self.plaintiff.id).balance
                actual_fine = min(FALSE_ACCUSATION_FINE, p_bal)
                if actual_fine > 0:
                    self.store.adjust_balance(self.guild_id, self.plaintiff.id, -actual_fine)
                    self.store.adjust_balance(self.guild_id, self.defendant.id, actual_fine)

            judge_comment: Optional[str] = None
            if self.judge_callback is not None:
                try:
                    judge_comment = await self.judge_callback(
                        self.charge,
                        verdict,
                        guilty_count,
                        not_guilty_count,
                        actual_fine,
                        used_lawyer,
                    )
                except Exception:
                    judge_comment = None

            if not judge_comment:
                pool = GUILTY_FALLBACKS if verdict == "guilty" else NOT_GUILTY_FALLBACKS
                judge_comment = random.choice(pool)

            case = self.store.add_court_case(
                guild_id=self.guild_id,
                plaintiff_id=self.plaintiff.id,
                defendant_id=self.defendant.id,
                charge=self.charge,
                guilty_votes=guilty_count,
                not_guilty_votes=not_guilty_count,
                verdict=verdict,
                fine=actual_fine,
                judge_comment=judge_comment,
                date_str=self.date_str,
            )

            if verdict == "guilty":
                color = 0xED4245
                verdict_title = f"🔨 განაჩენი #{case.id} — დამნაშავეა!"
                if actual_fine > 0:
                    money_line = (
                        f"💸 {self.defendant.mention} იხდის **`{actual_fine:,}{CURRENCY}`** "
                        f"ჯარიმას → {self.plaintiff.mention}-ის სასარგებლოდ."
                    )
                else:
                    money_line = f"💸 {self.defendant.mention} გაკოტრებულია (`0{CURRENCY}`) — ჯარიმა ვერ ამოიღეს!"
                if used_lawyer:
                    money_line += "\n👨‍💼 *პირადმა ადვოკატმა ჯარიმა 50%-ით შეამცირა!*"
            else:
                color = 0x57F287
                verdict_title = f"🕊️ განაჩენი #{case.id} — უდანაშაულოა!"
                if actual_fine > 0:
                    money_line = (
                        f"💸 ცრუ ბრალდებისთვის {self.plaintiff.mention} იხდის **`{actual_fine:,}{CURRENCY}`** "
                        f"კომპენსაციას → {self.defendant.mention}-ს."
                    )
                else:
                    money_line = f"💸 {self.plaintiff.mention}-ს ბალანსი `0{CURRENCY}` აქვს — კომპენსაცია ვერ გადაიხადა."

            embed = discord.Embed(
                title=verdict_title,
                description=(
                    f"**მოსარჩელე:** {self.plaintiff.mention}\n"
                    f"**ბრალდებული:** {self.defendant.mention}\n"
                    f"**ბრალდება:** *{self.charge}*\n\n"
                    f"📊 ხმები: ⚖️ დამნაშავე **{guilty_count}** — **{not_guilty_count}** უდანაშაულო 🕊️\n"
                    f"{money_line}"
                ),
                color=color,
            )
            embed.add_field(name="👨‍⚖️ მოსამართლის სიტყვა", value=judge_comment, inline=False)
            if self.scapegoat_id:
                if verdict == "guilty" and self.defendant.id == self.scapegoat_id:
                    embed.add_field(
                        name="🛠️ დამატებითი Assembly სასჯელი",
                        value=f"{pick_asm_punishment()}!",
                        inline=False,
                    )
                elif verdict == "not_guilty" and self.defendant.id != self.scapegoat_id:
                    blame_num = self.store.record_scapegoat_blame(self.guild_id)
                    embed.add_field(
                        name="🐐 განტევების ვაცის მუხლი",
                        value=(
                            f"ბრალდებული გამართლდა, მაგრამ წესრიგისთვის სიმბოლურად მაინც "
                            f"<@{self.scapegoat_id}> ({self.scapegoat_name}) დაისაჯოს! "
                            f"*(სასჯელი `#{blame_num}`, ფული არ ეჭრება)*"
                        ),
                        inline=False,
                    )
            embed.set_footer(text=f"საქმე #{case.id} • {self.date_str}")
            return embed

    async def on_timeout(self) -> None:
        embed = await self.finalize()
        if embed is not None and self.message is not None:
            try:
                await self.message.edit(embed=embed, view=self)
            except discord.HTTPException:
                pass

    async def _vote(self, interaction: discord.Interaction, guilty: bool) -> None:
        if self.finished:
            await interaction.response.send_message("⚖️ სხდომა უკვე დასრულებულია.", ephemeral=True)
            return
        uid = interaction.user.id
        if uid in {self.plaintiff.id, self.defendant.id}:
            await interaction.response.send_message(
                "❌ მოსარჩელეს და ბრალდებულს ხმის მიცემა არ შეუძლიათ!",
                ephemeral=True,
            )
            return

        if guilty:
            if uid in self.guilty_voters:
                await interaction.response.send_message("✅ შენი ხმა (დამნაშავეა) უკვე დაფიქსირებულია.", ephemeral=True)
                return
            self.not_guilty_voters.discard(uid)
            self.guilty_voters.add(uid)
        else:
            if uid in self.not_guilty_voters:
                await interaction.response.send_message("✅ შენი ხმა (უდანაშაულოა) უკვე დაფიქსირებულია.", ephemeral=True)
                return
            self.guilty_voters.discard(uid)
            self.not_guilty_voters.add(uid)

        await interaction.response.edit_message(embed=self.build_trial_embed(), view=self)

    @discord.ui.button(label="დამნაშავეა", style=discord.ButtonStyle.danger, emoji="⚖️")
    async def guilty_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._vote(interaction, guilty=True)

    @discord.ui.button(label="უდანაშაულოა", style=discord.ButtonStyle.success, emoji="🕊️")
    async def not_guilty_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._vote(interaction, guilty=False)

    @discord.ui.button(label="განაჩენი", style=discord.ButtonStyle.secondary, emoji="🔨")
    async def finish_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.finished:
            await interaction.response.send_message("⚖️ განაჩენი უკვე გამოტანილია.", ephemeral=True)
            return
        is_admin = isinstance(interaction.user, discord.Member) and interaction.user.guild_permissions.administrator
        if interaction.user.id != self.plaintiff.id and not is_admin:
            await interaction.response.send_message(
                "🚫 ვადაზე ადრე დახურვა მხოლოდ მოსარჩელეს ან Administrator-ს შეუძლია.",
                ephemeral=True,
            )
            return
        # Defer first so DeepSeek Judge API call never hits Discord's 3-second interaction deadline
        await interaction.response.defer()
        embed = await self.finalize()
        if embed is not None:
            target_msg = interaction.message or self.message
            if target_msg is not None:
                await target_msg.edit(embed=embed, view=self)


# ---------------------------------------------------------------------------
# Quote Museum + "Who Said It?" (!who)
# ---------------------------------------------------------------------------
def build_quote_embed(quote: QuoteEntry) -> discord.Embed:
    lines = [
        f'> *"{quote.text}"*',
        "",
        f"— **{quote.author_name}** (<@{quote.author_id}>)",
    ]
    if quote.message_url:
        lines.append(f"[🔗 ორიგინალი მესიჯი]({quote.message_url})")

    embed = discord.Embed(
        title=f"📜 ციტატა #{quote.id}",
        description="\n".join(lines),
        color=0xF1C40F,
    )
    embed.set_footer(text=f"შეინახა: {quote.saved_by} • {quote.date}")
    return embed


def pick_who_said_it_round(
    quotes: list[QuoteEntry],
    max_choices: int = 4,
) -> Optional[tuple[QuoteEntry, list[tuple[int, str]]]]:
    """Selects a random quote and 2..max_choices distinct candidate authors."""
    if not quotes:
        return None
    authors: dict[int, str] = {}
    for q in quotes:
        authors[q.author_id] = q.author_name or f"User {q.author_id}"
    if len(authors) < 2:
        return None

    target = random.choice(quotes)
    distractor_ids = [aid for aid in authors if aid != target.author_id]
    chosen_ids = random.sample(distractor_ids, k=min(max_choices - 1, len(distractor_ids)))
    candidates = [(target.author_id, authors[target.author_id])] + [
        (aid, authors[aid]) for aid in chosen_ids
    ]
    random.shuffle(candidates)
    return target, candidates


class _AuthorChoiceButton(discord.ui.Button["WhoSaidItView"]):
    def __init__(self, author_id: int, author_name: str) -> None:
        super().__init__(
            label=(author_name or f"User {author_id}")[:80],
            style=discord.ButtonStyle.primary,
        )
        self.author_id = author_id

    async def callback(self, interaction: discord.Interaction) -> None:
        assert self.view is not None
        await self.view.handle_guess(interaction, self.author_id)


class WhoSaidItView(discord.ui.View):
    """Interactive 'Who Said It?' trivia game using saved server quotes."""

    def __init__(
        self,
        store: V2Store,
        guild_id: int,
        quote: QuoteEntry,
        candidates: list[tuple[int, str]],
        timeout: float = 30.0,
    ) -> None:
        super().__init__(timeout=timeout)
        self.store = store
        self.guild_id = guild_id
        self.quote = quote
        self.candidates = candidates
        self.guessed_users: set[int] = set()
        self.solved = False
        self.winner_id: Optional[int] = None
        self.message: Optional[discord.Message] = None

        for author_id, author_name in candidates:
            self.add_item(_AuthorChoiceButton(author_id, author_name))

    def _disable_all(self) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

    def build_question_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title="🕵️ ვინ თქვა ეს? (Who Said It?)",
            description=f'> *"{self.quote.text}"*\n\nგამოიცანი ავტორი და მოიგე **+{WHO_SAID_IT_REWARD}{CURRENCY}**!',
            color=0x9B59B6,
        )
        embed.set_footer(text="30 წამი • თითო მოთამაშეს 1 მცდელობა აქვს")
        return embed

    def build_result_embed(self, winner: Optional[discord.abc.User] = None) -> discord.Embed:
        if winner is not None:
            title = f"🎉 სწორია! {winner.display_name}-მ გამოიცნო!"
            extra = f"\n🏆 {winner.mention} იგებს **+{WHO_SAID_IT_REWARD}{CURRENCY}**!"
            color = 0x57F287
        else:
            title = "⏰ დრო ამოიწურა — ვერავინ გამოიცნო!"
            extra = ""
            color = 0x95A5A6

        embed = discord.Embed(
            title=title,
            description=(
                f'> *"{self.quote.text}"*\n\n'
                f"— ავტორი იყო **{self.quote.author_name}** (<@{self.quote.author_id}>){extra}"
            ),
            color=color,
        )
        embed.set_footer(text=f"ციტატა #{self.quote.id} • {self.quote.date}")
        return embed

    async def handle_guess(self, interaction: discord.Interaction, guessed_author_id: int) -> None:
        if self.solved:
            await interaction.response.send_message("🕵️ ეს რაუნდი უკვე დასრულებულია!", ephemeral=True)
            return
        uid = interaction.user.id
        if uid in self.guessed_users:
            await interaction.response.send_message("❌ ამ რაუნდში შენი 1 მცდელობა უკვე გამოიყენე!", ephemeral=True)
            return

        self.guessed_users.add(uid)
        if guessed_author_id == self.quote.author_id:
            self.solved = True
            self.winner_id = uid
            self._disable_all()
            self.stop()
            self.store.adjust_balance(self.guild_id, uid, WHO_SAID_IT_REWARD)
            await interaction.response.edit_message(
                embed=self.build_result_embed(winner=interaction.user),
                view=self,
            )
            return

        await interaction.response.send_message("❌ არასწორია! ვნახოთ სხვა თუ გამოიცნობს...", ephemeral=True)

    async def on_timeout(self) -> None:
        if self.solved:
            return
        self.solved = True
        self._disable_all()
        if self.message is not None:
            try:
                await self.message.edit(embed=self.build_result_embed(winner=None), view=self)
            except discord.HTTPException:
                pass

