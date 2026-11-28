import ast
import base64
import io
import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import nonebot

nonebot.init(driver="~none")

from nonebot_plugin_varolant.core import gameinfo, names, render
from nonebot.exception import FinishedException
from nonebot_plugin_varolant.matchers import stats
from nonebot_plugin_varolant.core.wegame import WegameClient, WegameError, WegameRole
from nonebot_plugin_varolant.core.render import (
    _battle_team_state,
    _load_font,
    _truncate_text,
    build_battle_detail_image,
    build_weapon_image,
)
from nonebot_plugin_varolant.core.mval import PlayerBrief
from PIL import Image, ImageDraw
from nonebot_plugin_varolant.matchers.stats import (
    _battle_to_match,
    _detail_player_to_match,
    _hero_views,
)


def round_row(number: int, won: bool, attack: bool, result: str = "Elimination"):
    return {
        "roundNum": number,
        "teamId": "Blue",
        "isRoundWon": int(won),
        "isAttack": int(attack),
        "roundResultCode": result,
    }


class BattleTeamStateTest(unittest.TestCase):
    def test_catalog_updates_names_and_nested_map_assets(self):
        maps = [{"mapId": f"/Game/Maps/HURM/{code}/{code}", "name": {"cn": name},
                 "preview_url": f"{code}.jpg"}
                for code, name in [("HURM_Yard", "小镇"), ("HURM_Bowl", "古城")]]
        meta = gameinfo.map_meta({"maps": maps})
        self.assertEqual(len(meta), 2)
        with patch.multiple(names, _agents={}, _maps={}, _modes={}):
            names.update_catalog({"ddd5a15c-test": {"name": "接口新名"}}, meta, [
                {"id": "newqueue", "modeId": "Swiftplay", "name": "新玩法"},
                {"id": "skirmish2v2", "name": "斗牛"},
            ])
            self.assertEqual(names.agent_name("DDD5A15C"), "接口新名")
            self.assertEqual(names.mode_name("prefix#NewQueue"), "新玩法")
            self.assertEqual(names.mode_name("Skirmish2v2"), "斗牛2v2")
            for row in maps:
                code = row["mapId"].split("/")[-1]
                key = names.normalize_map_key(row["mapId"] + "." + code)
                self.assertEqual(meta[key]["preview_url"], code + ".jpg")
                self.assertEqual(names.map_name(code), row["name"]["cn"])

    def test_current_season_requires_active_flag(self):
        self.assertIsNone(gameinfo.current_season({}))
        rows = [{"id": "old", "name": "旧幕", "current": "0"}]
        self.assertIsNone(gameinfo.current_season({"seasons": rows}))
        rows.append({"id": "new", "name": "新幕", "current": "1"})
        self.assertEqual(gameinfo.current_season({"seasons": rows}), ("new", "新幕"))

    def test_offline_catalog_keeps_assets_but_expires_season(self):
        catalog = {"agents": [{"guid": "ddd5a15c", "name": {"cn": "遐思"}}],
                   "maps": [{"mapId": "Ascent", "name": {"cn": "亚海悬城"}}],
                   "modes": [{"id": "hurm", "name": "团队乱斗"}],
                   "weapons": [{"guid": "weapon", "name": {"cn": "悍狼"}}],
                   "seasons": [{"id": "act", "name": "测试幕", "current": 1}]}
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(
            gameinfo, _data={}, _fresh_until=0, _retry_at=0,
        ), patch.multiple(names, _agents={}, _maps={}, _modes={}):
            path = Path(tmp) / "catalog.json"
            path.write_text(json.dumps(catalog), encoding="utf-8")
            os.utime(path, (1000, 1000))
            with patch.object(gameinfo, "_cache_file", return_value=path), patch.object(
                gameinfo.aiohttp, "ClientSession", side_effect=OSError("offline")
            ) as network:
                with patch.object(gameinfo.time, "time", return_value=1010):
                    loaded = asyncio.run(gameinfo.load_gameinfo())
                    self.assertEqual(gameinfo.current_season(loaded), ("act", "测试幕"))
                with patch.object(gameinfo.time, "time", return_value=1001 + gameinfo._CACHE_TTL):
                    cached = asyncio.run(gameinfo.load_gameinfo())
                    self.assertIsNone(gameinfo.current_season(cached))
                    self.assertEqual(gameinfo.seasons(cached), [("act", "测试幕", False)])
                    self.assertEqual(gameinfo.weapon_meta(cached)["weapon"]["name"], "悍狼")
                    self.assertIs(asyncio.run(gameinfo.load_gameinfo()), cached)
                self.assertEqual(network.call_count, 2)

    def test_round_list_uses_selected_role(self):
        client = object.__new__(WegameClient)
        rows = [{"roundNum": 1}]
        client._post = AsyncMock(return_value={"rounds": rows})
        self.assertEqual(asyncio.run(client.get_round_list("match", "self")), rows)
        client._post.assert_awaited_once_with("wegame.pallas.game.ValBattle/GetRoundList", {
            "apEventId": "match", "subject": "self", "from_src": "valorant_web",
        })

    def test_agent_text_matches_sage_and_neon_icons(self):
        meta = {
            "569fdd95-4d10-43ab-ca70-79becc718b46": {"name": "贤者"},
            "bb2a4828-46eb-8cd1-e765-15848195d751": {"name": "霓虹"},
            "eb93336a-449b-9c1b-0a54-a891f7921d69": {"name": "不死鸟"},
            "1dbf2edd-4729-0984-3115-daa5eed44993": {"name": "暮蝶"},
            "add6443a-41bd-e414-f6ad-e58d267f4e95": {"name": "捷风"},
            "9f0d8ba9-4140-b941-57d3-a7ad57c6b417": {"name": "炼狱"},
        }

        expected = {
            "569fdd95": "贤者", "bb2a4828": "霓虹", "eb93336a": "不死鸟",
            "1dbf2edd": "暮蝶", "add6443a": "捷风", "9f0d8ba9": "炼狱",
        }
        for agent_id, label in expected.items():
            self.assertEqual(names.agent_name(agent_id), label)
            self.assertEqual(gameinfo.agent_lookup(meta, agent_id)["name"], label)

        unknown = _hero_views(
            [{"characterId": "deadbeef", "name": "接口特工"}],
            {"agents": []},
        )
        self.assertEqual(unknown[0]["name"], "接口特工")

    def test_acs_always_uses_total_score_per_round(self):
        recent = _battle_to_match({
            "roundsPlayed": 7,
            "roundsWon": 2,
            "statsScore": 335,
        })
        detail = _detail_player_to_match(
            "event",
            {"playerGameView": {"roundsPlayed": 7, "roundsWon": 2}},
            {"statsScore": 335, "statsRoundsPlayed": 7},
        )

        self.assertAlmostEqual(recent.acs, 335 / 7)
        self.assertAlmostEqual(detail.acs, 335 / 7)

        exact = _battle_to_match({
            "roundsPlayed": 10, "roundsWon": 4, "statsScore": 1511,
        })
        self.assertEqual(exact.acs, 151.1)

    def test_surrender_uses_played_score_and_final_side(self):
        rows = [
            round_row(index, index in {7, 8, 9, 11}, index >= 12)
            for index in range(13)
        ]
        rows.extend(round_row(index, False, True, "Surrendered") for index in range(13, 17))

        scores, sides, played = _battle_team_state(
            rows, ["Blue", "Red"], {"playerTeamId": "Blue"},
        )

        self.assertEqual(scores, {"Blue": 4, "Red": 9})
        self.assertEqual(sides, {"Blue": "Attackers", "Red": "Defenders"})
        self.assertEqual(len(played), 13)

    def test_swiftplay_follows_returned_side_swap(self):
        rows = [
            round_row(index, index in {4, 5}, index >= 4)
            for index in range(7)
        ]

        scores, sides, _ = _battle_team_state(
            rows, ["Blue", "Red"], {"playerTeamId": "Blue"},
        )

        self.assertEqual(scores, {"Blue": 2, "Red": 5})
        self.assertEqual(sides, {"Blue": "Attackers", "Red": "Defenders"})

    def test_competitive_overtime_follows_each_returned_round(self):
        blue_wins = set(range(7)) | set(range(12, 18)) | {25}
        rows = []
        for index in range(26):
            if index < 12:
                attack = False
            elif index < 24:
                attack = True
            else:
                attack = index % 2 == 1
            rows.append(round_row(index, index in blue_wins, attack))

        scores, sides, _ = _battle_team_state(
            rows, ["Blue", "Red"], {"playerTeamId": "Blue"},
        )

        self.assertEqual(scores, {"Blue": 14, "Red": 12})
        self.assertEqual(sides, {"Blue": "Attackers", "Red": "Defenders"})

    def test_missing_rounds_uses_view_side_and_safe_acs(self):
        battle = {
            "playerGameView": {
                "playerTeamId": "Blue", "roundsPlayed": 10, "roundsWon": 4,
                "isAttack": 1,
            },
            "players": [
                {"teamId": "Blue", "subject": "me", "name": "A",
                 "statsScore": 1511, "statsRoundsPlayed": 0},
                {"teamId": "Red", "subject": "other", "name": "B",
                 "statsScore": 1000, "statsRoundsPlayed": 0},
            ],
        }
        scores, sides, _ = _battle_team_state([], ["Blue", "Red"], battle["playerGameView"])
        self.assertEqual(scores, {"Blue": 4, "Red": 6})
        self.assertEqual(sides, {"Blue": "Attackers", "Red": "Defenders"})
        self.assertTrue(build_battle_detail_image(battle, "me"))

    def test_pixel_truncation_and_missing_weapon_icon_render(self):
        image = Image.new("RGB", (500, 100), "white")
        draw = ImageDraw.Draw(image)
        font = _load_font(24)
        value = _truncate_text(draw, "很长很长的玩家昵称#123456789", font, 120)
        bbox = draw.textbbox((0, 0), value, font=font)
        self.assertLessEqual(bbox[2] - bbox[0], 120)
        rendered = build_weapon_image(
            PlayerBrief(name="很长很长的玩家昵称#123456789"),
            [{"name": "未知的超长武器名称", "kill": 1, "image_path": "MISSING"}],
        )
        self.assertTrue(rendered.startswith(b"\xff\xd8"))

    def test_weapon_meta_can_resolve_chinese_api_name(self):
        meta = gameinfo.weapon_meta({"weapons": [{
            "guid": "weapon-guid",
            "name": {"cn": "狂徒", "en": "Vandal"},
            "type": {"cn": "步枪", "en": "Rifle"},
            "picture_url": "https://example.invalid/vandal.png",
        }]})
        self.assertEqual(meta["狂徒"]["name"], "狂徒")
        self.assertEqual(
            meta["狂徒"]["picture_url"],
            "https://example.invalid/vandal.png",
        )

    def test_new_weapons_resolve_by_id_guid_and_localized_name(self):
        weapons = [
            (19, "outlaw-guid", "Outlaw", "莽侠"),
            (20, "bandit-guid", "Bandit", "追猎"),
            (21, "warden-guid", "warden", "悍狼"),
        ]
        meta = gameinfo.weapon_meta({"weapons": [
            {
                "id": weapon_id,
                "guid": guid,
                "name": {"cn": "�", "en": english},
                "type": {"cn": "步枪"},
                "picture_url": f"https://example.invalid/{english}.png",
            }
            for weapon_id, guid, english, _ in weapons
        ]})
        for weapon_id, guid, english, chinese in weapons:
            for key in (str(weapon_id), guid, english.lower(), chinese):
                self.assertEqual(meta[key]["name"], chinese)
                self.assertTrue(meta[key]["picture_url"].endswith(f"/{english}.png"))

    def test_all_matcher_messages_quote_the_trigger(self):
        matcher_dir = Path(__file__).parents[1] / "nonebot_plugin_varolant" / "matchers"
        missing = []
        for path in matcher_dir.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                    continue
                if node.func.attr not in {"finish", "send"}:
                    continue
                if not any(keyword.arg == "reply_message" for keyword in node.keywords):
                    missing.append(f"{path.name}:{node.lineno}")
        self.assertEqual(missing, [])


class CareerCommandTest(unittest.IsolatedAsyncioTestCase):
    async def test_report_sends_one_quoted_image_with_or_without_radar(self):
        valid = {"kda": 1.3, "acs": 151.1, "accurate_defeat_rate": 22, "round_average_hurt": 105}
        client = Mock(spec=WegameClient)
        client.resolve_own_subject.return_value = WegameRole(subject="self", name="演示")
        client.get_battle_report.return_value = {"season": {"stats": {"gamenum": 8}}}
        event = Mock()
        event.get_user_id.return_value = "demo"
        for case, response, has_radar in (
            ("ok", valid, True), ("error", WegameError("HTTP 503"), False),
            ("empty", {}, False), ("malformed", {**valid, "acs": "NaN"}, False),
        ):
            with self.subTest(case=case):
                client.get_radar.side_effect = response if isinstance(response, Exception) else None
                client.get_radar.return_value = response
                with (
                    patch.object(stats, "_client_or_hint", new=AsyncMock(return_value=client)),
                    patch.object(gameinfo, "load_gameinfo", new=AsyncMock(return_value={
                        "seasons": [{"id": "act", "current": 1, "name": "演示赛季"}],
                    })),
                    patch.object(stats, "fetch_images", new=AsyncMock(return_value={})),
                    patch.object(render, "_draw_radar", wraps=render._draw_radar) as chart,
                    patch.object(stats.report_cmd, "finish", new=AsyncMock(side_effect=FinishedException)) as finish,
                ):
                    with self.assertRaises(FinishedException):
                        await stats._handle_report(event, ())
                self.assertEqual(chart.call_count, int(has_radar))
                finish.assert_awaited_once()
                segment, = finish.await_args.args
                self.assertTrue(finish.await_args.kwargs["reply_message"])
                self.assertEqual(segment.type, "image")
                file = segment.data["file"]
                self.assertTrue(file.startswith("base64://"))
                with Image.open(io.BytesIO(base64.b64decode(file[len("base64://"):]))) as card:
                    self.assertEqual(card.format, "JPEG")
                    card.verify()
        self.assertEqual(client.close.await_count, 4)

    async def test_weapon_command_uses_current_role_even_when_no_weapons(self):
        client = Mock(spec=WegameClient)
        client.resolve_own_subject.return_value = WegameRole(subject="selected-role")
        client.get_weapons.return_value = []
        with patch.object(stats, "_client_or_hint", new=AsyncMock(return_value=client)), patch.object(
            stats.weapon_cmd, "finish", new=AsyncMock(side_effect=FinishedException)
        ) as finish:
            with self.assertRaises(FinishedException):
                await stats._handle_weapon(Mock())
        client.get_weapons.assert_awaited_once_with("selected-role")
        finish.assert_awaited_once_with("没有武器击杀数据", reply_message=True)
        client.close.assert_awaited_once()


class ShopRenderTest(unittest.IsolatedAsyncioTestCase):
    async def test_missing_remote_assets_still_generate_a_card(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with (
                patch.object(render, "temp_user_dir", side_effect=lambda uid: root / uid),
                patch.object(
                    render,
                    "temp_user_file",
                    side_effect=lambda uid, name: root / uid / name,
                ),
            ):
                image = await render.build_shop_image(
                    "100",
                    {"userId": "app-user", "tid": "tid", "nickname": "测试玩家"},
                    [{"goods_id": "1", "goods_name": "无素材商品", "rmb_price": 875}],
                )
        self.assertIsNotNone(image)
        self.assertTrue(image.startswith(b"\xff\xd8"))


if __name__ == "__main__":
    unittest.main()
