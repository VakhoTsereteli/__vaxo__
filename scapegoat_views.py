"""Scapegoat (!blame) and Assembly Ticket (!asm) interactive Discord UI views."""

from __future__ import annotations

import random
from datetime import datetime
from typing import Callable, Optional

import discord

from v2_store import CURRENCY, V2Store

DEFAULT_SCAPEGOAT_USER_ID = 1153232592468983898
DEFAULT_SCAPEGOAT_NAME = "იკოლოზი"

ASM_ACCEPT_REWARD = 100
ASM_REWARD_COOLDOWN_SECONDS = 15 * 60

DEFAULT_BLAME_REASONS: tuple[str, ...] = (
    "ვიღაცას საქმის გაკეთება დაეზარა",
    "ყავა გაცივდა სანამ მაგიდასთან მიიტანეს",
    "გარეთ ამინდი გაფუჭდა",
    "კოდი პირველ გაშვებაზე არ დაკომპილირდა",
    "ინტერნეტმა 2 წამით გაჭედა",
    "მარცხენა ფეხზე ადგა ვიღაც",
    "პროდაქშენში ბაგი გამოჩნდა (ვისი დაწერილია არავინ იცის)",
    "მაცივარში გემრიელი აღარაფერი დარჩა",
    "ორშაბათი ზედმეტად მალე მოვიდა",
    "Discord-ზე ვიღაცას მიკროფონი დარჩა ჩართული",
)

ABSURD_PUNISHMENTS: tuple[str, ...] = (
    "გადაწეროს სერვერის Discord ბოტი სუფთა `x86-64 Assembly`-ში (0 ბიბლიოთეკით)",
    "ააწყოს responsive ვებსაიტი CSS-ის გარეშე, მხოლოდ `NASM` და `syscall`-ებით",
    "დაწეროს JSON პარსერი მხოლოდ `rax`, `rbx` და `rcx` რეგისტრების გამოყენებით",
    "გაუკეთოს ყველას ჩაი და პარალელურად ხელით დაათვალოს ბაიტების offset-ები",
    "დაწეროს React-ის ანალოგი 16-ბიტიან Real Mode Assembly-ში",
    "ხელით შეაკეთოს მთელი სერვერის Wi-Fi პაკეტები ჰექს-ედიტორში",
    "გადაწეროს Netflix-ის ვიდეო პლეერი სუფთა `mov` და `jmp` ინსტრუქციებით",
    "ჩააბაროს ახსნა-განმარტება `0x00`-დან `0xFF`-მდე ბაიტებში",
    "დაწეროს ტიკტოკის ალგორითმი BIOS interrupt-ებით (`int 0x10`)",
    "გაასწოროს სხვისი დაზარებული საქმე და ბოლოს `ret` გამოიძახოს",
)

DEFAULT_ASM_PROJECTS: tuple[str, ...] = (
    "სრულფასოვანი E-commerce ვებსაიტი (კალათით და გადახდებით)",
    "ეს Discord ბოტი თავისი კაზინოთი და AI მოსამართლით",
    "TikTok-ის კლონი ვიდეო ფიდით",
    "Google Docs-ის რეალურ დროში რედაქტორი",
    "Instagram Stories და ფილტრები",
    "Spotify-ს მუსიკის სტრიმინგ აპლიკაცია",
    "Minecraft-ის 3D ძრავა შეიდერებით",
    "Glovo-ს კურიერების ლაივ რუკა",
    "Excel-ის ფორმულების და გრაფიკების სისტემა",
    "Uber-ის მძღოლების დაჯავშნის პლატფორმა",
    "ChatGPT-ის ვებ ინტერფეისი Dark Mode-ით",
)

ASM_TECH_SPECS: tuple[str, ...] = (
    "სუფთა `x86-64 Assembly (NASM)` • 0 ბიბლიოთეკა • მხოლოდ `syscall`",
    "`x86 Assembly (MASM)` • არანაირი `libc` • მხოლოდ ხელით დათვლილი სტეკი",
    "`ARM64 Assembly` • მხოლოდ რეგისტრები `x0–x7` • არანაირი კომპილატორის დახმარება",
    "16-ბიტიანი `Real Mode Assembly` • 512-ბაიტიან boot sector-ში უნდა ჩაეტიოს",
    "სუფთა `x86-64 Assembly` • `malloc` აკრძალულია, მხოლოდ `brk`/`mmap`",
)

ASM_DEADLINES: tuple[str, ...] = (
    "გუშინ, 18:00-მდე",
    "15 წუთში (სერვერზე დეპლოით)",
    "დღეს საღამომდე, მერე კოფე-ბრეიქია",
    "პარასკევს 23:59-ზე (პროდაქშენში)",
    "ასწრაფებული რეჟიმი — სანამ ჩაი გაცივდება",
)

ASM_WORK_JOBS: tuple[tuple[str, int, int], ...] = (
    ("ვებსაიტი დაწერე სუფთა `x86-64 Assembly`-ში და კლიენტი გააოგნე 💻", 190, 310),
    ("ვიღაცის Discord ბოტი `NASM`-ში გადაწერე 0 ბიბლიოთეკით ⚙️", 200, 320),
    ("`Segmentation fault` გაასწორე 400-ხაზიან Assembly კოდში 🧠", 180, 290),
    ("მარტო `mov`, `xor` და `syscall`-ით ჩატი ააწყვე 🔥", 190, 300),
    ("სხვისი გაფუჭებული საქმე აიტანე და კომპენსაცია ჩაგერიცხა 🐐", 170, 280),
)


def pick_asm_punishment() -> str:
    return random.choice(ABSURD_PUNISHMENTS)


class BlameOrderView(discord.ui.View):
    """Interactive Scapegoat Punishment Order (!blame) with Punish / Pardon voting."""

    def __init__(
        self,
        store: V2Store,
        guild_id: int,
        accuser: discord.abc.User,
        scapegoat_id: int,
        scapegoat_name: str,
        reason: str,
        punishment: str,
        blame_number: int,
        timeout: float = 120.0,
    ) -> None:
        super().__init__(timeout=timeout)
        self.store = store
        self.guild_id = guild_id
        self.accuser = accuser
        self.scapegoat_id = scapegoat_id
        self.scapegoat_name = scapegoat_name
        self.reason = reason.strip()[:220]
        self.punishment = punishment
        self.blame_number = blame_number
        self.punish_voters: set[int] = {accuser.id}
        self.pardon_voters: set[int] = set()
        self.pardoned = False
        self.message: Optional[discord.Message] = None

    def _disable_all(self) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

    def build_embed(self, closed: bool = False) -> discord.Embed:
        if self.pardoned:
            title = f"🕊️ სასჯელის ორდერი #{self.blame_number} — შეწყალებულია!"
            color = 0x57F287
            status = f"საზოგადოებამ შეიცოდა {self.scapegoat_name} — ამჯერად გადარჩა! 🎉"
        else:
            title = f"🔨 სასჯელის ორდერი #{self.blame_number} — {self.scapegoat_name} დაისაჯოს!"
            color = 0xE74C3C if not closed else 0x95A5A6
            status = f"📌 **განაჩენი:** {self.punishment}"

        embed = discord.Embed(
            title=title,
            description=(
                f"**მიზეზი:** *{self.reason}*\n"
                f"**ბრალმდებელი:** {self.accuser.mention}\n"
                f"**მუდმივი დამნაშავე:** <@{self.scapegoat_id}> ({self.scapegoat_name})\n\n"
                f"{status}"
            ),
            color=color,
        )
        embed.add_field(
            name="🔨 დაისაჯოს!",
            value=f"**{len(self.punish_voters)}** ხმა",
            inline=True,
        )
        embed.add_field(
            name="🕊️ გეყოთ, ცოდოა",
            value=f"**{len(self.pardon_voters)}** ხმა",
            inline=True,
        )
        stats = self.store.get_scapegoat_stats(self.guild_id)
        embed.set_footer(
            text=(
                f"სულ დასჯილია: {stats.total_blames}-ჯერ • შეწყალებულია: {stats.total_pardons}-ჯერ"
                + (" • 3 „ცოდოა“ ხმა აჩერებს ორდერს" if not closed and not self.pardoned else "")
            )
        )
        return embed

    @discord.ui.button(label="დაისაჯოს!", style=discord.ButtonStyle.danger, emoji="🔨")
    async def punish_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.pardoned:
            await interaction.response.send_message("🕊️ ეს ორდერი უკვე შეწყალებულია!", ephemeral=True)
            return
        uid = interaction.user.id
        if uid == self.scapegoat_id:
            await interaction.response.send_message("😅 საკუთარი თავის დასჯას ხმას ნუ აძლევ!", ephemeral=True)
            return
        if uid in self.punish_voters:
            await interaction.response.send_message("✅ შენი ხმა უკვე ჩათვლილია.", ephemeral=True)
            return
        self.pardon_voters.discard(uid)
        self.punish_voters.add(uid)
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="გეყოთ, ცოდოა", style=discord.ButtonStyle.success, emoji="🕊️")
    async def pardon_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.pardoned:
            await interaction.response.send_message("🕊️ უკვე შეწყალებულია!", ephemeral=True)
            return
        uid = interaction.user.id
        if uid == self.scapegoat_id:
            await interaction.response.send_message("⚖️ საკუთარ თავს ვერ შეიწყალებ — მეგობრები უნდა დაგეხმარონ!", ephemeral=True)
            return
        if uid in self.pardon_voters:
            await interaction.response.send_message("✅ შენი შეწყალების ხმა უკვე ჩათვლილია.", ephemeral=True)
            return
        self.punish_voters.discard(uid)
        self.pardon_voters.add(uid)

        if len(self.pardon_voters) >= 3:
            self.pardoned = True
            self.store.record_scapegoat_pardon(self.guild_id)
            self._disable_all()
            self.stop()

        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def on_timeout(self) -> None:
        if self.pardoned:
            return
        self._disable_all()
        if self.message is not None:
            try:
                await self.message.edit(embed=self.build_embed(closed=True), view=self)
            except discord.HTTPException:
                pass


class AsmTicketView(discord.ui.View):
    """Jira-style 'Build it in Assembly' task ticket assigned to the scapegoat."""

    def __init__(
        self,
        store: V2Store,
        guild_id: int,
        requester: discord.abc.User,
        scapegoat_id: int,
        scapegoat_name: str,
        ticket_number: int,
        project: str,
        now_provider: Callable[[], datetime],
        timeout: float = 180.0,
    ) -> None:
        super().__init__(timeout=timeout)
        self.store = store
        self.guild_id = guild_id
        self.requester = requester
        self.scapegoat_id = scapegoat_id
        self.scapegoat_name = scapegoat_name
        self.ticket_number = ticket_number
        self.project = project.strip()[:200]
        self.tech_spec = random.choice(ASM_TECH_SPECS)
        self.deadline = random.choice(ASM_DEADLINES)
        self.now_provider = now_provider
        self.status = "open"  # open | accepted | refused | expired
        self.reward_note = ""
        self.message: Optional[discord.Message] = None

    def _disable_all(self) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

    def build_embed(self) -> discord.Embed:
        code = f"ASM-{self.ticket_number:03d}"
        if self.status == "open":
            color = 0xF39C12
            badge = "🟡 Status: `TODO` — ელოდება დადასტურებას"
        elif self.status == "accepted":
            color = 0x57F287
            badge = f"🟢 Status: `IN PROGRESS` — `{self.scapegoat_name}` უკვე `mov eax, 1`-ს წერს!{self.reward_note}"
        elif self.status == "refused":
            color = 0xED4245
            badge = "🔴 Status: `SEGFAULT (Core Dumped)` — დავალებაზე უარი თქვა!"
        else:
            color = 0x95A5A6
            badge = "⚪ Status: `IGNORED` — ვადა ამოიწურა (დაემატა ბექლოგში)"

        embed = discord.Embed(
            title=f"🛠️ [{code}] დაწერე Assembly-ში!",
            description=f"{badge}\n\n**📋 პროექტი:** {self.project}",
            color=color,
        )
        embed.add_field(name="👤 Assignee", value=f"<@{self.scapegoat_id}> ({self.scapegoat_name})", inline=True)
        embed.add_field(name="📨 Reporter", value=self.requester.mention, inline=True)
        embed.add_field(name="⏰ Deadline", value=self.deadline, inline=True)
        embed.add_field(name="⚙️ ტექნიკური მოთხოვნა", value=self.tech_spec, inline=False)

        stats = self.store.get_scapegoat_stats(self.guild_id)
        embed.set_footer(
            text=f"ASM ბილეთები: აღებული {stats.asm_accepted} • Segfault {stats.asm_refused} • ღილაკები მხოლოდ {self.scapegoat_name}-სთვის"
        )
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.scapegoat_id:
            await interaction.response.send_message(
                f"🚫 ეს ბილეთი მხოლოდ **{self.scapegoat_name}**-ზეა გაწერილი!",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label=f"ვიწყებ mov eax-ს (+{ASM_ACCEPT_REWARD}₾)", style=discord.ButtonStyle.success, emoji="💻")
    async def accept_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.status != "open":
            return
        self.status = "accepted"
        self._disable_all()
        self.stop()

        now = self.now_provider()
        stats = self.store.get_scapegoat_stats(self.guild_id)
        can_reward = True
        if stats.last_asm_reward_at:
            try:
                last_dt = datetime.fromisoformat(stats.last_asm_reward_at)
                if (now - last_dt).total_seconds() < ASM_REWARD_COOLDOWN_SECONDS:
                    can_reward = False
            except ValueError:
                pass

        if can_reward:
            self.store.adjust_balance(self.guild_id, self.scapegoat_id, ASM_ACCEPT_REWARD)
            self.store.record_asm_outcome(
                self.guild_id,
                accepted=True,
                reward_timestamp=now.isoformat(timespec="seconds"),
            )
            self.reward_note = f"\n💰 მორალური კომპენსაცია: **+{ASM_ACCEPT_REWARD}{CURRENCY}**!"
        else:
            self.store.record_asm_outcome(self.guild_id, accepted=True)
            self.reward_note = "\n*(დავალება აღებულია — ბონუსის cooldown 15 წუთია)*"

        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="Segfault / უარი", style=discord.ButtonStyle.danger, emoji="💥")
    async def refuse_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.status != "open":
            return
        self.status = "refused"
        self._disable_all()
        self.stop()
        self.store.record_asm_outcome(self.guild_id, accepted=False)
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def on_timeout(self) -> None:
        if self.status != "open":
            return
        self.status = "expired"
        self._disable_all()
        if self.message is not None:
            try:
                await self.message.edit(embed=self.build_embed(), view=self)
            except discord.HTTPException:
                pass

