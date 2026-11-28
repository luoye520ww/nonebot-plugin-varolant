import asyncio
import json
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import aiohttp
from nonebot.log import logger

from ..paths import cache_dir
from . import names

GAMEINFO_URL = (
    "https://jsonschema.qpic.cn/2487025e6794be31c0e2e2b2cb4f5b22/"
    "f7d304f4c282ecdbe2fd1119cc115739/gameInfo"
)
_CACHE_TTL = 24 * 3600

_WEAPON_CN = {
    "classic": "标配", "shorty": "短炮", "frenzy": "狂怒", "ghost": "鬼魅",
    "sheriff": "正义", "stinger": "蜂刺", "spectre": "骇灵", "bucky": "雄鹿",
    "judge": "判官", "bulldog": "獠犬", "guardian": "戍卫", "phantom": "幻影",
    "vandal": "狂徒", "marshal": "飞将", "operator": "冥驹", "ares": "战神",
    "odin": "奥丁", "outlaw": "莽侠", "bandit": "追猎",
    "warden": "悍狼", "tacticalknife": "近战武器",
}

_data: Dict[str, Any] = {}
_retry_at: float = 0.0
_fresh_until: float = 0.0
_lock = asyncio.Lock()


def _cache_file() -> Path:
    try:
        return cache_dir() / "wegame_gameinfo.json"
    except Exception:
        path = Path(tempfile.gettempdir()) / "nonebot_plugin_varolant"
        path.mkdir(parents=True, exist_ok=True)
        return path / "wegame_gameinfo.json"


def _valid_catalog(data: Any) -> bool:
    if not isinstance(data, dict):
        return False
    fields = {"agents": ("name", "alias"), "maps": ("name",), "weapons": ("name", "type"),
              "modes": (), "seasons": ()}
    for key, nested in fields.items():
        rows = data.get(key)
        if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
            return False
        if any(row.get(f) is not None and not isinstance(row[f], dict)
               for row in rows for f in nested):
            return False
    return True



def _use_catalog(data: Dict[str, Any], retry_at: float, fresh_until: float) -> Dict[str, Any]:
    global _data, _retry_at, _fresh_until
    names.update_catalog(agent_meta(data), map_meta(data), data.get("modes", []))
    _data, _retry_at, _fresh_until = data, retry_at, fresh_until
    return data


async def load_gameinfo(force: bool = False) -> Dict[str, Any]:
    async with _lock:
        if not force and time.time() < _retry_at:
            return _data
        fp = _cache_file()
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(GAMEINFO_URL, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    resp.raise_for_status()
                    data = json.loads((await resp.read()).decode("utf-8", "replace"))
            if not _valid_catalog(data):
                raise ValueError("缺少国服资源表")
            valid_until = time.time() + _CACHE_TTL
            data = _use_catalog(data, valid_until, valid_until)
            try:
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            except OSError as e:
                logger.warning(f"gameInfo 写缓存失败: {e}")
            return data
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError) as e:
            logger.warning(f"拉取 gameInfo 失败: {e}")

        now = time.time()
        saved, valid_until = _data, _fresh_until
        try:
            disk = json.loads(fp.read_text(encoding="utf-8"))
            disk_until = fp.stat().st_mtime + _CACHE_TTL
            if _valid_catalog(disk) and (not saved or disk_until >= valid_until):
                saved, valid_until = disk, disk_until
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            logger.warning(f"gameInfo 读缓存失败: {e}")
        if saved and now >= valid_until:
            saved = {**saved, "seasons": [{**row, "current": 0} for row in saved["seasons"]]}
        retry = min(now + 300, valid_until) if now < valid_until else now + 300
        return _use_catalog(saved, retry, valid_until)


def seasons(data: Dict[str, Any]) -> List[Tuple[str, str, bool]]:
    """[(sid, 名称, 是否当前季)]，按接口顺序（新→旧）。"""
    out: List[Tuple[str, str, bool]] = []
    for s in data.get("seasons") or []:
        sid = str(s.get("id") or "")
        if sid:
            active = str(s.get("current")).strip().lower() in {"true", "1"}
            out.append((sid, str(s.get("name") or sid), active))
    return out


def current_season(data: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    return next(((sid, name) for sid, name, active in seasons(data) if active), None)


def agent_meta(data: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """guid(小写) → {name, alias_cn, color, avatar_url, picture_url}。"""
    out: Dict[str, Dict[str, str]] = {}
    for a in data.get("agents") or []:
        guid = str(a.get("guid") or "").lower()
        if not guid:
            continue
        name = a.get("name") or {}
        alias = a.get("alias") or {}
        out[guid] = {
            "name": str(name.get("cn") or ""),
            "alias_cn": str(alias.get("cn") or ""),
            "color": str(a.get("color") or ""),
            "avatar_url": str(a.get("avatar_url") or ""),
            "picture_url": str(a.get("picture_url") or ""),
        }
    return out


def map_meta(data: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """归一化 mapId → {name, preview_url}（覆盖天枢云阙/盐海矿镇等新图）。"""
    out: Dict[str, Dict[str, str]] = {}
    for m in data.get("maps") or []:
        key = names.normalize_map_key(str(m.get("mapId") or ""))
        if not key:
            continue
        name = m.get("name") or {}
        out[key] = {
            "name": str(name.get("cn") or ""),
            "preview_url": str(m.get("preview_url") or ""),
        }
    return out


def weapon_meta(data: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """武器 ID/GUID/中英文名(小写) → {name, type, picture_url}。"""
    out: Dict[str, Dict[str, str]] = {}
    for weapon in data.get("weapons") or []:
        guid = str(weapon.get("guid") or "").lower()
        if not guid:
            continue
        name = weapon.get("name") or {}
        kind = weapon.get("type") or {}
        english = str(name.get("en") or "")
        chinese = str(name.get("cn") or "")
        if not chinese or "�" in chinese:
            chinese = _WEAPON_CN.get(english.lower(), english)
        info = {
            "name": chinese,
            "type": str(kind.get("cn") or kind.get("en") or ""),
            "picture_url": str(weapon.get("picture_url") or ""),
        }
        out[guid] = info
        weapon_id = str(weapon.get("id") or "").strip()
        if weapon_id:
            out[weapon_id] = info
        english_key = english.lower()
        if english_key:
            out[english_key] = info
        chinese_key = chinese.strip().lower()
        if chinese_key:
            out[chinese_key] = info
        if english_key == "tacticalknife":
            out["melee"] = info
    return out


def agent_lookup(meta: Dict[str, Dict[str, str]], agent_id: str) -> Dict[str, str]:
    """按国服 characterId 找元数据（全等优先，再 8 字符前缀）。"""
    aid = (agent_id or "").strip().lower()
    if not aid:
        return {}
    hit = meta.get(aid)
    if hit:
        return hit
    for guid, m in meta.items():
        if guid.startswith(aid[:8]):
            return m
    return {}


def lookup_by_name(
    meta: Dict[str, Dict[str, str]], name: str
) -> Dict[str, str]:
    """按中文名反查特工（mval 的 record/list 只给 hero_name，需要这个回查头像/色）。

    两段式：
    1) 优先按 CN 名精确匹配（区别大小写也容错）；
    2) 未命中时按 alias CN 匹配（别名以英文为主，但 include 了部分中文花名）。
    """
    if not name:
        return {}
    q = (name or "").strip()
    # 第一段：CN 名精确
    for m in meta.values():
        if m.get("name") == q:
            return m
    # 第二段：别名兜底（忽略大小写）；排除 mval 历史粗劣填充（"特工-x"、"agent-x"）
    if q.startswith(("特工-", "agent-")):
        tail = q.split("-", 1)[1]
        for m in meta.values():
            if m.get("name") == tail:
                return m
    q_l = q.lower()
    for m in meta.values():
        alias_cn = m.get("alias_cn") or ""
        if alias_cn and alias_cn.lower() == q_l:
            return m
    return {}
