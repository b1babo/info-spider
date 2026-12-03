"""
ProfileManager —— 连接配置管理：
- 按 name 提供 Profile
- 占用锁：同一 browser profile 同时只服务一个 session（CDP 单连接）
- 健康检测：browser 模式探测 CDP /json/version（记录 checked_at）；api 模式标记 unchecked
"""
import logging
import time
from typing import Dict, List, Optional

import httpx

from src.models import Profile

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class ProfileBusyError(RuntimeError):
    def __init__(self, profile_name: str, holders: List[str], cap: int):
        self.profile_name = profile_name
        self.holders = list(holders)
        self.cap = cap
        super().__init__(
            f"Profile '{profile_name}' is busy "
            f"({len(holders)}/{cap} sessions: {', '.join(holders)})"
        )


class ProfileUnreachableError(RuntimeError):
    """browser profile 的 CDP 预检失败（SessionManager.run 前自动探测）"""

    def __init__(self, profile_name: str, message: str):
        self.profile_name = profile_name
        self.message = message
        super().__init__(f"Profile '{profile_name}' unreachable: {message}")


class ProfileManager:
    # 同 profile 并发 session 上限的默认值（profile.max_sessions 可覆盖）
    DEFAULT_MAX_SESSIONS = 3

    def __init__(self, profiles: List[Profile]):
        self._profiles: Dict[str, Profile] = {p.name: p for p in profiles}
        # profile_name -> [session_id, ...]（占用者，按占用顺序）
        self._busy: Dict[str, List[str]] = {p.name: [] for p in profiles}
        # profile_name -> {"status": online|offline|unchecked, "checked_at": ISO 或 None}
        self._health: Dict[str, Dict[str, Optional[str]]] = {
            p.name: {"status": "unchecked", "checked_at": None} for p in profiles
        }

    def max_sessions(self, name: str) -> int:
        profile = self.require(name)
        return profile.max_sessions if profile.max_sessions else self.DEFAULT_MAX_SESSIONS

    def get(self, name: str) -> Optional[Profile]:
        return self._profiles.get(name)

    def has(self, name: str) -> bool:
        return name in self._profiles

    def add(self, profile: Profile):
        """运行时新增 profile（持久化由调用方负责写 config.yaml）"""
        if profile.name in self._profiles:
            raise KeyError(f"Profile already exists: {profile.name}")
        self._profiles[profile.name] = profile
        self._busy[profile.name] = []
        self._health[profile.name] = {"status": "unchecked", "checked_at": None}

    def update(self, profile: Profile):
        """运行时更新 profile（持久化由调用方负责写 config.yaml）。

        占用列表保留（进行中的会话继续持有旧连接，不受配置变化影响）；
        连接信息可能已变 → 健康状态重置为未检测，等下一次探测。
        """
        if profile.name not in self._profiles:
            raise KeyError(f"Profile not found: {profile.name}")
        self._profiles[profile.name] = profile
        self._busy.setdefault(profile.name, [])
        self._health[profile.name] = {"status": "unchecked", "checked_at": None}

    def require(self, name: str) -> Profile:
        p = self.get(name)
        if not p:
            raise KeyError(f"Profile not found: {name}")
        return p

    def acquire(self, name: str, session_id: str) -> Profile:
        """占用一个 session 名额；满载时抛 ProfileBusyError"""
        profile = self.require(name)
        holders = self._busy.setdefault(name, [])
        cap = self.max_sessions(name)
        if len(holders) >= cap:
            raise ProfileBusyError(name, holders, cap)
        holders.append(session_id)
        return profile

    def release(self, name: str, session_id: str):
        holders = self._busy.get(name)
        if holders and session_id in holders:
            holders.remove(session_id)

    def set_health(self, name: str, status: str):
        if name in self._health:
            self._health[name] = {"status": status, "checked_at": _now_iso()}

    def list_profiles(self) -> List[Dict]:
        items = []
        for p in self._profiles.values():
            busy = self._busy.get(p.name, [])
            info = {
                "name": p.name,
                "mode": p.mode,
                "target": self._target(p),
                "health": self._health.get(p.name, {}).get("status", "unchecked"),
                "checked_at": self._health.get(p.name, {}).get("checked_at"),
                "busy": len(busy) >= self.max_sessions(p.name),
                "busy_count": len(busy),
                "max_sessions": self.max_sessions(p.name),
                "busy_sessions": list(busy),
                "busy_by": (busy or [None])[0],
            }
            if p.mode == "browser":
                # 原始连接字段：供前端拼远程浏览器启动命令（卡片展示/复制）
                info["browser_host"] = p.browser_host
                info["port"] = p.port
                info["browser_type"] = p.browser_type
            items.append(info)
        return items

    @staticmethod
    def _target(p: Profile) -> str:
        if p.mode == "browser":
            return f"{p.browser_type} @ {p.browser_host}:{p.port} (CDP)"
        parts = []
        if p.params.get("api_key"):
            key = str(p.params["api_key"])
            parts.append(f"token {key[:4]}•{'•' * 8}")
        if p.proxy:
            parts.append(f"proxy {p.proxy}")
        return " · ".join(parts) or "api"

    async def check(self, name: str) -> Dict:
        """连接检测：browser 模式真实探测 CDP；api 模式仅确认配置存在。记录 checked_at"""
        profile = self.require(name)
        if profile.mode == "api":
            self._health[name] = {"status": "unchecked", "checked_at": None}
            return {"profile": name, "health": "unchecked", "checked_at": None,
                    "message": "API 模式不做预检（按需可用）"}

        url = f"http://{profile.browser_host or 'localhost'}:{profile.port}/json/version"
        now = _now_iso()
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(url)
            status = "online" if resp.status_code == 200 else "offline"
            self._health[name] = {"status": status, "checked_at": now}
            return {"profile": name, "health": status, "checked_at": now,
                    "message": f"CDP {url} → HTTP {resp.status_code}"}
        except Exception as e:
            self._health[name] = {"status": "offline", "checked_at": now}
            return {"profile": name, "health": "offline", "checked_at": now,
                    "message": f"连接被拒绝: {e}"}
