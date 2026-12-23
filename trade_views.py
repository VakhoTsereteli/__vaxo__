"""Loot Crates (!crate), bonus drops, and interactive P2P Trading (!trade)."""

from __future__ import annotations

import random
from typing import Optional

import discord

from v2_store import ALL_ITEMS, CURRENCY, V2Store

# Weighted drop table for Mystery Crate (!crate — 600₾)
CRATE_LOOT_TABLE: tuple[tuple[str, int], ...] = (
    ("shield", 24),
    ("lawyer", 20),
    ("lucky", 20),      # Crate/drop exclusive (Rare)
    ("reflect", 14),    # Crate/drop exclusive (Rare)
    ("nick", 10),
    ("jail", 7),
    ("superjail", 5),   # Crate exclusive (Epic)
)

# Smaller pool for lucky bonus drops during !work (15%) and !daily (20%)
BONUS_DROP_TABLE: tuple[tuple[str, int], ...] = (
    ("shield", 35),
    ("lawyer", 25),
    ("lucky", 25),
    ("reflect", 15),
)

RARITY_STYLE: dict[str, tuple[str, int]] = {
    "common": ("⚪ ჩვეულებრივი", 0x95A5A6),
    "rare": ("💎 იშვიათი (Rare)", 0x3498DB),
    "epic": ("🌟 ეპიკური (Epic)", 0x9B59B6),
}


def roll_crate_item() -> str:
    keys = [k for k, _ in CRATE_LOOT_TABLE]
    weights = [w for _, w in CRATE_LOOT_TABLE]
    return random.choices(keys, weights=weights, k=1)[0]


def roll_bonus_drop() -> str:
    keys = [k for k, _ in BONUS_DROP_TABLE]
    weights = [w for _, w in BONUS_DROP_TABLE]
    return random.choices(keys, weights=weights, k=1)[0]


def format_crate_odds() -> str:
    total = sum(w for _, w in CRATE_LOOT_TABLE)
    parts = []
    for k, w in CRATE_LOOT_TABLE:
        pct = int(round(100 * w / total))
        parts.append(f"{ALL_ITEMS[k]['name']} (`{pct}%`)")
    return " • ".join(parts)


class TradeOfferView(discord.ui.View):
    """Interactive 60-second P2P trade offer (Item <-> Coins OR Item <-> Item barter)."""

    def __init__(
        self,
        store: V2Store,
        guild_id: int,
        sender: discord.abc.User,
        receiver: discord.abc.User,
        offer_item: str,
        ask_coins: Optional[int] = None,
        ask_item: Optional[str] = None,
        timeout: float = 60.0,
    ) -> None:
        super().__init__(timeout=timeout)
        self.store = store
        self.guild_id = guild_id
        self.sender = sender
        self.receiver = receiver
        self.offer_item = offer_item
        self.ask_coins = ask_coins
        self.ask_item = ask_item
        self.resolved = False
        self.message: Optional[discord.Message] = None

    def _disable_all(self) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

    def _want_label(self) -> str:
        if self.ask_coins is not None:
            return f"**{self.ask_coins:,}{CURRENCY}**"
        assert self.ask_item is not None
        return f"**{ALL_ITEMS[self.ask_item]['name']}** (`{self.ask_item}`)"

    def build_offer_embed(self) -> discord.Embed:
        offer_name = ALL_ITEMS[self.offer_item]["name"]
        embed = discord.Embed(
            title="🤝 ვაჭრობის შეთავაზება (P2P Trade)",
            description=(
                f"{self.sender.mention} სთავაზობს გარიგებას {self.receiver.mention}-ს!\n\n"
                f"📤 **{self.sender.display_name} გაძლევს:** {offer_name} (`{self.offer_item}`)\n"
                f"📥 **სანაცვლოდ ითხოვს:** {self._want_label()}"
            ),
            color=0x3498DB,
        )
        embed.set_footer(text=f"მხოლოდ {self.receiver.display_name}-ს შეუძლია დადასტურება • ვადა: 60 წამი")
        return embed

    @discord.ui.button(label="დადასტურება", style=discord.ButtonStyle.success, emoji="✅")
    async def accept_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self.receiver.id:
            await interaction.response.send_message(
                "❌ ამ გარიგების დადასტურება მხოლოდ ადრესატს შეუძლია!",
                ephemeral=True,
            )
            return
        if self.resolved:
            return

        ok, err = self.store.execute_direct_trade(
            guild_id=self.guild_id,
            sender_id=self.sender.id,
            receiver_id=self.receiver.id,
            offer_item=self.offer_item,
            ask_coins=self.ask_coins,
            ask_item=self.ask_item,
        )
        if not ok:
            self.resolved = True
            self._disable_all()
            self.stop()
            await interaction.response.edit_message(
                embed=discord.Embed(
                    title="❌ გარიგება ჩაიშალა",
                    description=err,
                    color=0xED4245,
                ),
                view=self,
            )
            return

        self.resolved = True
        self._disable_all()
        self.stop()
        offer_name = ALL_ITEMS[self.offer_item]["name"]
        embed = discord.Embed(
            title="🤝 გარიგება შედგა!",
            description=(
                f"✅ {self.receiver.mention}-მ მიიღო **{offer_name}** (`{self.offer_item}`)\n"
                f"✅ {self.sender.mention}-მ მიიღო {self._want_label()}"
            ),
            color=0x57F287,
        )
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="უარი", style=discord.ButtonStyle.danger, emoji="❌")
    async def decline_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id not in {self.receiver.id, self.sender.id}:
            await interaction.response.send_message("❌ ამ გარიგების გაუქმება მხოლოდ მონაწილეებს შეუძლიათ.", ephemeral=True)
            return
        if self.resolved:
            return
        self.resolved = True
        self._disable_all()
        self.stop()
        embed = discord.Embed(
            title="❌ გარიგება გაუქმდა",
            description=f"{interaction.user.mention}-მ უარი თქვა შეთავაზებაზე.",
            color=0x95A5A6,
        )
        await interaction.response.edit_message(embed=embed, view=self)

    async def on_timeout(self) -> None:
        if self.resolved:
            return
        self.resolved = True
        self._disable_all()
        if self.message is not None:
            embed = discord.Embed(
                title="⏰ შეთავაზების ვადა ამოიწურა",
                description=f"{self.receiver.mention}-მ 60 წამში არ უპასუხა.",
                color=0x95A5A6,
            )
            try:
                await self.message.edit(embed=embed, view=self)
            except discord.HTTPException:
                pass

