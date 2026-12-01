"""
ProfileManager —— 连接配置管理：
- 按 name 提供 Profile
- 占用锁：同一 browser profile 同时只服务一个 session（CDP 单连接）
- 健康检测：browser 模式探测 CDP /json/version；api 模式标记 unchecked
"""
import logging
from typing import Dict, List, Optional

import httpx

from src.models import Profile

logger = logging.getLogger(__name__)


class ProfileBusyError(RuntimeError):
    def __init__(self, profile_name: str, session_id: str):
        self.profile_name = profile_name
        self.session_id = session_id
        super().__init__(
            f"Profile '{profile_name}' is busy (held by session {session_id})"
        )


class ProfileManager:
    def __init__(self, profiles: List[Profile]):
        self._profiles: Dict[str, Profile] = {p.name: p for p in profiles}
        # profile_name -> session_id（占用者）
        self._busy: Dict[str, str] = {}
        # profile_name -> "online" | "offline" | "unchecked"
        self._health: Dict[str, str] = {p.name: "unchecked" for p in profiles}

    def get(self, name: str) -> Optional[Profile]:
        return self._profiles.get(name)

    def require(self, name: str) -> Profile:
        p = self.get(name)
        if not p:
            raise KeyError(f"Profile not found: {name}")
        return p

    def acquire(self, name: str, session_id: str) -> Profile:
        """占用 profile；被占用时抛 ProfileBusyError"""
        profile = self.require(name)
        holder = self._busy.get(name)
        if holder:
            raise ProfileBusyError(name, holder)
        self._busy[name] = session_id
        return profile

    def release(self, name: str):
        if self._busy.get(name):
            del self._busy[name]

    def set_health(self, name: str, status: str):
        if name in self._health:
            self._health[name] = status

    def list_profiles(self) -> List[Dict]:
        return [
            {
                "name": p.name,
                "mode": p.mode,
                "target": self._target(p),
                "health": self._health.get(p.name, "unchecked"),
                "busy": p.name in self._busy,
                "busy_by": self._busy.get(p.name),
            }
            for p in self._profiles.values()
        ]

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
        """连接检测：browser 模式真实探测 CDP；api 模式仅确认配置存在"""
        profile = self.require(name)
        if profile.mode == "api":
            self._health[name] = "unchecked"
            return {"profile": name, "health": "unchecked",
                    "message": "API 模式不做预检（按需可用）"}

        url = f"http://{profile.browser_host or 'localhost'}:{profile.port}/json/version"
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(url)
            ok = resp.status_code == 200
            self._health[name] = "online" if ok else "offline"
            return {"profile": name, "health": self._health[name],
                    "message": f"CDP {url} → HTTP {resp.status_code}"}
        except Exception as e:
            self._health[name] = "offline"
            return {"profile": name, "health": "offline", "message": f"连接被拒绝: {e}"}
