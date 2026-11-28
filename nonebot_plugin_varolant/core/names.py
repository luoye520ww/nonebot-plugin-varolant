from typing import Optional

_CN_AGENTS = {
    "ddd5a15c": "遐思",
    "7c8a4701": "迷核",
    "92eeef5d": "禁灭",
    "df1cb487": "幻棱",
    "b444168c": "钛狐",
    "efba5359": "维斯",
    "1dbf2edd": "暮蝶",
    "0e38b510": "壹决",
    "5f8d3a7f": "铁臂",
    "add6443a": "捷风",
    "f94c3b30": "雷兹",
    "8e253930": "幽影",
    "9f0d8ba9": "炼狱",
    "eb93336a": "不死鸟",
    "569fdd95": "贤者",
    "320b2a48": "猎枭",
    "707eab51": "蝰蛇",
    "117ed9e3": "零",
    "a3bfb853": "芮娜",
    "1e58de9c": "奇乐",
    "22697a3d": "尚勃勒",
    "bb2a4828": "霓虹",
    "6f2a04ca": "斯凯",
    "7f94d92c": "夜露",
    "41fb69c1": "星礈",
    "601dbbe7": "K/O",
    "95b78ed7": "海神",
    "e370fa57": "盖可",
    "dade69b4": "黑梦",
    "cc8b64c8": "钢锁",
}

_FALLBACK_MAPS = {
    "/game/maps/hurm/hurm_yard/hurm_yard": "小镇",
    "/game/maps/hurm/hurm_bowl/hurm_bowl": "古城",
    "/game/maps/hurm/hurm_alley/hurm_alley": "商街",
    "/game/maps/hurm/hurm_helix/hurm_helix": "渔市",
    "/game/maps/hurm/hurm_hightide/hurm_hightide": "乱次元",
    "/game/maps/ascent/ascent": "亚海悬城",
    "/game/maps/bind/bind": "源工重镇",
    "/game/maps/haven/haven": "隐世修所",
    "/game/maps/split/split": "霓虹町",
    "/game/maps/icebox/icebox": "森寒冬港",
    "/game/maps/breeze/breeze": "微风岛屿",
    "/game/maps/fracture/fracture": "裂变峡谷",
    "/game/maps/pearl/pearl": "深海明珠",
    "/game/maps/lotus/lotus": "莲华古城",
    "/game/maps/sunset/sunset": "日落之城",
    "/game/maps/abyss/abyss": "幽邃地窟",
    "/game/maps/rook/rook": "盐海矿镇",      # WeGame 代号 Rook（旧称侵蚀）
    "/game/maps/plummet/plummet": "天枢云阙",  # 2026 新图
    "/game/maps/infinity/infinity": "幽邃地窟",
    "/game/maps/juliett/juliett": "日落之城",
    "/game/maps/port/port": "森寒冬港",
    "/game/maps/foxtrot/foxtrot": "微风岛屿",
    "/game/maps/bonsai/bonsai": "霓虹町",
    "/game/maps/triad/triad": "隐世修所",
    "/game/maps/duality/duality": "源工重镇",
    "/game/maps/jam/jam": "莲华古城",
    "/game/maps/canyon/canyon": "裂变峡谷",
    "/game/maps/pitt/pitt": "深海明珠",
}

_TIER_NAMES = {
    0: "未定级", 1: "未定级", 2: "未定级",
    3: "黑铁 I", 4: "黑铁 II", 5: "黑铁 III",
    6: "青铜 I", 7: "青铜 II", 8: "青铜 III",
    9: "白银 I", 10: "白银 II", 11: "白银 III",
    12: "黄金 I", 13: "黄金 II", 14: "黄金 III",
    15: "白金 I", 16: "白金 II", 17: "白金 III",
    18: "钻石 I", 19: "钻石 II", 20: "钻石 III",
    21: "超凡 I", 22: "超凡 II", 23: "超凡 III",
    24: "神话 I", 25: "神话 II", 26: "神话 III",
    27: "源能战魂",
}

_agents: dict[str, str] = {}
_maps: dict[str, str] = {}
_modes: dict[str, str] = {}


def normalize_map_key(map_id: str) -> str:
    path = (map_id or "").strip().lower().rstrip("/").split(".", 1)[0]
    if path.startswith("/game/maps/"):
        path = path[len("/game/maps/"):]
    elif "/" in path:
        return ""
    if not path:
        return ""
    if "/" not in path:
        path = f"hurm/{path}/{path}" if path.startswith("hurm_") else f"{path}/{path}"
    return f"/game/maps/{path}"


def update_catalog(agents, maps, modes) -> None:
    global _agents, _maps, _modes
    _agents = {key: row["name"] for guid, row in agents.items()
               if row["name"] and "�" not in row["name"] for key in (guid, guid[:8])}
    _maps = {key: row["name"] for key, row in maps.items()
             if row["name"] and "�" not in row["name"]}
    _modes = {str(row["id"]).lower(): row["name"] for row in modes
              if row.get("id") and isinstance(row.get("name"), str) and row["name"]
              and "�" not in row["name"]}


def agent_name(agent_id: str) -> str:
    aid = (agent_id or "").strip().lower()
    if not aid:
        return "未知特工"
    return _agents.get(aid) or _agents.get(aid[:8]) or _CN_AGENTS.get(aid[:8]) or "特工-" + aid[:8]


def map_name(map_id: str) -> str:
    if not map_id:
        return "未知地图"
    key = normalize_map_key(map_id)
    return _maps.get(key) or _FALLBACK_MAPS.get(key) or map_id.rstrip("/").split("/")[-1]


def tier_name(tier: Optional[int]) -> str:
    if tier is None:
        return "未定级"
    return _TIER_NAMES.get(int(tier), f"段位{tier}")


_MODE_NAMES = {
    "competitive": "竞技模式", "unrated": "普通模式", "spikerush": "爆能快攻",
    "deathmatch": "乱斗模式", "ggteam": "武装升级", "onefa": "非排位",
    "gungame": "枪王之王", "hurm": "团队乱斗", "swiftplay": "极速模式",
    "premier": "冠军巡回赛", "custom": "自定义游戏", "newmap": "新地图模式",
    "replication": "克隆模式", "snowball": "雪球大战", "valaram": "爆能大乱斗",
    "dodgeball": "夺还模式", "skirmishascension1v1": "斗牛：晋升赛1V1",
    "skirmishascension2v2": "斗牛：晋升赛2V2", "fortcollins": "回防模式",
    "abilitydraftarena": "异变轮战", "255": "全部模式",
}


def mode_name(mode_key: str) -> str:
    key = (mode_key or "").strip().lower().rsplit("#", 1)[-1]
    if key == "skirmish2v2":
        return "斗牛2v2"
    return _modes.get(key) or _MODE_NAMES.get(key) or key or "未知模式"
