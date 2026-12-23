"""Unit test suite for Discord Bot v2.0 (Economy, Casino, Bets, AI Court, Quotes, Recap)."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import discord

from bot import (
    DAILY_BASE_REWARD,
    DAILY_STREAK_STEP,
    FriendBotV2,
    current_round_date_label,
    next_daily_run,
    parse_bet_amount,
)
from casino_views import (
    BlackjackView,
    DuelView,
    PredictionView,
    evaluate_roulette,
    hand_value,
    parse_coin_side,
    parse_roulette_choice,
    roulette_color,
)
from court_views import (
    FALSE_ACCUSATION_FINE,
    WHO_SAID_IT_REWARD,
    CourtTrialView,
    WhoSaidItView,
    build_quote_embed,
    compute_court_verdict,
    pick_who_said_it_round,
)
from deepseek_client import (
    SELF_HARM_SUPPORT_MESSAGE,
    DeepSeekResult,
    contains_self_harm_signal,
    sanitize_ai_output,
)
from scapegoat_views import (
    ASM_ACCEPT_REWARD,
    DEFAULT_SCAPEGOAT_NAME,
    DEFAULT_SCAPEGOAT_USER_ID,
    AsmTicketView,
    BlameOrderView,
)
from trade_views import TradeOfferView, roll_crate_item
from v2_store import ALL_ITEMS, CRATE_PRICE, SHOP_ITEMS, STARTING_BALANCE, V2Store

TZ = ZoneInfo("Asia/Tbilisi")


def _make_user(uid: int, name: str = "Player", bot: bool = False, admin: bool = False) -> MagicMock:
    u = MagicMock(spec=discord.Member)
    u.id = uid
    u.display_name = name
    u.mention = f"<@{uid}>"
    u.bot = bot
    u.guild_permissions = SimpleNamespace(administrator=admin)
    u.top_role = 10 if admin else 5
    return u


def _make_interaction(user: MagicMock) -> MagicMock:
    inter = MagicMock(spec=discord.Interaction)
    inter.user = user
    inter.response = MagicMock()
    inter.response.send_message = AsyncMock()
    inter.response.edit_message = AsyncMock()
    inter.response.defer = AsyncMock()
    inter.message = MagicMock()
    inter.message.edit = AsyncMock()
    return inter


class TestV2Store(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        self.store = V2Store(path=root / "v2_data.json", history_dir=root / "v2_history")

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_starting_balance_and_persistence(self) -> None:
        prof = self.store.get_user(1, 100)
        self.assertEqual(prof.balance, STARTING_BALANCE)
        self.store.adjust_balance(1, 100, 250)
        self.store.add_item(1, 100, "shield", 2)

        reloaded = V2Store(path=self.store.path, history_dir=self.store.history_dir)
        prof2 = reloaded.get_user(1, 100)
        self.assertEqual(prof2.balance, STARTING_BALANCE + 250)
        self.assertEqual(prof2.items.get("shield"), 2)

        self.assertTrue(reloaded.consume_item(1, 100, "shield"))
        self.assertEqual(reloaded.get_user(1, 100).items.get("shield"), 1)
        self.assertTrue(reloaded.consume_item(1, 100, "shield"))
        self.assertNotIn("shield", reloaded.get_user(1, 100).items)
        self.assertFalse(reloaded.consume_item(1, 100, "shield"))

    def test_prediction_market_parimutuel_and_cancel(self) -> None:
        now = datetime(2026, 12, 23, 18, 0, tzinfo=TZ)
        m = self.store.create_prediction(1, 10, 100, "დააგვიანებს ნიკა?", now)

        ok, _ = self.store.place_prediction_bet(1, m.id, 101, "yes", 200)
        self.assertTrue(ok)
        # Cannot bet on opposite side
        ok_opp, err = self.store.place_prediction_bet(1, m.id, 101, "no", 100)
        self.assertFalse(ok_opp)
        self.assertIn("ორივე მხარეს", err)

        ok2, _ = self.store.place_prediction_bet(1, m.id, 102, "yes", 600)
        ok3, _ = self.store.place_prediction_bet(1, m.id, 103, "no", 400)
        self.assertTrue(ok2 and ok3)

        # Total pool = 200 + 600 + 400 = 1200. Yes pool = 800.
        # User 101 share = 1200 * (200/800) = 300; User 102 share = 1200 * (600/800) = 900.
        ok_res, _, payouts = self.store.resolve_prediction(1, m.id, "yes")
        self.assertTrue(ok_res)
        self.assertEqual(payouts[101], 300)
        self.assertEqual(payouts[102], 900)
        self.assertEqual(self.store.get_user(1, 101).balance, STARTING_BALANCE - 200 + 300)
        self.assertEqual(self.store.get_user(1, 102).balance, STARTING_BALANCE - 600 + 900)
        self.assertEqual(self.store.get_user(1, 103).balance, STARTING_BALANCE - 400)

        # Cancel market refunds everyone
        m2 = self.store.create_prediction(1, 10, 100, "გაუქმდება?", now)
        self.store.place_prediction_bet(1, m2.id, 201, "yes", 300)
        self.store.place_prediction_bet(1, m2.id, 202, "no", 500)
        ok_c, _, refunds = self.store.resolve_prediction(1, m2.id, None)
        self.assertTrue(ok_c)
        self.assertEqual(refunds[201], 300)
        self.assertEqual(refunds[202], 500)
        self.assertEqual(self.store.get_user(1, 201).balance, STARTING_BALANCE)
        self.assertEqual(self.store.get_user(1, 202).balance, STARTING_BALANCE)

    def test_daily_archive_never_overwrites(self) -> None:
        p1 = self.store.save_daily_archive("2026-12-23", "2026-12-23T23:59:00+04:00", {"1": {"total_messages": 10}})
        p2 = self.store.save_daily_archive("2026-12-23", "2026-12-23T23:59:30+04:00", {"1": {"total_messages": 20}})
        assert p1 is not None and p2 is not None
        self.assertNotEqual(p1, p2)
        self.assertEqual(p1.name, "2026-12-23.json")
        self.assertEqual(p2.name, "2026-12-23_2.json")
        self.assertEqual(json.loads(p1.read_text(encoding="utf-8"))["guilds"]["1"]["total_messages"], 10)
        self.assertEqual(json.loads(p2.read_text(encoding="utf-8"))["guilds"]["1"]["total_messages"], 20)


class TestCasinoEngines(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        self.store = V2Store(path=root / "v2_data.json", history_dir=root / "v2_history")

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_blackjack_hand_values(self) -> None:
        self.assertEqual(hand_value([("A", "♠️"), ("K", "♥️")]), 21)
        self.assertEqual(hand_value([("A", "♠️"), ("A", "♥️"), ("9", "♦️")]), 21)
        self.assertEqual(hand_value([("A", "♠️"), ("9", "♥️"), ("5", "♦️")]), 15)
        self.assertEqual(hand_value([("K", "♠️"), ("Q", "♥️"), ("5", "♦️")]), 25)

    async def test_blackjack_natural_and_bust_payouts(self) -> None:
        player = _make_user(101, "Nika")
        self.store.adjust_balance(1, 101, -200)  # Bet deducted upfront -> 800
        view = BlackjackView(self.store, 1, player, bet=200)
        view.player_hand = [("A", "♠️"), ("K", "♥️")]
        view.dealer_hand = [("10", "♦️"), ("8", "♣️")]
        embed = view.settle(natural_check=True)
        self.assertIn("BLACKJACK", embed.description or "")
        # Payout 200 * 2.5 = 500 -> 800 + 500 = 1300
        self.assertEqual(self.store.get_user(1, 101).balance, 1300)

        # Bust scenario
        self.store.adjust_balance(1, 101, -100)  # 1200
        view2 = BlackjackView(self.store, 1, player, bet=100)
        view2.player_hand = [("K", "♠️"), ("Q", "♥️"), ("5", "♦️")]
        view2.dealer_hand = [("7", "♦️"), ("8", "♣️")]
        embed2 = view2.settle()
        self.assertIn("გადაცდი 21-ს", embed2.description or "")
        self.assertEqual(self.store.get_user(1, 101).balance, 1200)

    def test_roulette_and_coinflip_helpers(self) -> None:
        self.assertEqual(parse_roulette_choice("წითელი"), ("color", "red"))
        self.assertEqual(parse_roulette_choice("შავი"), ("color", "black"))
        self.assertEqual(parse_roulette_choice("მწვანე"), ("color", "green"))
        self.assertEqual(parse_roulette_choice("ლუწი"), ("parity", "even"))
        self.assertEqual(parse_roulette_choice("კენტი"), ("parity", "odd"))
        self.assertEqual(parse_roulette_choice("17"), ("number", 17))
        self.assertIsNone(parse_roulette_choice("37"))

        self.assertEqual(roulette_color(0)[0], "green")
        self.assertEqual(evaluate_roulette("color", "green", 0, 100), 1400)
        self.assertEqual(evaluate_roulette("number", 17, 17, 100), 3600)
        self.assertEqual(evaluate_roulette("parity", "even", 0, 100), 0)
        self.assertEqual(evaluate_roulette("parity", "even", 12, 100), 200)
        self.assertEqual(parse_coin_side("არიოლი"), "heads")
        self.assertEqual(parse_coin_side("რეშკა"), "tails")
        self.assertIsNone(parse_coin_side("other"))

    def test_parse_bet_amount(self) -> None:
        self.assertEqual(parse_bet_amount("all", 1000)[0], 1000)
        self.assertEqual(parse_bet_amount("half", 1000)[0], 500)
        self.assertEqual(parse_bet_amount("250", 1000)[0], 250)
        self.assertIsNone(parse_bet_amount("5", 1000)[0])
        self.assertIsNone(parse_bet_amount("1500", 1000)[0])

    async def test_duel_accept_transfers_coins(self) -> None:
        p1 = _make_user(101, "Alice")
        p2 = _make_user(102, "Bob")
        view = DuelView(self.store, 1, p1, p2, bet=300)
        inter = _make_interaction(p2)

        with patch("casino_views.random.randint", side_effect=[85, 20]):
            await view.accept_btn.callback(inter)

        self.assertTrue(view.resolved)
        self.assertEqual(self.store.get_user(1, 101).balance, STARTING_BALANCE + 300)
        self.assertEqual(self.store.get_user(1, 102).balance, STARTING_BALANCE - 300)

    async def test_prediction_view_buttons_and_admin_settle(self) -> None:
        now = datetime(2026, 12, 23, 18, 0, tzinfo=TZ)
        m = self.store.create_prediction(1, 10, 100, "მოვა წვიმა?", now)
        view = PredictionView(self.store, 1, m.id)

        voter1 = _make_user(101, "V1")
        voter2 = _make_user(102, "V2")
        creator = _make_user(100, "Creator")

        await view.yes_100.callback(_make_interaction(voter1))
        await view.no_100.callback(_make_interaction(voter2))
        # Non-creator non-admin cannot resolve
        non_admin_inter = _make_interaction(voter1)
        await view.win_yes.callback(non_admin_inter)
        non_admin_inter.response.send_message.assert_awaited()
        self.assertEqual(self.store.get_prediction(1, m.id).status, "open")

        # Creator resolves YES
        await view.win_yes.callback(_make_interaction(creator))
        self.assertEqual(self.store.get_prediction(1, m.id).status, "resolved")
        self.assertEqual(self.store.get_user(1, 101).balance, STARTING_BALANCE + 100)
        self.assertEqual(self.store.get_user(1, 102).balance, STARTING_BALANCE - 100)


class TestCourtAndQuotes(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        self.store = V2Store(path=root / "v2_data.json", history_dir=root / "v2_history")

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_verdict_presumption_of_innocence(self) -> None:
        self.assertEqual(compute_court_verdict(0, 0), "not_guilty")
        self.assertEqual(compute_court_verdict(2, 2), "not_guilty")
        self.assertEqual(compute_court_verdict(3, 2), "guilty")

    async def test_court_guilty_with_lawyer_halves_fine_and_calls_ai_judge(self) -> None:
        plaintiff = _make_user(101, "Plaintiff")
        defendant = _make_user(102, "Defendant")
        juror = _make_user(103, "Juror")
        self.store.add_item(1, 102, "lawyer", 1)

        judge_cb = AsyncMock(return_value="მოსამართლის AI განაჩენი: დამნაშავეა!")
        view = CourtTrialView(
            store=self.store,
            guild_id=1,
            plaintiff=plaintiff,
            defendant=defendant,
            charge="დააგვიანა 2 საათით",
            date_str="2026-12-23",
            judge_callback=judge_cb,
        )

        # Plaintiff cannot vote
        p_inter = _make_interaction(plaintiff)
        await view.guilty_btn.callback(p_inter)
        p_inter.response.send_message.assert_awaited()
        self.assertEqual(len(view.guilty_voters), 0)

        # Juror votes guilty
        await view.guilty_btn.callback(_make_interaction(juror))
        self.assertEqual(view.guilty_voters, {103})

        # Settle with base fine 400 -> halved by lawyer to 200
        with patch("court_views.random.randint", return_value=400):
            embed = await view.finalize()

        assert embed is not None
        self.assertIn("დამნაშავეა", embed.title or "")
        self.assertEqual(self.store.get_user(1, 102).balance, STARTING_BALANCE - 200)
        self.assertEqual(self.store.get_user(1, 101).balance, STARTING_BALANCE + 200)
        self.assertNotIn("lawyer", self.store.get_user(1, 102).items)
        judge_cb.assert_awaited_once()
        self.assertEqual(len(self.store.cases[1]), 1)

    async def test_court_not_guilty_fines_plaintiff_and_falls_back_without_ai(self) -> None:
        plaintiff = _make_user(101, "Plaintiff")
        defendant = _make_user(102, "Defendant")
        view = CourtTrialView(
            store=self.store,
            guild_id=1,
            plaintiff=plaintiff,
            defendant=defendant,
            charge="უსაფუძვლო ბრალდება",
            date_str="2026-12-23",
            judge_callback=None,
        )
        embed = await view.finalize()
        assert embed is not None
        self.assertIn("უდანაშაულოა", embed.title or "")
        self.assertEqual(self.store.get_user(1, 101).balance, STARTING_BALANCE - FALSE_ACCUSATION_FINE)
        self.assertEqual(self.store.get_user(1, 102).balance, STARTING_BALANCE + FALSE_ACCUSATION_FINE)
        self.assertEqual(self.store.get_user(1, 102).court_not_guilty, 1)

    async def test_quote_museum_and_who_said_it(self) -> None:
        q1 = self.store.add_quote(1, 201, "Nika", "ვის არ მოსვლია", "Vaxo", "2026-12-23")
        # Only 1 author -> cannot play !who yet
        self.assertIsNone(pick_who_said_it_round(self.store.quotes[1]))

        self.store.add_quote(1, 202, "Luka", "React მარტივია", "Vaxo", "2026-12-23")
        embed = build_quote_embed(q1)
        self.assertIn("ვის არ მოსვლია", embed.description or "")

        picked = pick_who_said_it_round(self.store.quotes[1])
        assert picked is not None
        quote, candidates = picked
        self.assertEqual(len(candidates), 2)

        view = WhoSaidItView(self.store, 1, quote, candidates)
        guesser1 = _make_user(301, "WrongGuesser")
        guesser2 = _make_user(302, "RightGuesser")
        wrong_id = next(aid for aid, _ in candidates if aid != quote.author_id)

        inter_wrong = _make_interaction(guesser1)
        await view.handle_guess(inter_wrong, wrong_id)
        inter_wrong.response.send_message.assert_awaited()
        self.assertFalse(view.solved)

        # Same user cannot guess twice
        inter_dup = _make_interaction(guesser1)
        await view.handle_guess(inter_dup, quote.author_id)
        self.assertFalse(view.solved)

        # Correct user wins +150
        inter_right = _make_interaction(guesser2)
        await view.handle_guess(inter_right, quote.author_id)
        self.assertTrue(view.solved)
        self.assertEqual(self.store.get_user(1, 302).balance, STARTING_BALANCE + WHO_SAID_IT_REWARD)


class TestBotV2BehaviorAndGuards(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        self.store = V2Store(path=root / "v2_data.json", history_dir=root / "v2_history")

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_schedule_and_date_label_helpers(self) -> None:
        dt = datetime(2026, 12, 23, 23, 50, tzinfo=TZ)
        nxt = next_daily_run(dt, 23, 59)
        self.assertEqual(nxt, datetime(2026, 12, 23, 23, 59, tzinfo=TZ))
        self.assertEqual(current_round_date_label(nxt, 23), "2026-12-23")

        dt_after = datetime(2026, 12, 23, 23, 59, 5, tzinfo=TZ)
        self.assertEqual(next_daily_run(dt_after, 23, 59), datetime(2026, 12, 24, 23, 59, tzinfo=TZ))
        self.assertEqual(current_round_date_label(datetime(2026, 12, 24, 1, 0, tzinfo=TZ), 1), "2026-12-23")

    async def test_zero_spam_on_regular_messages(self) -> None:
        bot = FriendBotV2(store=self.store)
        msg = MagicMock(spec=discord.Message)
        msg.author = _make_user(101, "Chatter")
        msg.webhook_id = None
        msg.guild = MagicMock()
        msg.guild.id = 1
        msg.channel = MagicMock()
        msg.channel.id = 55
        msg.content = "გამარჯობა 67 react python go css!"
        msg.reply = AsyncMock()
        msg.add_reaction = AsyncMock()
        msg.channel.send = AsyncMock()

        fake_ctx = SimpleNamespace(valid=False)
        with patch.object(bot, "get_context", AsyncMock(return_value=fake_ctx)):
            await bot.on_message(msg)

        # Must NOT reply, react, or send anything!
        msg.reply.assert_not_awaited()
        msg.add_reaction.assert_not_awaited()
        msg.channel.send.assert_not_awaited()
        # Only silently recorded message count for 23:59 recap
        self.assertEqual(self.store.daily[1].messages_by_user["101"], 1)
        self.assertEqual(self.store.last_channel[1], 55)

    async def test_daily_recap_posts_embed_and_archives(self) -> None:
        bot = FriendBotV2(store=self.store, announce_hour=23, announce_minute=59)
        self.store.record_human_message(1, 101, 55)
        self.store.record_human_message(1, 101, 55)
        self.store.record_casino_result(1, 101, 450)

        fake_channel = MagicMock(spec=discord.TextChannel)
        fake_channel.id = 55
        fake_channel.permissions_for = MagicMock(return_value=SimpleNamespace(send_messages=True))
        fake_channel.send = AsyncMock()

        fake_guild = MagicMock(spec=discord.Guild)
        fake_guild.id = 1
        fake_guild.me = MagicMock()
        fake_guild.get_channel = MagicMock(return_value=fake_channel)
        fake_guild.text_channels = [fake_channel]

        with patch.object(bot, "get_guild", return_value=fake_guild):
            sent = await bot.run_daily_recap()

        self.assertEqual(sent, 1)
        fake_channel.send.assert_awaited_once()
        # Daily stats reset & archived
        self.assertEqual(self.store.daily, {})
        archives = list(self.store.history_dir.glob("*.json"))
        self.assertEqual(len(archives), 1)

    async def test_self_harm_guard_blocks_ai_with_zero_tokens(self) -> None:
        self.assertTrue(contains_self_harm_signal("მინდა თავი მოვიკლა"))
        self.assertTrue(contains_self_harm_signal("თავს მოვიკლავ"))
        self.assertTrue(contains_self_harm_signal("kill myself"))
        self.assertFalse(contains_self_harm_signal("რომელი თამაში ვითამაშოთ?"))
        self.assertNotIn("@everyone", sanitize_ai_output("hello @everyone!"))

        fake_deepseek = MagicMock()
        fake_deepseek.is_configured = True
        fake_deepseek.model = "deepseek-v4-pro"
        fake_deepseek.generate_reply = AsyncMock(return_value=DeepSeekResult("ok", 10, 10, 20))
        bot = FriendBotV2(store=self.store, deepseek=fake_deepseek)

        ctx = MagicMock()
        ctx.author = _make_user(101, "User")
        ctx.guild = MagicMock(id=1)
        ctx.channel = MagicMock(id=55)
        ctx.reply = AsyncMock()
        ctx.send = AsyncMock()

        ask_cmd = bot.get_command("ask")
        assert ask_cmd is not None
        await ask_cmd.callback(ctx, question="მინდა თავი მოვიკლა")
        fake_deepseek.generate_reply.assert_not_awaited()
        ctx.reply.assert_awaited_once()
        self.assertEqual(ctx.reply.call_args.args[0], SELF_HARM_SUPPORT_MESSAGE)
        self.assertEqual(self.store.ai_usage.day_tokens, 0)

        # !sue also blocks self-harm with 0 tokens and no trial
        ctx.reply.reset_mock()
        sue_cmd = bot.get_command("sue")
        assert sue_cmd is not None
        await sue_cmd.callback(ctx, _make_user(102, "Target"), charge="თავი მოვიკლაო")
        ctx.send.assert_not_awaited()
        self.assertEqual(ctx.reply.call_args.args[0], SELF_HARM_SUPPORT_MESSAGE)

    async def test_jail_item_not_consumed_on_admin_target(self) -> None:
        bot = FriendBotV2(store=self.store)
        caller = _make_user(101, "Caller")
        admin_target = _make_user(102, "Admin", admin=True)
        self.store.add_item(1, 101, "jail", 1)

        fake_guild = MagicMock(spec=discord.Guild)
        fake_guild.id = 1
        fake_guild.owner_id = 999
        fake_guild.me = MagicMock()
        fake_guild.me.guild_permissions = SimpleNamespace(moderate_members=True, manage_nicknames=True)
        fake_guild.me.top_role = 100

        ctx = MagicMock(author=caller, guild=fake_guild, reply=AsyncMock())
        await bot.get_command("jail").callback(ctx, admin_target)
        # Item must remain unconsumed
        self.assertEqual(self.store.get_user(1, 101).items.get("jail"), 1)
        ctx.reply.assert_awaited_once()
        self.assertIn("ბილეთი არ დახარჯულა", ctx.reply.call_args.args[0])

    async def test_daily_streak_and_rob_shield(self) -> None:
        bot = FriendBotV2(store=self.store)
        user1 = _make_user(101, "Robber")
        user2 = _make_user(102, "Defender")

        # Day 1 daily
        day1 = datetime(2026, 12, 22, 12, 0, tzinfo=TZ)
        ctx1 = MagicMock(author=user1, guild=MagicMock(id=1), reply=AsyncMock())
        with patch.object(bot, "now", return_value=day1):
            await bot.get_command("daily").callback(ctx1)
        self.assertEqual(self.store.get_user(1, 101).balance, STARTING_BALANCE + DAILY_BASE_REWARD)
        self.assertEqual(self.store.get_user(1, 101).daily_streak, 1)

        # Day 2 streak daily
        day2 = day1 + timedelta(days=1)
        with patch.object(bot, "now", return_value=day2):
            await bot.get_command("daily").callback(ctx1)
        self.assertEqual(self.store.get_user(1, 101).daily_streak, 2)
        self.assertEqual(
            self.store.get_user(1, 101).balance,
            STARTING_BALANCE + DAILY_BASE_REWARD * 2 + DAILY_STREAK_STEP,
        )

        # Rob target who owns a shield -> shield blocks rob & fines robber
        self.store.add_item(1, 102, "shield", 1)
        bal_before_robber = self.store.get_user(1, 101).balance
        bal_before_target = self.store.get_user(1, 102).balance
        ctx_rob = MagicMock(author=user1, guild=MagicMock(id=1), reply=AsyncMock())
        with patch.object(bot, "now", return_value=day2):
            await bot.get_command("rob").callback(ctx_rob, user2)
        self.assertNotIn("shield", self.store.get_user(1, 102).items)
        self.assertLess(self.store.get_user(1, 101).balance, bal_before_robber)
        self.assertGreater(self.store.get_user(1, 102).balance, bal_before_target)


class TestScapegoatAndAssemblyFeatures(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        self.store = V2Store(path=root / "v2_data.json", history_dir=root / "v2_history")

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    async def test_blame_order_pardon_and_persistence(self) -> None:
        accuser = _make_user(101, "Vaxo")
        sg = _make_user(DEFAULT_SCAPEGOAT_USER_ID, DEFAULT_SCAPEGOAT_NAME)
        friend1 = _make_user(201, "F1")
        friend2 = _make_user(202, "F2")
        friend3 = _make_user(203, "F3")

        blame_num = self.store.record_scapegoat_blame(1)
        self.assertEqual(blame_num, 1)
        view = BlameOrderView(
            store=self.store,
            guild_id=1,
            accuser=accuser,
            scapegoat_id=DEFAULT_SCAPEGOAT_USER_ID,
            scapegoat_name=DEFAULT_SCAPEGOAT_NAME,
            reason="ყავა გამიცივდა",
            punishment="დაწეროს საიტი Assembly-ში",
            blame_number=blame_num,
        )

        # Scapegoat cannot pardon himself
        sg_inter = _make_interaction(sg)
        await view.pardon_btn.callback(sg_inter)
        sg_inter.response.send_message.assert_awaited()
        self.assertFalse(view.pardoned)

        # 3 friends pardon him
        await view.pardon_btn.callback(_make_interaction(friend1))
        await view.pardon_btn.callback(_make_interaction(friend2))
        self.assertFalse(view.pardoned)
        await view.pardon_btn.callback(_make_interaction(friend3))
        self.assertTrue(view.pardoned)

        reloaded = V2Store(path=self.store.path, history_dir=self.store.history_dir)
        sg_stats = reloaded.get_scapegoat_stats(1)
        self.assertEqual(sg_stats.total_blames, 1)
        self.assertEqual(sg_stats.total_pardons, 1)

    async def test_asm_ticket_only_target_and_reward_cooldown(self) -> None:
        requester = _make_user(101, "Vaxo")
        sg = _make_user(DEFAULT_SCAPEGOAT_USER_ID, DEFAULT_SCAPEGOAT_NAME)
        now = datetime(2026, 12, 23, 22, 0, tzinfo=TZ)

        t1 = self.store.create_asm_ticket_number(1)
        view1 = AsmTicketView(
            store=self.store,
            guild_id=1,
            requester=requester,
            scapegoat_id=DEFAULT_SCAPEGOAT_USER_ID,
            scapegoat_name=DEFAULT_SCAPEGOAT_NAME,
            ticket_number=t1,
            project="ტიკტოკის კლონი",
            now_provider=lambda: now,
        )

        # Non-target blocked by interaction_check
        other_inter = _make_interaction(requester)
        allowed = await view1.interaction_check(other_inter)
        self.assertFalse(allowed)
        other_inter.response.send_message.assert_awaited()

        # Target accepts ticket #1 -> gets +100 reward
        await view1.accept_btn.callback(_make_interaction(sg))
        self.assertEqual(view1.status, "accepted")
        self.assertEqual(
            self.store.get_user(1, DEFAULT_SCAPEGOAT_USER_ID).balance,
            STARTING_BALANCE + ASM_ACCEPT_REWARD,
        )

        # Ticket #2 within 15 min -> accepted, but NO extra reward farming
        t2 = self.store.create_asm_ticket_number(1)
        view2 = AsmTicketView(
            store=self.store,
            guild_id=1,
            requester=requester,
            scapegoat_id=DEFAULT_SCAPEGOAT_USER_ID,
            scapegoat_name=DEFAULT_SCAPEGOAT_NAME,
            ticket_number=t2,
            project="დისკორდის ბოტი",
            now_provider=lambda: now + timedelta(minutes=5),
        )
        await view2.accept_btn.callback(_make_interaction(sg))
        self.assertEqual(
            self.store.get_user(1, DEFAULT_SCAPEGOAT_USER_ID).balance,
            STARTING_BALANCE + ASM_ACCEPT_REWARD,
        )

        # Ticket #3 refused -> Segfault counter incremented
        t3 = self.store.create_asm_ticket_number(1)
        view3 = AsmTicketView(
            store=self.store,
            guild_id=1,
            requester=requester,
            scapegoat_id=DEFAULT_SCAPEGOAT_USER_ID,
            scapegoat_name=DEFAULT_SCAPEGOAT_NAME,
            ticket_number=t3,
            project="Netflix",
            now_provider=lambda: now + timedelta(minutes=20),
        )
        await view3.refuse_btn.callback(_make_interaction(sg))
        self.assertEqual(view3.status, "refused")
        stats = self.store.get_scapegoat_stats(1)
        self.assertEqual(stats.asm_tickets_created, 3)
        self.assertEqual(stats.asm_accepted, 2)
        self.assertEqual(stats.asm_refused, 1)

    async def test_court_scapegoat_twists(self) -> None:
        plaintiff = _make_user(101, "Plaintiff")
        other_def = _make_user(102, "Other")
        sg_def = _make_user(DEFAULT_SCAPEGOAT_USER_ID, DEFAULT_SCAPEGOAT_NAME)
        juror = _make_user(103, "Juror")

        # 1) Someone else acquitted -> symbolic scapegoat note + counter +1, 0 coins lost by Ikoloz
        view_other = CourtTrialView(
            store=self.store,
            guild_id=1,
            plaintiff=plaintiff,
            defendant=other_def,
            charge="დააგვიანა",
            date_str="2026-12-23",
            scapegoat_id=DEFAULT_SCAPEGOAT_USER_ID,
            scapegoat_name=DEFAULT_SCAPEGOAT_NAME,
        )
        embed_other = await view_other.finalize()
        assert embed_other is not None
        field_names = [f.name for f in embed_other.fields]
        self.assertIn("🐐 განტევების ვაცის მუხლი", field_names)
        self.assertEqual(self.store.get_scapegoat_stats(1).total_blames, 1)
        self.assertEqual(self.store.get_user(1, DEFAULT_SCAPEGOAT_USER_ID).balance, STARTING_BALANCE)

        # 2) Ikoloz convicted -> gets extra Assembly side-sentence field
        view_sg = CourtTrialView(
            store=self.store,
            guild_id=1,
            plaintiff=plaintiff,
            defendant=sg_def,
            charge="კოდი არ ეშვება",
            date_str="2026-12-23",
            scapegoat_id=DEFAULT_SCAPEGOAT_USER_ID,
            scapegoat_name=DEFAULT_SCAPEGOAT_NAME,
        )
        await view_sg.guilty_btn.callback(_make_interaction(juror))
        embed_sg = await view_sg.finalize()
        assert embed_sg is not None
        self.assertIn("🛠️ დამატებითი Assembly სასჯელი", [f.name for f in embed_sg.fields])

    async def test_recap_includes_scapegoat_stats_and_work_uses_asm(self) -> None:
        bot = FriendBotV2(store=self.store)
        sg = _make_user(DEFAULT_SCAPEGOAT_USER_ID, DEFAULT_SCAPEGOAT_NAME)
        ctx = MagicMock(author=sg, guild=MagicMock(id=1), reply=AsyncMock())

        # Force Assembly work pool (random.random() < 0.60)
        with patch("bot.random.random", return_value=0.10):
            await bot.get_command("work").callback(ctx)
        ctx.reply.assert_awaited_once()
        self.assertGreater(self.store.get_user(1, DEFAULT_SCAPEGOAT_USER_ID).balance, STARTING_BALANCE)

        # Daily recap includes scapegoat blames & ASM tickets
        self.store.record_scapegoat_blame(1)
        self.store.create_asm_ticket_number(1)
        embed = bot._build_recap_embed(1, self.store.daily[1], "2026-12-23")
        self.assertTrue(any(DEFAULT_SCAPEGOAT_NAME in (f.name or "") for f in embed.fields))


class TestTradingEconomyAndDefense(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        self.store = V2Store(path=root / "v2_data.json", history_dir=root / "v2_history")

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _make_guild_for_jail(self) -> MagicMock:
        fake_guild = MagicMock(spec=discord.Guild)
        fake_guild.id = 1
        fake_guild.owner_id = 999
        fake_guild.me = MagicMock()
        fake_guild.me.guild_permissions = SimpleNamespace(moderate_members=True, manage_nicknames=True)
        fake_guild.me.top_role = 100
        return fake_guild

    async def test_shield_blocks_jail_timeout(self) -> None:
        bot = FriendBotV2(store=self.store)
        attacker = _make_user(101, "Attacker")
        defender = _make_user(102, "Defender")
        attacker.timeout = AsyncMock()
        defender.timeout = AsyncMock()
        self.store.add_item(1, 101, "jail", 1)
        self.store.add_item(1, 102, "shield", 1)

        ctx = MagicMock(author=attacker, guild=self._make_guild_for_jail(), reply=AsyncMock())
        await bot.get_command("jail").callback(ctx, defender)

        # Timeout MUST NOT be applied; both shield and jail ticket consumed
        defender.timeout.assert_not_awaited()
        self.assertNotIn("shield", self.store.get_user(1, 102).items)
        self.assertNotIn("jail", self.store.get_user(1, 101).items)
        self.assertIn("დაცვის ფარმა", ctx.reply.call_args.args[0])

    async def test_reflect_bounces_jail_back_onto_attacker(self) -> None:
        bot = FriendBotV2(store=self.store)
        attacker = _make_user(101, "Attacker")
        defender = _make_user(102, "Defender")
        attacker.timeout = AsyncMock()
        defender.timeout = AsyncMock()
        self.store.add_item(1, 101, "superjail", 1)
        self.store.add_item(1, 102, "reflect", 1)

        ctx = MagicMock(author=attacker, guild=self._make_guild_for_jail(), reply=AsyncMock())
        await bot.get_command("superjail").callback(ctx, defender)

        defender.timeout.assert_not_awaited()
        attacker.timeout.assert_awaited_once()
        self.assertNotIn("reflect", self.store.get_user(1, 102).items)
        self.assertNotIn("superjail", self.store.get_user(1, 101).items)
        self.assertIn("სარკემ", ctx.reply.call_args.args[0])

    async def test_lucky_charm_adds_50pct_bonus_on_blackjack_win(self) -> None:
        player = _make_user(101, "LuckyPlayer")
        self.store.add_item(1, 101, "lucky", 1)
        self.store.adjust_balance(1, 101, -200)  # 800
        view = BlackjackView(self.store, 1, player, bet=200)
        view.player_hand = [("10", "♠️"), ("10", "♥️")]  # 20
        view.dealer_hand = [("10", "♦️"), ("8", "♣️")]   # 18
        embed = view.settle()
        # Regular payout: +400 -> 1200; profit=200 -> lucky bonus +100 -> 1300
        self.assertEqual(self.store.get_user(1, 101).balance, 1300)
        self.assertNotIn("lucky", self.store.get_user(1, 101).items)
        self.assertIn("თილისმამ", embed.description or "")

    def test_daily_shop_stock_scarcity_and_restock(self) -> None:
        self.store.adjust_balance(1, 101, 20_000)
        max_jails = SHOP_ITEMS["jail"]["daily_stock"]
        for _ in range(max_jails):
            ok, err, _ = self.store.buy_from_shop(1, 101, "jail", "2026-12-23")
            self.assertTrue(ok, err)
        # Sold out today
        ok_out, err_out, _ = self.store.buy_from_shop(1, 101, "jail", "2026-12-23")
        self.assertFalse(ok_out)
        self.assertIn("ამოიწურა", err_out)
        # Crate-exclusive item cannot be bought from shop
        ok_rare, err_rare, _ = self.store.buy_from_shop(1, 101, "reflect", "2026-12-23")
        self.assertFalse(ok_rare)
        self.assertIn("!crate", err_rare)
        # Restocked next day
        ok_next, _, _ = self.store.buy_from_shop(1, 101, "jail", "2026-12-24")
        self.assertTrue(ok_next)

    def test_marketplace_list_buy_cancel_and_persistence(self) -> None:
        now = datetime(2026, 12, 23, 23, 0, tzinfo=TZ)
        self.store.add_item(1, 101, "reflect", 2)
        self.store.adjust_balance(1, 102, 5_000)

        listing1, err1 = self.store.create_listing(1, 101, "reflect", 2_000, now)
        self.assertIsNotNone(listing1, err1)
        assert listing1 is not None
        self.assertEqual(self.store.get_user(1, 101).items.get("reflect"), 1)  # 1 in escrow

        listing2, _ = self.store.create_listing(1, 101, "reflect", 2_500, now)
        assert listing2 is not None
        self.assertNotIn("reflect", self.store.get_user(1, 101).items)

        # Reload store to verify market persistence
        reloaded = V2Store(path=self.store.path, history_dir=self.store.history_dir)
        self.assertEqual(len(reloaded.market[1]), 2)

        # Buyer purchases listing1
        ok_buy, _, bought = reloaded.buy_listing(1, listing1.id, 102)
        self.assertTrue(ok_buy)
        self.assertIsNotNone(bought)
        self.assertEqual(reloaded.get_user(1, 102).items.get("reflect"), 1)
        self.assertEqual(reloaded.get_user(1, 101).balance, STARTING_BALANCE + 2_000)
        self.assertEqual(reloaded.daily[1].trades_completed, 1)

        # Seller cancels listing2 -> item returned to inventory
        ok_cancel, _, _ = reloaded.cancel_listing(1, listing2.id, 101)
        self.assertTrue(ok_cancel)
        self.assertEqual(reloaded.get_user(1, 101).items.get("reflect"), 1)

    async def test_p2p_trade_coins_and_barter_views(self) -> None:
        alice = _make_user(101, "Alice")
        bob = _make_user(102, "Bob")
        self.store.add_item(1, 101, "shield", 1)
        self.store.add_item(1, 101, "reflect", 1)
        self.store.add_item(1, 102, "jail", 1)

        # 1) Item <-> Coins trade: Alice sells shield to Bob for 900
        view_coins = TradeOfferView(self.store, 1, alice, bob, offer_item="shield", ask_coins=900)
        # Alice cannot accept her own trade
        alice_inter = _make_interaction(alice)
        await view_coins.accept_btn.callback(alice_inter)
        alice_inter.response.send_message.assert_awaited()
        self.assertFalse(view_coins.resolved)

        # Bob accepts
        await view_coins.accept_btn.callback(_make_interaction(bob))
        self.assertTrue(view_coins.resolved)
        self.assertEqual(self.store.get_user(1, 101).balance, STARTING_BALANCE + 900)
        self.assertEqual(self.store.get_user(1, 102).balance, STARTING_BALANCE - 900)
        self.assertEqual(self.store.get_user(1, 102).items.get("shield"), 1)

        # 2) Item <-> Item barter: Alice swaps reflect for Bob's jail
        view_barter = TradeOfferView(self.store, 1, alice, bob, offer_item="reflect", ask_item="jail")
        await view_barter.accept_btn.callback(_make_interaction(bob))
        self.assertTrue(view_barter.resolved)
        self.assertEqual(self.store.get_user(1, 101).items.get("jail"), 1)
        self.assertEqual(self.store.get_user(1, 102).items.get("reflect"), 1)
        self.assertEqual(self.store.daily[1].trades_completed, 2)

    async def test_crate_command_grants_valid_item(self) -> None:
        bot = FriendBotV2(store=self.store)
        player = _make_user(101, "Opener")
        ctx = MagicMock(author=player, guild=MagicMock(id=1), send=AsyncMock(), reply=AsyncMock())

        self.assertIn(roll_crate_item(), ALL_ITEMS)
        await bot.get_command("crate").callback(ctx)
        self.assertEqual(self.store.get_user(1, 101).balance, STARTING_BALANCE - CRATE_PRICE)
        self.assertEqual(sum(self.store.get_user(1, 101).items.values()), 1)
        ctx.send.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
