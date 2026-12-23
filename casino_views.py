"""Casino games, 1v1 duels, and Friend Prediction Markets with Discord UI Buttons."""

from __future__ import annotations

import random
from typing import Optional

import discord

from v2_store import CURRENCY, PredictionMarket, V2Store

# ---------------------------------------------------------------------------
# Work side-hustles (!work)
# ---------------------------------------------------------------------------
WORK_JOBS: tuple[tuple[str, int, int], ...] = (
    ("გლოვოს კურიერად იმუშავე ველოსიპედით 🚲", 120, 220),
    ("ვიღაცას CSS-ში `<div>` გაუცენტრე 🎨", 150, 260),
    ("სახინკლეში 50 ხინკალი მოახვიე 🥟", 130, 230),
    ("მეზობელს Wi-Fi როუტერი გადაურესტარტე 📡", 100, 190),
    ("ბებიას ტელეფონში WhatsApp დაუყენე 📱", 110, 200),
    ("ძველი GPU გაყიდე MyMarket-ზე 💻", 160, 280),
    ("ქუჩაში იპოვე დაკარგული საფულე და ჯილდო მოგცეს 💼", 140, 250),
    ("პროდაქშენზე 1 წერტილ-მძიმე გაასწორე პარასკევს საღამოს 🔥", 180, 300),
    ("შაურმის რიგში ადგილი გაყიდე 🌯", 110, 210),
    ("კაფეში DJ-დ დაუკარი 1 საათით 🎧", 140, 240),
    ("მეგობრის რეფერატი 5 წუთში დაალაგე 📄", 120, 210),
    ("ბაზრობაზე ვაჭრობაში კაცი დაამარცხე 🛍️", 130, 240),
    ("კლიენტს საიტის footer-ი სუფთა `x86 Assembly`-ში დაუწერე 💻", 160, 270),
    ("Discord ბოტის 1 ბრძანება `NASM Assembly`-ში გადათარგმნე ⚙️", 150, 260),
)

# ---------------------------------------------------------------------------
# Blackjack Engine + Interactive View
# ---------------------------------------------------------------------------
SUITS = ("♠️", "♥️", "♦️", "♣️")
RANKS = ("A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K")


def create_shuffled_deck() -> list[tuple[str, str]]:
    deck = [(r, s) for s in SUITS for r in RANKS]
    random.shuffle(deck)
    return deck


def hand_value(cards: list[tuple[str, str]]) -> int:
    total = 0
    aces = 0
    for rank, _ in cards:
        if rank == "A":
            total += 11
            aces += 1
        elif rank in {"K", "Q", "J"}:
            total += 10
        else:
            total += int(rank)
    while total > 21 and aces > 0:
        total -= 10
        aces -= 1
    return total


def format_hand(cards: list[tuple[str, str]], hide_second: bool = False) -> str:
    if hide_second and len(cards) >= 2:
        return f"`{cards[0][0]}{cards[0][1]}`  `🂠 ??`"
    return "  ".join(f"`{r}{s}`" for r, s in cards)


class BlackjackView(discord.ui.View):
    def __init__(
        self,
        store: V2Store,
        guild_id: int,
        player: discord.abc.User,
        bet: int,
    ) -> None:
        super().__init__(timeout=90.0)
        self.store = store
        self.guild_id = guild_id
        self.player = player
        self.bet = bet
        self.deck = create_shuffled_deck()
        self.player_hand: list[tuple[str, str]] = [self.deck.pop(), self.deck.pop()]
        self.dealer_hand: list[tuple[str, str]] = [self.deck.pop(), self.deck.pop()]
        self.finished = False
        self.message: Optional[discord.Message] = None

    def _disable_all(self) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

    def build_embed(self, status_text: Optional[str] = None, color: int = 0x2B2D31) -> discord.Embed:
        hide_dealer = not self.finished
        p_val = hand_value(self.player_hand)
        d_val_str = f"`{hand_value([self.dealer_hand[0]])}+?`" if hide_dealer else f"**{hand_value(self.dealer_hand)}**"

        embed = discord.Embed(
            title=f"🃏 ბლექჯეკი — ფსონი: {self.bet:,}{CURRENCY}",
            color=color,
        )
        embed.add_field(
            name=f"შენი ხელი ({p_val})",
            value=format_hand(self.player_hand),
            inline=False,
        )
        embed.add_field(
            name=f"დილერის ხელი ({d_val_str})",
            value=format_hand(self.dealer_hand, hide_second=hide_dealer),
            inline=False,
        )
        if status_text:
            embed.description = status_text
        bal = self.store.get_user(self.guild_id, self.player.id).balance
        embed.set_footer(text=f"{self.player.display_name} • ბალანსი: {bal:,}{CURRENCY}")
        return embed

    def settle(self, natural_check: bool = False) -> discord.Embed:
        self.finished = True
        self._disable_all()
        self.stop()

        p_val = hand_value(self.player_hand)
        d_val = hand_value(self.dealer_hand)

        if natural_check and p_val == 21:
            if d_val == 21:
                self.store.adjust_balance(self.guild_id, self.player.id, self.bet)
                self.store.record_casino_result(self.guild_id, self.player.id, 0)
                return self.build_embed("🤝 **ფრე!** ორივეს ბლექჯეკი ამოუვიდა — ფსონი დაგიბრუნდა.", color=0xFEE75C)
            payout = int(self.bet * 2.5)
            profit = payout - self.bet
            self.store.adjust_balance(self.guild_id, self.player.id, payout)
            self.store.record_casino_result(self.guild_id, self.player.id, profit)
            lucky_bonus = self.store.apply_lucky_bonus(self.guild_id, self.player.id, profit)
            lucky_txt = f"\n🍀 *იღბლიანმა თილისმამ მოგებას **+{lucky_bonus:,}{CURRENCY}** დაამატა!*" if lucky_bonus > 0 else ""
            return self.build_embed(
                f"🎉 **BLACKJACK!** მოიგე **+{profit:,}{CURRENCY}** (სულ დაგერიცხა `{payout:,}{CURRENCY}`)!{lucky_txt}",
                color=0x57F287,
            )

        if p_val > 21:
            self.store.record_casino_result(self.guild_id, self.player.id, -self.bet)
            return self.build_embed(f"💥 **გადაცდი 21-ს ({p_val})!** წააგე `{self.bet:,}{CURRENCY}`.", color=0xED4245)

        while hand_value(self.dealer_hand) < 17:
            self.dealer_hand.append(self.deck.pop())
        d_val = hand_value(self.dealer_hand)

        if d_val > 21 or p_val > d_val:
            payout = self.bet * 2
            self.store.adjust_balance(self.guild_id, self.player.id, payout)
            self.store.record_casino_result(self.guild_id, self.player.id, self.bet)
            lucky_bonus = self.store.apply_lucky_bonus(self.guild_id, self.player.id, self.bet)
            lucky_txt = f"\n🍀 *იღბლიანმა თილისმამ მოგებას **+{lucky_bonus:,}{CURRENCY}** დაამატა!*" if lucky_bonus > 0 else ""
            reason = f"დილერი გადაცდა 21-ს ({d_val})" if d_val > 21 else f"{p_val} vs {d_val}"
            return self.build_embed(f"🏆 **მოიგე +{self.bet:,}{CURRENCY}!** ({reason}){lucky_txt}", color=0x57F287)

        if p_val == d_val:
            self.store.adjust_balance(self.guild_id, self.player.id, self.bet)
            self.store.record_casino_result(self.guild_id, self.player.id, 0)
            return self.build_embed(f"🤝 **ფრე ({p_val} vs {d_val})!** ფსონი დაგიბრუნდა.", color=0xFEE75C)

        self.store.record_casino_result(self.guild_id, self.player.id, -self.bet)
        return self.build_embed(f"💀 **დილერმა მოიგო ({d_val} vs {p_val}).** წააგე `{self.bet:,}{CURRENCY}`.", color=0xED4245)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.player.id:
            await interaction.response.send_message("❌ ეს სხვისი თამაშია — დაიწყე შენი `!bj <თანხა>`!", ephemeral=True)
            return False
        return True

    async def on_timeout(self) -> None:
        if self.finished:
            return
        embed = self.settle()
        if self.message is not None:
            try:
                await self.message.edit(embed=embed, view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="დამატება (Hit)", style=discord.ButtonStyle.primary, emoji="🃏")
    async def hit_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.finished:
            return
        self.player_hand.append(self.deck.pop())
        if hand_value(self.player_hand) >= 21:
            embed = self.settle()
        else:
            # Disable Double after first hit
            self.double_btn.disabled = True
            embed = self.build_embed()
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="გაჩერება (Stand)", style=discord.ButtonStyle.secondary, emoji="✋")
    async def stand_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.finished:
            return
        embed = self.settle()
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="გაორმაგება (2x)", style=discord.ButtonStyle.success, emoji="💰")
    async def double_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.finished:
            return
        profile = self.store.get_user(self.guild_id, self.player.id)
        if profile.balance < self.bet:
            await interaction.response.send_message(
                f"❌ გასაორმაგებლად გჭირდება კიდევ `{self.bet:,}{CURRENCY}` (გაქვს `{profile.balance:,}{CURRENCY}`).",
                ephemeral=True,
            )
            return
        self.store.adjust_balance(self.guild_id, self.player.id, -self.bet)
        self.bet *= 2
        self.player_hand.append(self.deck.pop())
        embed = self.settle()
        await interaction.response.edit_message(embed=embed, view=self)


# ---------------------------------------------------------------------------
# Roulette & Coinflip pure logic
# ---------------------------------------------------------------------------
RED_NUMBERS = frozenset({1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36})


def roulette_color(number: int) -> tuple[str, str]:
    if number == 0:
        return "green", "🟢"
    if number in RED_NUMBERS:
        return "red", "🔴"
    return "black", "⚫"


def parse_roulette_choice(raw: str) -> Optional[tuple[str, int | str]]:
    cleaned = raw.strip().lower()
    if cleaned in {"red", "r", "წითელი", "წითელზე", "tsiteli", "witeli"}:
        return "color", "red"
    if cleaned in {"black", "b", "შავი", "შავზე", "shavi"}:
        return "color", "black"
    if cleaned in {"green", "g", "მწვანე", "მწვანეზე", "mtsvane", "mwvane"}:
        return "color", "green"
    if cleaned in {"even", "ლუწი", "ლუწზე", "lutsi", "luwi"}:
        return "parity", "even"
    if cleaned in {"odd", "კენტი", "კენტზე", "kenti"}:
        return "parity", "odd"
    if cleaned.isdigit():
        num = int(cleaned)
        if 0 <= num <= 36:
            return "number", num
    return None


def evaluate_roulette(choice_type: str, choice_val: int | str, rolled: int, bet: int) -> int:
    """Returns total payout (0 if lost, bet * multiplier if won)."""
    color, _ = roulette_color(rolled)
    if choice_type == "number":
        return bet * 36 if rolled == choice_val else 0
    if choice_type == "color":
        if choice_val == "green":
            return bet * 14 if rolled == 0 else 0
        return bet * 2 if color == choice_val else 0
    if choice_type == "parity":
        if rolled == 0:
            return 0
        if choice_val == "even" and rolled % 2 == 0:
            return bet * 2
        if choice_val == "odd" and rolled % 2 == 1:
            return bet * 2
    return 0


def parse_coin_side(raw: str) -> Optional[str]:
    cleaned = raw.strip().lower()
    if cleaned in {"", "heads", "h", "არიოლი", "arioli", "წინა"}:
        return "heads"
    if cleaned in {"tails", "t", "რეშკა", "reshka", "უკანა"}:
        return "tails"
    return None


# ---------------------------------------------------------------------------
# 1v1 Coin Duel Interactive View
# ---------------------------------------------------------------------------
class DuelView(discord.ui.View):
    def __init__(
        self,
        store: V2Store,
        guild_id: int,
        challenger: discord.Member,
        opponent: discord.Member,
        bet: int,
    ) -> None:
        super().__init__(timeout=60.0)
        self.store = store
        self.guild_id = guild_id
        self.challenger = challenger
        self.opponent = opponent
        self.bet = bet
        self.resolved = False
        self.message: Optional[discord.Message] = None

    def _disable_all(self) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

    def build_challenge_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title=f"⚔️ 1v1 დუელი — {self.bet:,}{CURRENCY}",
            description=(
                f"{self.challenger.mention} გამოწვევას უგზავნის {self.opponent.mention}-ს!\n"
                f"გამარჯვებული იღებს მთელ ბანკს (**{self.bet * 2:,}{CURRENCY}**)."
            ),
            color=0xF39C12,
        )
        embed.set_footer(text="დუელის მისაღებად გაქვს 60 წამი.")
        return embed

    async def on_timeout(self) -> None:
        if self.resolved:
            return
        self.resolved = True
        self._disable_all()
        if self.message is not None:
            embed = discord.Embed(
                title="⏰ დუელის ვადა ამოიწურა",
                description=f"{self.opponent.mention}-მ გამოწვევა დააიგნორა.",
                color=0x95A5A6,
            )
            try:
                await self.message.edit(embed=embed, view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="მიღება (Accept)", style=discord.ButtonStyle.success, emoji="⚔️")
    async def accept_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self.opponent.id:
            await interaction.response.send_message("❌ მხოლოდ გამოწვეულ მოთამაშეს შეუძლია მიღება!", ephemeral=True)
            return
        if self.resolved:
            return

        c_bal = self.store.get_user(self.guild_id, self.challenger.id).balance
        o_bal = self.store.get_user(self.guild_id, self.opponent.id).balance
        if c_bal < self.bet:
            self.resolved = True
            self._disable_all()
            self.stop()
            await interaction.response.edit_message(
                embed=discord.Embed(
                    title="❌ დუელი გაუქმდა",
                    description=f"{self.challenger.mention}-ს აღარ ჰყოფნის `{self.bet:,}{CURRENCY}`.",
                    color=0xED4245,
                ),
                view=self,
            )
            return
        if o_bal < self.bet:
            await interaction.response.send_message(
                f"❌ არ გყოფნის თანხა (გჭირდება `{self.bet:,}{CURRENCY}`, გაქვს `{o_bal:,}{CURRENCY}`).",
                ephemeral=True,
            )
            return

        self.resolved = True
        self._disable_all()
        self.stop()

        c_roll = random.randint(1, 100)
        o_roll = random.randint(1, 100)
        while c_roll == o_roll:
            o_roll = random.randint(1, 100)

        winner, loser = (self.challenger, self.opponent) if c_roll > o_roll else (self.opponent, self.challenger)
        self.store.adjust_balance(self.guild_id, winner.id, self.bet)
        self.store.adjust_balance(self.guild_id, loser.id, -self.bet)
        self.store.record_casino_result(self.guild_id, winner.id, self.bet)
        self.store.record_casino_result(self.guild_id, loser.id, -self.bet)

        embed = discord.Embed(
            title=f"⚔️ დუელის შედეგი — {winner.display_name} იმარჯვებს!",
            description=(
                f"🎲 {self.challenger.mention}: **{c_roll}**\n"
                f"🎲 {self.opponent.mention}: **{o_roll}**\n\n"
                f"🏆 {winner.mention} იგებს **+{self.bet:,}{CURRENCY}**!"
            ),
            color=0x57F287,
        )
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="უარი (Decline)", style=discord.ButtonStyle.danger, emoji="🏳️")
    async def decline_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id not in {self.opponent.id, self.challenger.id}:
            await interaction.response.send_message("❌ ამ დუელის გაუქმება მხოლოდ მონაწილეებს შეუძლიათ.", ephemeral=True)
            return
        if self.resolved:
            return
        self.resolved = True
        self._disable_all()
        self.stop()
        embed = discord.Embed(
            title="🏳️ დუელი გაუქმდა",
            description=f"{interaction.user.mention}-მ უარი თქვა `{self.bet:,}{CURRENCY}` დუელზე.",
            color=0x95A5A6,
        )
        await interaction.response.edit_message(embed=embed, view=self)


# ---------------------------------------------------------------------------
# Friend Prediction Market Interactive View (!bet)
# ---------------------------------------------------------------------------
def build_prediction_embed(market: PredictionMarket, payouts: Optional[dict[int, int]] = None) -> discord.Embed:
    total = market.total_pool
    yes_pct = int(round(100 * market.total_yes / total)) if total > 0 else 0
    no_pct = 100 - yes_pct if total > 0 else 0

    if market.status == "open":
        color = 0x5865F2
        status_badge = "🟢 ღიაა ფსონებისთვის"
    elif market.status == "cancelled":
        color = 0x95A5A6
        status_badge = "↩️ გაუქმებულია (თანხა დაბრუნებულია)"
    else:
        color = 0x57F287
        win_label = "✅ კი" if market.winner == "yes" else "❌ არა"
        status_badge = f"🏆 დასრულდა — გაიმარჯვა: **{win_label}**"

    embed = discord.Embed(
        title=f"📊 ფსონი #{market.id}: {market.question}",
        description=f"{status_badge}\n💰 საერთო ბანკი: **{total:,}{CURRENCY}**",
        color=color,
    )
    embed.add_field(
        name=f"✅ კი — {market.total_yes:,}{CURRENCY} ({yes_pct}%)",
        value=f"მოთამაშეები: **{len(market.yes_bets)}**",
        inline=True,
    )
    embed.add_field(
        name=f"❌ არა — {market.total_no:,}{CURRENCY} ({no_pct}%)",
        value=f"მოთამაშეები: **{len(market.no_bets)}**",
        inline=True,
    )
    if payouts:
        lines = [f"<@{uid}> → **+{amt:,}{CURRENCY}**" for uid, amt in sorted(payouts.items(), key=lambda x: x[1], reverse=True)[:8]]
        embed.add_field(name="💸 გაცემული თანხები", value="\n".join(lines), inline=False)

    embed.set_footer(text=f"შექმნა ID:{market.creator_id} • სხვა თანხისთვის: !betin {market.id} კი/არა <თანხა>")
    return embed


class PredictionView(discord.ui.View):
    def __init__(self, store: V2Store, guild_id: int, market_id: int) -> None:
        super().__init__(timeout=None)
        self.store = store
        self.guild_id = guild_id
        self.market_id = market_id

    def _disable_all(self) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

    async def _bet(self, interaction: discord.Interaction, side: str, amount: int) -> None:
        ok, err = self.store.place_prediction_bet(
            guild_id=self.guild_id,
            market_id=self.market_id,
            user_id=interaction.user.id,
            side=side,
            amount=amount,
        )
        if not ok:
            await interaction.response.send_message(f"❌ {err}", ephemeral=True)
            return
        market = self.store.get_prediction(self.guild_id, self.market_id)
        if market is None:
            return
        await interaction.response.edit_message(embed=build_prediction_embed(market), view=self)

    async def _settle(self, interaction: discord.Interaction, winner: Optional[str]) -> None:
        market = self.store.get_prediction(self.guild_id, self.market_id)
        if market is None:
            return
        is_admin = isinstance(interaction.user, discord.Member) and interaction.user.guild_permissions.administrator
        if interaction.user.id != market.creator_id and not is_admin:
            await interaction.response.send_message(
                "🚫 ფსონის დახურვა მხოლოდ შემქმნელს ან Administrator-ს შეუძლია.",
                ephemeral=True,
            )
            return
        ok, err, payouts = self.store.resolve_prediction(self.guild_id, self.market_id, winner)
        if not ok:
            await interaction.response.send_message(f"❌ {err}", ephemeral=True)
            return
        self._disable_all()
        self.stop()
        await interaction.response.edit_message(embed=build_prediction_embed(market, payouts=payouts), view=self)

    @discord.ui.button(label="კი +100₾", style=discord.ButtonStyle.success, emoji="✅", row=0)
    async def yes_100(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._bet(interaction, "yes", 100)

    @discord.ui.button(label="კი +500₾", style=discord.ButtonStyle.success, emoji="✅", row=0)
    async def yes_500(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._bet(interaction, "yes", 500)

    @discord.ui.button(label="არა +100₾", style=discord.ButtonStyle.danger, emoji="❌", row=0)
    async def no_100(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._bet(interaction, "no", 100)

    @discord.ui.button(label="არა +500₾", style=discord.ButtonStyle.danger, emoji="❌", row=0)
    async def no_500(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._bet(interaction, "no", 500)

    @discord.ui.button(label="მოიგო: კი", style=discord.ButtonStyle.secondary, emoji="🏆", row=1)
    async def win_yes(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._settle(interaction, "yes")

    @discord.ui.button(label="მოიგო: არა", style=discord.ButtonStyle.secondary, emoji="🏆", row=1)
    async def win_no(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._settle(interaction, "no")

    @discord.ui.button(label="გაუქმება", style=discord.ButtonStyle.secondary, emoji="↩️", row=1)
    async def cancel_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._settle(interaction, None)

