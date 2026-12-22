from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

import discord

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import bot as bot_mod
import deepseek_client as ds_mod
import gif_client as gif_mod
import random_templates as tpl_mod
import special_target as vip_mod


def make_member(
    user_id: int,
    role_pos: int = 3,
    is_admin: bool = False,
    is_bot: bool = False,
    timed_out: bool = False,
    display_name: str | None = None,
) -> MagicMock:
    member = MagicMock(spec=discord.Member)
    member.id = user_id
    member.bot = is_bot
    member.display_name = display_name or f"User{user_id}"
    member.mention = f"<@{user_id}>"
    member.top_role = MagicMock()
    member.top_role.position = role_pos
    member.top_role.__gt__ = lambda self, other: role_pos > other.position
    member.top_role.__le__ = lambda self, other: role_pos <= other.position
    member.guild_permissions = MagicMock()
    member.guild_permissions.administrator = is_admin
    member.guild_permissions.moderate_members = is_admin
    member.is_timed_out = MagicMock(return_value=timed_out)
    member.timeout = AsyncMock()
    return member


def make_message(
    author: MagicMock,
    guild: MagicMock,
    channel: MagicMock,
    content: str,
    webhook_id=None,
    mentions=None,
    reference=None,
) -> MagicMock:
    msg = MagicMock(spec=discord.Message)
    msg.author = author
    msg.guild = guild
    msg.channel = channel
    msg.content = content
    msg.webhook_id = webhook_id
    msg.mentions = list(mentions) if mentions else []
    msg.mention_everyone = False
    msg.reference = reference
    msg.reply = AsyncMock()
    msg.add_reaction = AsyncMock()
    return msg


class TestCharCounting(unittest.TestCase):
    def test_plain_georgian_and_english(self) -> None:
        self.assertEqual(bot_mod.count_text_chars("გამარჯობა"), 9)
        self.assertEqual(bot_mod.count_text_chars("გამარჯობა ბრო"), 13)
        self.assertEqual(bot_mod.count_text_chars("hello world"), 11)
        self.assertEqual(bot_mod.count_text_chars(""), 0)
        self.assertEqual(bot_mod.count_text_chars("     \n\t   "), 0)

    def test_long_message_has_no_artificial_cap(self) -> None:
        self.assertEqual(bot_mod.count_text_chars("ა" * 1500), 1500)

    def test_whitespace_and_newlines_collapsed(self) -> None:
        self.assertEqual(bot_mod.count_text_chars("  გამარჯობა     ბრო  "), 13)
        self.assertEqual(bot_mod.count_text_chars("ა\n\n\n\n   ბ"), 3)

    def test_urls_stripped_cleanly(self) -> None:
        self.assertEqual(bot_mod.count_text_chars("https://example.com/very/long/url?a=1&b=2"), 0)
        self.assertEqual(bot_mod.count_text_chars("<https://example.com/suppressed>"), 0)
        self.assertEqual(bot_mod.count_text_chars("www.youtube.com/watch?v=dQw4w9WgXcQ"), 0)
        self.assertEqual(bot_mod.count_text_chars("ნახე https://example.com ეს"), 7)  # "ნახე ეს"
        self.assertEqual(bot_mod.count_text_chars("ნახე [ვიდეო](https://youtu.be/12345)"), 10)  # "ნახე ვიდეო"

    def test_mentions_and_timestamps_stripped_without_double_spaces(self) -> None:
        self.assertEqual(bot_mod.count_text_chars("<@123456789012345678>"), 0)
        self.assertEqual(bot_mod.count_text_chars("<@!123456789012345678>"), 0)
        self.assertEqual(bot_mod.count_text_chars("<@&123456789012345678>"), 0)
        self.assertEqual(bot_mod.count_text_chars("<#123456789012345678>"), 0)
        self.assertEqual(bot_mod.count_text_chars("<t:1767000000:R>"), 0)
        self.assertEqual(bot_mod.count_text_chars("hi <@123456789012345678> bro"), 6)  # "hi bro"

    def test_custom_and_compound_unicode_emojis_count_as_one(self) -> None:
        self.assertEqual(bot_mod.count_text_chars("<:pepe:123456789012345678>"), 1)
        self.assertEqual(bot_mod.count_text_chars("<a:dance:123456789012345678>"), 1)
        self.assertEqual(bot_mod.count_text_chars("hi <:pepe:123456> bro"), 8)  # "hi x bro"
        self.assertEqual(bot_mod.count_text_chars("🤷‍♂️"), 1)
        self.assertEqual(bot_mod.count_text_chars("👨‍👩‍👧‍👦"), 1)
        self.assertEqual(bot_mod.count_text_chars("👍🏽"), 1)
        self.assertEqual(bot_mod.count_text_chars("🇬🇪"), 1)
        self.assertEqual(bot_mod.count_text_chars("6️⃣"), 1)
        self.assertEqual(bot_mod.count_text_chars("😂"), 1)


class TestSixSevenDetection(unittest.TestCase):
    def test_positive_matches(self) -> None:
        positives = [
            "67",
            "6-7",
            "6 7",
            "6/7",
            "6.7",
            "6'7",
            "6:7",
            "bro 67!!",
            "six seven",
            "Six-Seven",
            "SIXSEVEN",
            "siiiiix seveeeeen",
            "sixty seven",
            "sixty-seven",
            "6 seven",
            "six 7",
            "ექვსი შვიდი",
            "ექვსი-შვიდი",
            "ექვსიშვიდი",
            "ექვს შვიდი",
            "ექვსი 7",
            "6 შვიდი",
            "სამოცდაშვიდი",
            "სიქს სევენ",
            "სიქს-სევენ",
            "სიქსსევენ",
            "სიიქს სევეეენ",
            "eqvsi shvidi",
            "ekvsi-shvidi",
            "samocdashvidi",
            "siqs seven",
        ]
        for text in positives:
            with self.subTest(text=text):
                self.assertTrue(bot_mod.contains_six_seven(text))

    def test_negative_matches(self) -> None:
        negatives = [
            "",
            "hello world",
            "167",
            "670",
            "2067",
            "6789",
            "https://example.com/video/67-test",
            "www.example.com/67",
            "<https://example.com/67>",
            "<@590111547343506700>",
            "<:pepe:123456789067>",
            "<t:1767000000:R>",
            "6 and 7",
            "six",
            "seven",
            "ექვსი",
            "შვიდი",
            "var_67",
            "a67b",
        ]
        for text in negatives:
            with self.subTest(text=text):
                self.assertFalse(bot_mod.contains_six_seven(text))


class TestSchedulingAndHelpers(unittest.TestCase):
    def test_next_daily_run_2359(self) -> None:
        tz = ZoneInfo("Asia/Tbilisi")
        before = datetime(2026, 12, 14, 20, 30, tzinfo=tz)
        nxt = bot_mod.next_daily_run(before, 23, 59)
        self.assertEqual((nxt.year, nxt.month, nxt.day, nxt.hour, nxt.minute), (2026, 12, 14, 23, 59))

        exact = datetime(2026, 12, 14, 23, 59, tzinfo=tz)
        nxt2 = bot_mod.next_daily_run(exact, 23, 59)
        self.assertEqual((nxt2.year, nxt2.month, nxt2.day, nxt2.hour, nxt2.minute), (2026, 12, 15, 23, 59))

    def test_round_date_label(self) -> None:
        tz = ZoneInfo("Asia/Tbilisi")
        self.assertEqual(
            bot_mod.current_round_date_label(datetime(2026, 12, 14, 23, 59, 0, tzinfo=tz), 23, 59),
            "2026-12-14",
        )
        self.assertEqual(
            bot_mod.current_round_date_label(datetime(2026, 12, 15, 1, 0, 0, tzinfo=tz), 1, 0),
            "2026-12-14",
        )

    def test_parse_timeout_args(self) -> None:
        self.assertEqual(bot_mod.parse_timeout_args(""), (10, ""))
        self.assertEqual(bot_mod.parse_timeout_args("5"), (5, ""))
        self.assertEqual(bot_mod.parse_timeout_args("7m ჩუმად"), (7, "ჩუმად"))
        self.assertEqual(bot_mod.parse_timeout_args("3წთ საკმარისია"), (3, "საკმარისია"))
        self.assertEqual(bot_mod.parse_timeout_args("მხოლოდ მიზეზი"), (10, "მხოლოდ მიზეზი"))
        self.assertEqual(bot_mod.parse_timeout_args("15"), (15, ""))


class TestBotEndToEnd(unittest.IsolatedAsyncioTestCase):
    def _build_env(self, td: str):
        td_path = Path(td)
        cfg = bot_mod.BotConfig(
            token="dummy",
            announce_hour=23,
            announce_minute=59,
            timezone="Asia/Tbilisi",
            yap_min_chars=1,
            ignore_user_ids=set(),
            six_seven_hater_ids={382832082851725312},
            announce_channel_id=None,
        )
        b = bot_mod.YapLeaderboardBot(cfg)
        b.store = bot_mod.YapStatsStore(
            path=td_path / "yap_stats.json",
            history_dir=td_path / "stats_history",
        )
        bot_mod.register_commands(b)
        b.get_context = AsyncMock(return_value=MagicMock(valid=False))

        guild = MagicMock(spec=discord.Guild)
        guild.id = 1
        guild.name = "სამეგობრო"
        guild.owner_id = 500
        guild.system_channel = None
        me = make_member(999, role_pos=10)
        me.guild_permissions.moderate_members = True
        guild.me = me

        chan = MagicMock(spec=discord.TextChannel)
        chan.id = 777
        chan.send = AsyncMock()
        guild.get_channel_or_thread = lambda cid: chan if cid == 777 else None
        b.get_guild = lambda gid: guild if gid == 1 else None
        return b, guild, chan, td_path

    async def test_cumulative_char_accumulation_and_longest_message(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            b, guild, chan, _ = self._build_env(td)
            u1 = make_member(101, display_name="გიო")
            guild.get_member = lambda uid: u1 if uid == 101 else None

            await b.on_message(make_message(u1, guild, chan, "გამარჯობა"))  # 9
            await b.on_message(make_message(u1, guild, chan, "https://example.com/longlink"))  # 0 (ignored)
            await b.on_message(make_message(u1, guild, chan, "hi <@999> bro"))  # 6
            await b.on_message(make_message(u1, guild, chan, "🤷‍♂️🤷‍♂️"))  # 2
            await b.on_message(make_message(u1, guild, chan, "ა" * 40))  # 40

            stats = b.store.daily[1][101]
            self.assertEqual(stats.chars, 9 + 6 + 2 + 40)
            self.assertEqual(stats.messages, 4)
            self.assertEqual(stats.longest_message, 40)
            self.assertEqual(stats.username, "გიო")

    async def test_bots_webhooks_and_admins_skipped_from_yap_and_prizes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            b, guild, chan, _ = self._build_env(td)
            bot_user = make_member(888, is_bot=True)
            owner = make_member(500, role_pos=10, is_admin=False)
            admin = make_member(501, role_pos=8, is_admin=True)
            friend1 = make_member(101, role_pos=3)
            friend2 = make_member(102, role_pos=3)
            members = {500: owner, 501: admin, 101: friend1, 102: friend2}
            guild.get_member = lambda uid: None
            guild.fetch_member = AsyncMock(side_effect=lambda uid: members[uid])

            # Bots & webhooks ignored completely
            await b.on_message(make_message(bot_user, guild, chan, "ა" * 500))
            await b.on_message(make_message(friend1, guild, chan, "ა" * 500, webhook_id=123))
            self.assertEqual(b.store.daily, {})

            # Owner & Admin skipped for yap tracking, still get 6-7 reply
            m_owner = make_message(owner, guild, chan, "owner 67 " * 5)
            await b.on_message(m_owner)
            self.assertEqual(b.store.daily, {})
            m_owner.reply.assert_awaited_once()

            # Even pre-existing Owner/Admin entries in yap_stats.json are skipped on reveal
            b.store.record_message(1, 500, 777, 9000, "Owner")
            b.store.record_message(1, 501, 777, 8000, "Admin")
            b.store.record_message(1, 101, 777, 250, "Friend1")
            b.store.record_message(1, 102, 777, 100, "Friend2")
            for _ in range(5):
                b.store.record_six_seven(1, 501, 777)
            for _ in range(2):
                b.store.record_six_seven(1, 102, 777)

            await b.announce_daily_top_yappers()
            self.assertEqual(b.store.timeout_tokens[1].user_id, 101)
            self.assertEqual(b.store.six_seven_shields[1].user_id, 102)

    async def test_daily_archive_never_overwrites(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            b, guild, chan, td_path = self._build_env(td)
            u1 = make_member(101)
            guild.get_member = lambda uid: u1 if uid == 101 else None

            await b.on_message(make_message(u1, guild, chan, "პირველი რაუნდი"))
            await b.announce_daily_top_yappers()

            await b.on_message(make_message(u1, guild, chan, "მეორე რაუნდი"))
            await b.announce_daily_top_yappers()

            files = sorted((td_path / "stats_history").glob("*.json"))
            self.assertEqual(len(files), 2)
            self.assertTrue(files[1].name.endswith("_2.json"))
            first_json = json.loads(files[0].read_text(encoding="utf-8"))
            second_json = json.loads(files[1].read_text(encoding="utf-8"))
            self.assertEqual(first_json["guilds"]["1"]["yap_leaderboard"][0]["chars"], 14)
            self.assertEqual(second_json["guilds"]["1"]["yap_leaderboard"][0]["chars"], 12)

    async def test_timeout_prize_and_six_seven_uno_reverse(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            b, guild, chan, _ = self._build_env(td)
            yapper = make_member(101, role_pos=3)
            leader67 = make_member(102, role_pos=3)
            victim = make_member(103, role_pos=3)
            members = {101: yapper, 102: leader67, 103: victim}
            guild.get_member = lambda uid: members.get(uid)

            await b.on_message(make_message(yapper, guild, chan, "ა" * 200))
            await b.on_message(make_message(leader67, guild, chan, "6-7"))
            await b.announce_daily_top_yappers()

            timeout_cmd = b.get_command("timeout")
            self.assertIsNotNone(timeout_cmd)

            ctx = MagicMock()
            ctx.guild = guild
            ctx.author = yapper
            ctx.send = AsyncMock()

            # > 10 minutes rejected without consuming token
            await timeout_cmd.callback(ctx, victim, args="11")
            victim.timeout.assert_not_awaited()
            self.assertFalse(b.store.timeout_tokens[1].used)

            # Targeting 6-7 leader triggers Uno Reverse back onto yapper!
            await timeout_cmd.callback(ctx, leader67, args="6")
            leader67.timeout.assert_not_awaited()
            yapper.timeout.assert_awaited_once()
            self.assertEqual(yapper.timeout.call_args.args[0], timedelta(minutes=6))
            self.assertTrue(b.store.timeout_tokens[1].used)
            self.assertTrue(b.store.six_seven_shields[1].used)

            # Second attempt fails because token is used
            yapper.timeout.reset_mock()
            await timeout_cmd.callback(ctx, victim, args="5")
            victim.timeout.assert_not_awaited()

    async def test_six_seven_daily_resets_after_round_and_board_shows_daily(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            b, guild, chan, _ = self._build_env(td)
            u1 = make_member(101, role_pos=3)
            u2 = make_member(102, role_pos=3)
            members = {101: u1, 102: u2}
            guild.get_member = lambda uid: members.get(uid)

            # Day 1: u1 uses 6-7 three times
            for _ in range(3):
                await b.on_message(make_message(u1, guild, chan, "6-7"))
            self.assertEqual(b.store.six_seven_daily[1][101], 3)
            self.assertEqual(b.store.six_seven_total[1][101], 3)

            # End of Day 1 -> daily resets, all-time preserved
            await b.announce_daily_top_yappers()
            self.assertEqual(b.store.six_seven_daily, {})
            self.assertEqual(b.store.six_seven_total[1][101], 3)

            # Immediately after reset, !67 shows empty daily board (not yesterday's counts!)
            cmd_67 = b.get_command("67")
            self.assertIsNotNone(cmd_67)
            ctx = MagicMock()
            ctx.guild = guild
            ctx.send = AsyncMock()
            await cmd_67.callback(ctx)
            board_empty = ctx.send.call_args.args[0]
            self.assertIn("დღეს ჯერ არავის გამოუყენებია", board_empty)
            self.assertNotIn("🥇", board_empty)

            # Day 2: u2 uses 6-7 once -> reply starts at 1, !67 ranks u2 as #1 (not u1!)
            m_day2 = make_message(u2, guild, chan, "six seven")
            await b.on_message(m_day2)
            reply_text = m_day2.reply.call_args.args[0]
            self.assertIn("1", reply_text)

            ctx.send.reset_mock()
            await cmd_67.callback(ctx)
            board_day2 = ctx.send.call_args.args[0]
            self.assertIn("🥇 <@102> — **1-ჯერ**", board_day2)
            self.assertNotIn("🥇 <@101>", board_day2)

            # !67all still shows all-time history with u1 on top
            cmd_67all = b.get_command("67all")
            self.assertIsNotNone(cmd_67all)
            ctx.send.reset_mock()
            await cmd_67all.callback(ctx)
            board_all = ctx.send.call_args.args[0]
            self.assertIn("🥇 <@101> — **3-ჯერ**", board_all)
            self.assertIn("🥈 <@102> — **1-ჯერ**", board_all)

    async def test_six_seven_hater_gets_grandiose_reply_and_reactions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            b, guild, chan, _ = self._build_env(td)
            hater = make_member(382832082851725312, role_pos=3, display_name="Hater")
            normal = make_member(101, role_pos=3, display_name="Normal")

            m_normal = make_message(normal, guild, chan, "67")
            await b.on_message(m_normal)
            m_normal.reply.assert_awaited_once()
            self.assertFalse(m_normal.reply.call_args.kwargs.get("mention_author"))
            m_normal.add_reaction.assert_not_awaited()

            m_hater = make_message(hater, guild, chan, "ექვსი შვიდი")
            await b.on_message(m_hater)
            m_hater.reply.assert_awaited_once()
            reply_text = m_hater.reply.call_args.args[0]
            self.assertTrue(reply_text.startswith("# "))
            self.assertIn("<@382832082851725312>", reply_text)
            self.assertTrue(m_hater.reply.call_args.kwargs.get("mention_author"))
            self.assertEqual(m_hater.add_reaction.await_count, len(bot_mod.SIX_SEVEN_HATER_REACTIONS))
            self.assertEqual(b.store.six_seven_daily[1][382832082851725312], 1)


class TestRandomFeatures(unittest.IsolatedAsyncioTestCase):
    def test_template_pools_integrity_and_picker_anti_repeat(self) -> None:
        self.assertGreaterEqual(len(tpl_mod.GENERAL_ROAST_REPLIES), 40)
        self.assertGreaterEqual(len(tpl_mod.ESSAY_ROAST_REPLIES), 15)
        self.assertGreaterEqual(len(tpl_mod.LATE_NIGHT_REPLIES), 15)
        self.assertGreaterEqual(len(tpl_mod.DEAD_CHAT_MESSAGES), 20)
        self.assertGreaterEqual(len(tpl_mod.HOROSCOPE_VIBE_MESSAGES), 25)
        self.assertGreaterEqual(len(tpl_mod.DAILY_DEBATE_QUESTIONS), 25)
        self.assertGreaterEqual(len(tpl_mod.FAKE_SYSTEM_PANIC_MESSAGES), 15)
        self.assertGreaterEqual(len(tpl_mod.RANDOM_REACTION_EMOJIS), 15)
        self.assertGreaterEqual(len(tpl_mod.KEYWORD_TRIGGERS), 5)

        for tmpl in tpl_mod.HOROSCOPE_VIBE_MESSAGES:
            formatted = tmpl.format(mention="<@123>")
            self.assertIn("<@123>", formatted)

        picker = bot_mod.TemplatePicker()
        sample = ("a", "b", "c", "d", "e", "f")
        seen = [picker.pick("test", sample) for _ in range(3)]
        self.assertEqual(len(set(seen)), 3, "Picker should not repeat within half the pool size")

    async def test_keyword_essay_night_roast_cooldown_and_reactions(self) -> None:
        tz = ZoneInfo("Asia/Tbilisi")
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cfg = bot_mod.BotConfig(
                token="dummy",
                announce_hour=23,
                announce_minute=59,
                timezone="Asia/Tbilisi",
                yap_min_chars=1,
                ignore_user_ids=set(),
                six_seven_hater_ids=set(),
                announce_channel_id=None,
                random_features_enabled=True,
                random_reply_cooldown_minutes=20,
                random_reply_chance=1.0,
                random_keyword_chance=1.0,
                random_essay_min_chars=250,
                random_essay_chance=1.0,
                random_late_night_chance=1.0,
                random_reaction_chance=1.0,
                random_reaction_cooldown_minutes=5,
            )
            b = bot_mod.YapLeaderboardBot(cfg)
            b.store = bot_mod.YapStatsStore(path=td_path / "yap_stats.json", history_dir=td_path / "stats_history")
            guild = MagicMock(spec=discord.Guild)
            guild.id = 1
            guild.name = "Friends"
            chan = MagicMock(spec=discord.TextChannel)
            chan.id = 777
            u1 = make_member(101)

            t0 = datetime(2026, 12, 21, 15, 0, tzinfo=tz)

            # 1. Keyword trigger ("ბოტი") + reaction fires
            m1 = make_message(u1, guild, chan, "ეს ბოტი მაგარია")
            res1 = await b.maybe_handle_random_reply_and_reaction(m1, msg_chars=16, triggered_six_seven=False, now=t0)
            self.assertIn(res1, tpl_mod.KEYWORD_TRIGGERS[0][1])
            m1.reply.assert_awaited_once()
            m1.add_reaction.assert_awaited_once()

            # 2. Within 20-min cooldown -> text reply blocked; within 5-min reaction cooldown -> reaction blocked
            m2 = make_message(u1, guild, chan, "ხინკალი მშია ძალიან")
            res2 = await b.maybe_handle_random_reply_and_reaction(
                m2, msg_chars=20, triggered_six_seven=False, now=t0 + timedelta(minutes=2)
            )
            self.assertIsNone(res2)
            m2.reply.assert_not_awaited()
            m2.add_reaction.assert_not_awaited()

            # 3. After cooldown -> Essay roast fires on 250+ chars
            m3 = make_message(u1, guild, chan, "ა" * 300)
            res3 = await b.maybe_handle_random_reply_and_reaction(
                m3, msg_chars=300, triggered_six_seven=False, now=t0 + timedelta(minutes=25)
            )
            self.assertIn(res3, tpl_mod.ESSAY_ROAST_REPLIES)

            # 4. At 04:00 AM -> Late-night roast fires on short message
            m4 = make_message(u1, guild, chan, "როგორ ხართ")
            res4 = await b.maybe_handle_random_reply_and_reaction(
                m4, msg_chars=10, triggered_six_seven=False, now=datetime(2026, 12, 22, 4, 15, tzinfo=tz)
            )
            self.assertIn(res4, tpl_mod.LATE_NIGHT_REPLIES)

            # 5. If 6-7 already triggered -> no double reply!
            m5 = make_message(u1, guild, chan, "ბოტი 6-7")
            res5 = await b.maybe_handle_random_reply_and_reaction(
                m5, msg_chars=8, triggered_six_seven=True, now=datetime(2026, 12, 22, 16, 0, tzinfo=tz)
            )
            self.assertIsNone(res5)
            m5.reply.assert_not_awaited()

            # 6. Profanity trigger fires on swearing, does NOT false-positive on normal Georgian words
            swear_pattern, swear_replies = tpl_mod.KEYWORD_TRIGGERS[-1]
            for should_hit in ("wtf bro", "ბლიად", "ტრაკში", "sheveci", "naxui"):
                with self.subTest(swear=should_hit):
                    self.assertIsNotNone(swear_pattern.search(should_hit))
            for safe_word in ("სირცხვილი", "სირბილი", "სირია", "ყველა", "ბოდიში", "ტრაქტორი"):
                with self.subTest(safe=safe_word):
                    self.assertIsNone(swear_pattern.search(safe_word))

            m6 = make_message(u1, guild, chan, "wtf რა ხდება")
            res6 = await b.maybe_handle_random_reply_and_reaction(
                m6, msg_chars=12, triggered_six_seven=False, now=datetime(2026, 12, 22, 17, 0, tzinfo=tz)
            )
            self.assertIn(res6, swear_replies)

    async def test_dead_chat_quiet_hours_and_spontaneous_schedule(self) -> None:
        tz = ZoneInfo("Asia/Tbilisi")
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cfg = bot_mod.BotConfig(
                token="dummy",
                announce_hour=23,
                announce_minute=59,
                timezone="Asia/Tbilisi",
                yap_min_chars=1,
                ignore_user_ids=set(),
                six_seven_hater_ids=set(),
                announce_channel_id=777,
                random_features_enabled=True,
                dead_chat_hours=5,
                spontaneous_daily_enabled=True,
            )
            b = bot_mod.YapLeaderboardBot(cfg)
            b.store = bot_mod.YapStatsStore(path=td_path / "yap_stats.json", history_dir=td_path / "stats_history")

            guild = MagicMock(spec=discord.Guild)
            guild.id = 1
            guild.name = "Friends"
            guild.system_channel = None
            chan = MagicMock(spec=discord.TextChannel)
            chan.id = 777
            chan.send = AsyncMock()
            guild.get_channel_or_thread = lambda cid: chan if cid == 777 else None

            # Patch bot.guilds property via _connection or subclass? Easier: replace guilds via property patch
            with unittest.mock.patch.object(type(b), "guilds", new_callable=unittest.mock.PropertyMock, return_value=[guild]):
                b.known_active_users[1] = {101, 102}
                b.last_human_message_at[1] = datetime(2026, 12, 21, 10, 0, tzinfo=tz)

                # Quiet hours (04:00 AM) -> nothing sent even if >5h silence
                sent_night = await b.run_spontaneous_tick(now=datetime(2026, 12, 22, 4, 0, tzinfo=tz))
                self.assertEqual(sent_night, [])
                chan.send.assert_not_awaited()

                # Daytime 15:30 (>5h since 10:00) -> dead-chat revive fires ONCE
                sent_dead = await b.run_spontaneous_tick(now=datetime(2026, 12, 21, 15, 30, tzinfo=tz))
                self.assertEqual(sent_dead, [(1, "dead")])
                chan.send.assert_awaited_once()
                self.assertIn(chan.send.call_args.args[0], tpl_mod.DEAD_CHAT_MESSAGES)

                # Next tick at 15:40 -> must NOT double-post dead-chat revive!
                chan.send.reset_mock()
                sent_again = await b.run_spontaneous_tick(now=datetime(2026, 12, 21, 15, 40, tzinfo=tz))
                self.assertEqual(sent_again, [])
                chan.send.assert_not_awaited()

                # Scheduled daytime spontaneous event fires when due (after 2h spacing)
                b.last_human_message_at[1] = datetime(2026, 12, 21, 18, 0, tzinfo=tz)
                b.dead_chat_revived[1] = False
                b._daily_spontaneous_schedule[1] = (
                    "2026-12-21",
                    [datetime(2026, 12, 21, 18, 15, tzinfo=tz)],
                )
                sent_spont = await b.run_spontaneous_tick(now=datetime(2026, 12, 21, 18, 20, tzinfo=tz))
                self.assertEqual(sent_spont, [(1, "spontaneous")])
                chan.send.assert_awaited_once()


class TestDeepSeekIntegration(unittest.IsolatedAsyncioTestCase):
    def test_sanitize_ai_output_blocks_mass_mentions_and_truncates(self) -> None:
        cleaned = ds_mod.sanitize_ai_output("გამარჯობა @everyone და @HERE!")
        self.assertNotIn("@everyone", cleaned)
        self.assertNotIn("@HERE", cleaned)
        long_out = ds_mod.sanitize_ai_output("ა" * 2000, max_chars=100)
        self.assertEqual(len(long_out), 100)
        self.assertTrue(long_out.endswith("…"))

    def test_ai_usage_daily_and_monthly_limits_and_rollover(self) -> None:
        tz = ZoneInfo("Asia/Tbilisi")
        usage = ds_mod.AIUsageState()
        d1 = datetime(2026, 12, 21, 18, 0, tzinfo=tz)

        ok, _ = usage.check_budget(d1, daily_limit=1000, monthly_limit=2500)
        self.assertTrue(ok)

        usage.record(d1, 1000)
        ok, reason = usage.check_budget(d1, daily_limit=1000, monthly_limit=2500)
        self.assertFalse(ok)
        self.assertIn("დღიური", reason)

        # Next day -> daily resets, monthly keeps accumulating
        d2 = datetime(2026, 12, 22, 12, 0, tzinfo=tz)
        ok, _ = usage.check_budget(d2, daily_limit=1000, monthly_limit=2500)
        self.assertTrue(ok)
        self.assertEqual(usage.day_tokens, 0)
        self.assertEqual(usage.month_tokens, 1000)

        usage.record(d2, 1500)
        # Next day again -> daily resets, but monthly (2500/2500) blocks!
        d3 = datetime(2026, 12, 23, 12, 0, tzinfo=tz)
        ok, reason = usage.check_budget(d3, daily_limit=1000, monthly_limit=2500)
        self.assertFalse(ok)
        self.assertIn("თვიური", reason)

        # Next month -> both daily and monthly reset!
        next_month = datetime(2027, 1, 1, 10, 0, tzinfo=tz)
        ok, _ = usage.check_budget(next_month, daily_limit=1000, monthly_limit=2500)
        self.assertTrue(ok)
        self.assertEqual(usage.month_tokens, 0)
        self.assertEqual(usage.total_tokens, 2500)

    async def test_direct_mention_uses_deepseek_enforces_limit_and_persists(self) -> None:
        tz = ZoneInfo("Asia/Tbilisi")
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            stats_path = td_path / "yap_stats.json"
            cfg = bot_mod.BotConfig(
                token="dummy",
                announce_hour=23,
                announce_minute=59,
                timezone="Asia/Tbilisi",
                yap_min_chars=1,
                ignore_user_ids=set(),
                six_seven_hater_ids=set(),
                announce_channel_id=None,
                random_features_enabled=True,
                random_reply_cooldown_minutes=0,
                random_reply_chance=1.0,
                deepseek_api_key="sk-test-key",
                deepseek_model="deepseek-flash",
                deepseek_max_output_tokens=160,
                deepseek_daily_token_limit=500,
                deepseek_monthly_token_limit=5000,
                deepseek_user_cooldown_seconds=15,
                deepseek_random_reply_ratio=1.0,
            )
            b = bot_mod.YapLeaderboardBot(cfg)
            b.store = bot_mod.YapStatsStore(path=stats_path, history_dir=td_path / "stats_history")
            b.deepseek.generate_reply = AsyncMock(
                return_value=ds_mod.DeepSeekResult(
                    text="მოკლე სასაცილო პასუხი 😎",
                    prompt_tokens=300,
                    completion_tokens=200,
                    total_tokens=500,
                )
            )

            guild = MagicMock(spec=discord.Guild)
            guild.id = 1
            guild.name = "Friends"
            chan = MagicMock(spec=discord.TextChannel)
            chan.id = 777
            u1 = make_member(101, display_name="ვახო")

            t0 = datetime(2026, 12, 21, 19, 0, tzinfo=tz)
            m1 = make_message(u1, guild, chan, "რა ხდება ბოტ?")
            await b.handle_direct_ai_reply(m1, "რა ხდება ბოტ?", now=t0)
            m1.reply.assert_awaited_once()
            self.assertEqual(m1.reply.call_args.args[0], "მოკლე სასაცილო პასუხი 😎")
            self.assertEqual(b.store.ai_usage.day_tokens, 500)

            # Persisted across restart
            reloaded = bot_mod.YapStatsStore(path=stats_path, history_dir=td_path / "stats_history")
            self.assertEqual(reloaded.ai_usage.day_tokens, 500)
            b.store = reloaded

            # Second direct chat after user cooldown -> blocked by 500 daily token limit (API NOT called!)
            b.deepseek.generate_reply.reset_mock()
            m2 = make_message(u1, guild, chan, "კიდევ ერთი კითხვა")
            await b.handle_direct_ai_reply(m2, "კიდევ ერთი კითხვა", now=t0 + timedelta(seconds=30))
            b.deepseek.generate_reply.assert_not_awaited()
            self.assertIn("ლიმიტი ამოიწურა", m2.reply.call_args.args[0])

            # Random reply when AI daily limit is exhausted -> falls back cleanly to static template!
            m3 = make_message(u1, guild, chan, "ჩვეულებრივი გრძელი მესიჯი ტესტისთვის")
            res3 = await b.maybe_handle_random_reply_and_reaction(
                m3, msg_chars=36, triggered_six_seven=False, now=t0 + timedelta(minutes=5)
            )
            self.assertIn(res3, tpl_mod.GENERAL_ROAST_REPLIES)
            b.deepseek.generate_reply.assert_not_awaited()

    async def test_short_one_word_message_skipped_and_ai_skip_suppresses_reply(self) -> None:
        tz = ZoneInfo("Asia/Tbilisi")
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cfg = bot_mod.BotConfig(
                token="dummy",
                announce_hour=23,
                announce_minute=59,
                timezone="Asia/Tbilisi",
                yap_min_chars=1,
                ignore_user_ids=set(),
                six_seven_hater_ids=set(),
                announce_channel_id=None,
                random_features_enabled=True,
                random_reply_cooldown_minutes=0,
                random_reply_chance=1.0,
                deepseek_api_key="sk-test",
                deepseek_random_reply_ratio=1.0,
            )
            b = bot_mod.YapLeaderboardBot(cfg)
            b.store = bot_mod.YapStatsStore(path=td_path / "yap_stats.json", history_dir=td_path / "stats_history")
            guild = MagicMock(spec=discord.Guild)
            guild.id = 1
            chan = MagicMock(spec=discord.TextChannel)
            chan.id = 777
            nick = make_member(101, display_name="Nick")
            alex = make_member(102, display_name="Alex")
            t0 = datetime(2026, 12, 22, 19, 56, tzinfo=tz)

            # 1. Single-word name like "ალექსანდრა." must NOT trigger random general roast or AI!
            b.deepseek.generate_reply = AsyncMock()
            m_name = make_message(nick, guild, chan, "ალექსანდრა.")
            res_name = await b.maybe_handle_random_reply_and_reaction(
                m_name, msg_chars=11, triggered_six_seven=False, now=t0
            )
            self.assertIsNone(res_name)
            b.deepseek.generate_reply.assert_not_awaited()

            # 2. Reply metadata is preserved in _format_message_for_ai
            ref_msg = make_message(alex, guild, chan, "ნიკი")
            ref = MagicMock()
            ref.resolved = ref_msg
            m_reply = make_message(nick, guild, chan, "რა ხდება ძმაო რატომ დამიძახე", reference=ref)
            formatted = b._format_message_for_ai(m_reply)
            self.assertIn('replying to Alex: "ნიკი"', formatted)

            # 3. If DeepSeek returns empty text (SKIP) -> suppresses random reply cleanly!
            b.deepseek.generate_reply = AsyncMock(
                return_value=ds_mod.DeepSeekResult(text="", prompt_tokens=100, completion_tokens=2, total_tokens=102)
            )
            res_skip = await b.maybe_handle_random_reply_and_reaction(
                m_reply, msg_chars=28, triggered_six_seven=False, now=t0 + timedelta(minutes=1)
            )
            self.assertIsNone(res_skip)
            m_reply.reply.assert_not_awaited()
            self.assertEqual(b.deepseek.gif_model, "deepseek-flash")

    async def test_self_harm_zero_token_guard_and_per_user_daily_limits(self) -> None:
        tz = ZoneInfo("Asia/Tbilisi")
        for phrase in ("თავის მოკვლა მინდა", "თვითმკვლელობა", "i want to die", "suicide", "tavis mokvla"):
            with self.subTest(phrase=phrase):
                self.assertTrue(ds_mod.contains_self_harm_signal(phrase))
        for safe in ("დღეს კარგი ამინდია", "ხინკალი მშია", "ბიტკოინი ავარდა"):
            with self.subTest(safe=safe):
                self.assertFalse(ds_mod.contains_self_harm_signal(safe))

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            stats_path = td_path / "yap_stats.json"
            cfg = bot_mod.BotConfig(
                token="dummy",
                announce_hour=23,
                announce_minute=59,
                timezone="Asia/Tbilisi",
                yap_min_chars=1,
                ignore_user_ids=set(),
                six_seven_hater_ids=set(),
                announce_channel_id=None,
                random_features_enabled=True,
                deepseek_api_key="sk-test",
                deepseek_daily_token_limit=50_000,
                deepseek_monthly_token_limit=500_000,
                deepseek_user_daily_request_limit=2,
                deepseek_user_daily_token_limit=4_000,
                deepseek_user_cooldown_seconds=0,
            )
            b = bot_mod.YapLeaderboardBot(cfg)
            b.store = bot_mod.YapStatsStore(path=stats_path, history_dir=td_path / "stats_history")
            b.get_context = AsyncMock(return_value=MagicMock(valid=False))
            b.deepseek.generate_reply = AsyncMock(
                return_value=ds_mod.DeepSeekResult(text="ოკეი 😄", prompt_tokens=100, completion_tokens=20, total_tokens=120)
            )

            guild = MagicMock(spec=discord.Guild)
            guild.id = 1
            guild.name = "Friends"
            guild.owner_id = 999
            chan = MagicMock(spec=discord.TextChannel)
            chan.id = 777
            u1 = make_member(101, display_name="UserA")
            u2 = make_member(102, display_name="UserB")
            t0 = datetime(2026, 12, 22, 20, 15, tzinfo=tz)

            # 1. Self-harm direct message -> 0 tokens, calm support message, DeepSeek NOT called!
            m_sh = make_message(u1, guild, chan, "თვითმკვლელობა მინდა დამელაპარაკე")
            await b.handle_direct_ai_reply(m_sh, m_sh.content, now=t0)
            b.deepseek.generate_reply.assert_not_awaited()
            self.assertEqual(b.store.ai_usage.day_tokens, 0)
            self.assertIn("112", m_sh.reply.call_args.args[0])

            # 2. Background self-harm message -> ignored completely (no AI, no roast, no channel_context pollution)
            m_bg = make_message(u1, guild, chan, "i want to die bro")
            await b.on_message(m_bg)
            b.deepseek.generate_reply.assert_not_awaited()
            m_bg.reply.assert_not_awaited()
            self.assertEqual(len(b.channel_context.get(777, ())), 0)

            # 3. Per-user daily limit (2 requests): UserA uses 2, 3rd blocked; UserB still works!
            await b.handle_direct_ai_reply(make_message(u1, guild, chan, "კითხვა 1"), "კითხვა 1", now=t0)
            await b.handle_direct_ai_reply(make_message(u1, guild, chan, "კითხვა 2"), "კითხვა 2", now=t0)
            self.assertEqual(b.store.ai_usage.user_day_requests["101"], 2)

            b.deepseek.generate_reply.reset_mock()
            m_u1_blocked = make_message(u1, guild, chan, "კითხვა 3")
            await b.handle_direct_ai_reply(m_u1_blocked, "კითხვა 3", now=t0)
            b.deepseek.generate_reply.assert_not_awaited()
            self.assertIn("შენი დღიური AI ლიმიტი ამოიწურა", m_u1_blocked.reply.call_args.args[0])

            # UserB is unaffected by UserA's personal cap!
            m_u2_ok = make_message(u2, guild, chan, "გამარჯობა")
            await b.handle_direct_ai_reply(m_u2_ok, "გამარჯობა", now=t0)
            b.deepseek.generate_reply.assert_awaited_once()
            self.assertEqual(m_u2_ok.reply.call_args.args[0], "ოკეი 😄")

            # Persisted across restart & resets next day
            reloaded = bot_mod.YapStatsStore(path=stats_path, history_dir=td_path / "stats_history")
            self.assertEqual(reloaded.ai_usage.user_day_requests["101"], 2)
            ok_next_day, _ = reloaded.can_use_ai(
                now=t0 + timedelta(days=1),
                daily_limit=50_000,
                monthly_limit=500_000,
                user_id=101,
                user_daily_req_limit=2,
                user_daily_token_limit=4_000,
            )
            self.assertTrue(ok_next_day)


class TestVIPTargetMechanics(unittest.IsolatedAsyncioTestCase):
    def test_captcha_answer_matching_and_tech_triggers(self) -> None:
        sq_spec = vip_mod.CAPTCHA_SPECS[0]  # side=5 -> 25
        self.assertTrue(vip_mod.check_captcha_answer(sq_spec, "25"))
        self.assertTrue(vip_mod.check_captcha_answer(sq_spec, "25-ია ძმაო"))
        self.assertFalse(vip_mod.check_captcha_answer(sq_spec, "10"))

        css_spec = [s for s in vip_mod.CAPTCHA_SPECS if s.is_css_troll][0]
        self.assertTrue(vip_mod.check_captcha_answer(css_spec, "display: flex"))
        self.assertIn("Safari", css_spec.success_reply)

        # Every tech stack keyword hits its trigger
        samples = ("golang", "zig", "css flex", "react todo", ".net c#", "python", "lmarena", "კვადრატის ფართობი")
        for sample in samples:
            with self.subTest(sample=sample):
                matched = any(p.search(sample) for p, _ in vip_mod.VIP_TECH_TRIGGERS)
                self.assertTrue(matched, f"Expected VIP tech trigger for {sample!r}")

    async def test_vip_captcha_catchphrase_incidents_watermark_entrance_and_ai_prompt(self) -> None:
        tz = ZoneInfo("Asia/Tbilisi")
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            stats_path = td_path / "yap_stats.json"
            cfg = bot_mod.BotConfig(
                token="dummy",
                announce_hour=23,
                announce_minute=59,
                timezone="Asia/Tbilisi",
                yap_min_chars=1,
                ignore_user_ids=set(),
                six_seven_hater_ids={382832082851725312},
                announce_channel_id=None,
                random_features_enabled=True,
                deepseek_api_key="sk-test",
                vip_target_user_id=382832082851725312,
                vip_reply_cooldown_minutes=0,
                vip_entrance_hours=3,
                vip_reaction_chance=0.0,
            )
            b = bot_mod.YapLeaderboardBot(cfg)
            b.store = bot_mod.YapStatsStore(path=stats_path, history_dir=td_path / "stats_history")
            bot_mod.register_commands(b)
            b.get_context = AsyncMock(return_value=MagicMock(valid=False))
            b.deepseek.generate_reply = AsyncMock(
                return_value=ds_mod.DeepSeekResult(
                    text="Python და CSS მაგარია 🐍🎨",
                    prompt_tokens=100,
                    completion_tokens=40,
                    total_tokens=140,
                )
            )

            guild = MagicMock(spec=discord.Guild)
            guild.id = 1
            guild.name = "Friends"
            guild.owner_id = 500
            chan = MagicMock(spec=discord.TextChannel)
            chan.id = 777
            chan.send = AsyncMock()

            vip = make_member(382832082851725312, display_name="ZigKing")
            normal = make_member(101, display_name="NormalUser")

            # 1. Watermark only appears for VIP, not for normal users
            self.assertTrue(b.vip_watermark(vip.id).startswith("\n\n"))
            self.assertEqual(b.vip_watermark(normal.id), "")

            # 2. Interactive CAPTCHA pass & fail
            spec_sq = vip_mod.CAPTCHA_SPECS[0]  # 5x5 = 25
            await b.launch_vip_captcha(
                channel=chan,
                guild_id=1,
                channel_id=777,
                target_user_id=vip.id,
                spec=spec_sq,
                timeout_seconds=0,
            )
            m_ans = make_message(vip, guild, chan, "25")
            resolved = await b.resolve_vip_captcha_if_active(m_ans)
            self.assertTrue(resolved)
            self.assertIn("Verification Passed", m_ans.reply.call_args.args[0])
            self.assertEqual(b.active_captchas, {})

            # Wrong answer
            await b.launch_vip_captcha(
                channel=chan,
                guild_id=1,
                channel_id=777,
                target_user_id=vip.id,
                spec=spec_sq,
                timeout_seconds=0,
            )
            m_wrong = make_message(vip, guild, chan, "999")
            await b.resolve_vip_captcha_if_active(m_wrong)
            self.assertIn("CAPTCHA ჩაიჭრა", m_wrong.reply.call_args.args[0])

            # 3. Catchphrase "ვის არ მოსვლია" increments counter & logs Incident Report persistently
            t0 = datetime(2026, 12, 21, 15, 0, tzinfo=tz)
            m_catch = make_message(vip, guild, chan, "კაი ახლა, ვის არ მოსვლია ეგ")
            await b.handle_vip_catchphrase(m_catch, now=t0)
            m_catch.reply.assert_awaited_once()
            self.assertIn("INCIDENT REPORT #1", m_catch.reply.call_args.args[0])

            reloaded = bot_mod.YapStatsStore(path=stats_path, history_dir=td_path / "stats_history")
            self.assertEqual(reloaded.vip_catchphrase_count[1], 1)
            self.assertEqual(len(reloaded.vip_incidents[1]), 1)
            b.store = reloaded

            # 4. !incident and !incidents commands
            inc_cmd = b.get_command("incident")
            incs_cmd = b.get_command("incidents")
            ctx_inc = MagicMock(guild=guild, author=normal, send=AsyncMock())
            await inc_cmd.callback(ctx_inc, summary="CSS-ში div ვერ გააცენტრა")
            self.assertIn("INCIDENT REPORT #2", ctx_inc.send.call_args.args[0])

            ctx_inc.send.reset_mock()
            await incs_cmd.callback(ctx_inc)
            self.assertIn("#1", ctx_inc.send.call_args.args[0])
            self.assertIn("#2", ctx_inc.send.call_args.args[0])

            # 5. Entrance Alert after 4 hours silence
            m_ret = make_message(vip, guild, chan, "სალამი")
            handled = await b.maybe_handle_vip_message(
                m_ret,
                msg_chars=6,
                prev_vip_seen=t0,
                now=t0 + timedelta(hours=4),
            )
            self.assertTrue(handled)
            m_ret.reply.assert_awaited_once()

            # 6. Direct AI reply to VIP uses Anti-Purist System Prompt + appends Watermark!
            m_ai = make_message(vip, guild, chan, "Python ნაგავია")
            await b.handle_direct_ai_reply(m_ai, "Python ნაგავია", now=t0 + timedelta(hours=5))
            call_kwargs = b.deepseek.generate_reply.call_args.kwargs
            self.assertEqual(call_kwargs["system_prompt_override"], vip_mod.VIP_ANTI_PURIST_SYSTEM_PROMPT)
            ai_sent = m_ai.reply.call_args.args[0]
            self.assertIn("Python და CSS მაგარია", ai_sent)
            self.assertIn("\n\n", ai_sent)  # Watermark appended!


class TestAIGifIntegration(unittest.IsolatedAsyncioTestCase):
    def test_clean_gif_query_and_extractors(self) -> None:
        self.assertEqual(ds_mod.clean_gif_query('"suspicious side eye!"'), "suspicious side eye")
        self.assertIsNone(ds_mod.clean_gif_query("NONE"))
        self.assertIsNone(ds_mod.clean_gif_query("none."))
        self.assertIsNone(ds_mod.clean_gif_query("   "))

        giphy_payload = {
            "data": [
                {"images": {"original": {"url": "https://media1.giphy.com/media/abc/giphy.gif"}}},
                {"url": "https://giphy.com/gifs/def"},
            ]
        }
        self.assertEqual(
            gif_mod.extract_giphy_urls(giphy_payload),
            ["https://media1.giphy.com/media/abc/giphy.gif", "https://giphy.com/gifs/def"],
        )

        klipy_payload = {
            "result": True,
            "data": {
                "data": [
                    {"file": {"gif": {"url": "https://static.klipy.com/ii/1/cat.gif"}}},
                    {"file": {"hd": {"gif": {"url": "https://static.klipy.com/ii/2/dog.gif"}}}},
                ]
            },
        }
        self.assertEqual(
            gif_mod.extract_klipy_urls(klipy_payload),
            ["https://static.klipy.com/ii/1/cat.gif", "https://static.klipy.com/ii/2/dog.gif"],
        )

    async def test_ai_only_guarantee_cooldown_and_gif_command(self) -> None:
        tz = ZoneInfo("Asia/Tbilisi")
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cfg = bot_mod.BotConfig(
                token="dummy",
                announce_hour=23,
                announce_minute=59,
                timezone="Asia/Tbilisi",
                yap_min_chars=1,
                ignore_user_ids=set(),
                six_seven_hater_ids=set(),
                announce_channel_id=None,
                deepseek_api_key="sk-test",
                deepseek_daily_token_limit=500,
                deepseek_monthly_token_limit=5000,
                giphy_api_key="giphy-test-key",
                ai_gif_enabled=True,
                ai_gif_chance=1.0,
                ai_gif_cooldown_minutes=10,
            )
            b = bot_mod.YapLeaderboardBot(cfg)
            b.store = bot_mod.YapStatsStore(path=td_path / "yap_stats.json", history_dir=td_path / "stats_history")
            bot_mod.register_commands(b)
            b.gif_client.search_gif = AsyncMock(return_value="https://media.giphy.com/media/123/giphy.gif")

            guild = MagicMock(spec=discord.Guild)
            guild.id = 1
            guild.name = "Friends"
            chan = MagicMock(spec=discord.TextChannel)
            chan.id = 777
            u1 = make_member(101, display_name="გიო")
            t0 = datetime(2026, 12, 22, 18, 0, tzinfo=tz)

            # 1. If AI returns NONE -> NO GIF sent, gif search NOT called, tokens still recorded
            b.deepseek.generate_gif_query = AsyncMock(
                return_value=ds_mod.DeepSeekResult(text="", prompt_tokens=80, completion_tokens=5, total_tokens=85)
            )
            m1 = make_message(u1, guild, chan, "რაღაც ჩვეულებრივი ტექსტი")
            url1 = await b.maybe_send_ai_gif(m1, msg_chars=24, is_vip=False, now=t0)
            self.assertIsNone(url1)
            b.gif_client.search_gif.assert_not_awaited()
            m1.reply.assert_not_awaited()
            self.assertEqual(b.store.ai_usage.day_tokens, 85)

            # 2. If AI returns thematic query -> searches GIF with exact AI query and replies!
            b.deepseek.generate_gif_query = AsyncMock(
                return_value=ds_mod.DeepSeekResult(
                    text="dramatic facepalm",
                    prompt_tokens=90,
                    completion_tokens=10,
                    total_tokens=100,
                )
            )
            m2 = make_message(u1, guild, chan, "ისევ წავაგეთ ბოლო წამზე ძმაო")
            url2 = await b.maybe_send_ai_gif(m2, msg_chars=29, is_vip=False, now=t0 + timedelta(minutes=1))
            self.assertEqual(url2, "https://media.giphy.com/media/123/giphy.gif")
            b.gif_client.search_gif.assert_awaited_once_with("dramatic facepalm")
            m2.reply.assert_awaited_once_with("https://media.giphy.com/media/123/giphy.gif", mention_author=False)

            # 3. Within 10-min cooldown -> skipped without calling AI or GIF API
            b.deepseek.generate_gif_query.reset_mock()
            b.gif_client.search_gif.reset_mock()
            m3 = make_message(u1, guild, chan, "კიდევ ერთი ტექსტი მალევე")
            url3 = await b.maybe_send_ai_gif(m3, msg_chars=25, is_vip=False, now=t0 + timedelta(minutes=3))
            self.assertIsNone(url3)
            b.deepseek.generate_gif_query.assert_not_awaited()

            # 4. !gif command works on demand and respects daily token budget hard-stop
            gif_cmd = b.get_command("gif")
            ctx = MagicMock(guild=guild, channel=chan, author=u1, send=AsyncMock())
            b.deepseek.generate_gif_query = AsyncMock(
                return_value=ds_mod.DeepSeekResult(
                    text="cat coding",
                    prompt_tokens=300,
                    completion_tokens=15,
                    total_tokens=315,  # brings day total to 500/500!
                )
            )
            await gif_cmd.callback(ctx, topic="როცა კოდი მუშაობს")
            ctx.send.assert_awaited_once_with("https://media.giphy.com/media/123/giphy.gif")

            # Now budget is 500/500 -> NO GIF sent, AI and GIPHY NOT called!
            b.deepseek.generate_gif_query.reset_mock()
            b.gif_client.search_gif.reset_mock()
            ctx.send.reset_mock()
            b.last_ai_user_at.clear()
            await gif_cmd.callback(ctx, topic="კიდევ ერთი")
            b.deepseek.generate_gif_query.assert_not_awaited()
            b.gif_client.search_gif.assert_not_awaited()
            self.assertIn("ლიმიტი ამოიწურა", ctx.send.call_args.args[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)

