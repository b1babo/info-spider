"""
SessionManager —— session 生命周期：
run（校验 → 占 profile → 连接 → actor.init）→ invoke（业务 action）→ close（cleanup → 释放）。
session 内存对象不持久化（重启即失效，tombstone 清空）；会话元数据落 sessions 表
（run 建行 / close 收口），历史会话重启后仍可查（storage.session_log）。
"""
import logging
import time
import uuid
from collections import deque
from typing import Dict, List, Optional, TYPE_CHECKING

from src.actors.registry import ActorRegistry
from src.profiles.manager import ProfileManager, ProfileUnreachableError
from src.sessions.session import Session

if TYPE_CHECKING:
    from src.storage import Storage

logger = logging.getLogger(__name__)


class SessionManager:
    def __init__(self, storage: "Storage", profile_manager: ProfileManager):
        self.storage = storage
        self.profiles = profile_manager
        self._sessions: Dict[str, Session] = {}
        self._closed: deque = deque(maxlen=200)  # tombstone: 已关闭的 session_id

    # ---------- run ----------

    async def run(self, actor_name: str, profile_name: Optional[str], url: Optional[str],
                  init_params: Optional[Dict] = None) -> Session:
        actor_class = ActorRegistry.get(actor_name)
        if not actor_class:
            raise KeyError(f"Actor not found: {actor_name}")

        # 未指定 profile 时：该模式下唯一可用则自动选择
        if not profile_name:
            compatible = [p for p in self.profiles.list_profiles()
                          if p["mode"] == getattr(actor_class, "mode", "browser")]
            if len(compatible) == 1:
                profile_name = compatible[0]["name"]
            else:
                raise ValueError(
                    f"profile is required for actor '{actor_name}' "
                    f"(available {actor_class.mode} profiles: "
                    f"{', '.join(p['name'] for p in compatible) or 'none'})"
                )

        profile = self.profiles.require(profile_name)  # KeyError if missing
        actor_mode = getattr(actor_class, "mode", "browser")
        if actor_mode != profile.mode:
            raise ValueError(
                f"mode mismatch: actor '{actor_name}' is {actor_mode}, "
                f"profile '{profile_name}' is {profile.mode}"
            )

        # browser profile 预检：CDP 不通时快速失败（→ 503 且不占锁），
        # 避免白建 session 后才在 connect 阶段吃到模糊错误；顺带刷新健康徽章
        if profile.mode == "browser":
            probe = await self.profiles.check(profile_name)
            if probe["health"] != "online":
                raise ProfileUnreachableError(
                    profile_name,
                    f"{probe.get('message', 'CDP 预检失败')} · 远程浏览器可能未启动")

        session_id = f"sess_{uuid.uuid4().hex[:8]}"
        self.profiles.acquire(profile_name, session_id)  # ProfileBusyError → 409（满载）

        session = Session(actor_name, profile, url, init_params or {}, self.storage)
        session.session_id = session_id
        try:
            await session.connect()
            session.actor = actor_class()
            init_result = await session.actor.init(session, {**(init_params or {}), "url": url})
            if isinstance(init_result, dict) and init_result.get("status") == "error":
                session.error = init_result.get("message", "init failed")
                session.status = "error"
                await session.close_connection()
                self.profiles.release(profile_name, session_id)
                raise RuntimeError(f"session init failed: {session.error}")
            session.actions_done.append("init")
            self._sessions[session_id] = session
            await self.storage.session_log.record_open(
                session_id=session_id, actor=actor_name, profile=profile_name,
                mode=actor_mode, url=url or "", run_params=init_params or {},
                created_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            )
            logger.info(f"[{session_id}] Session started: {actor_name} @ {profile_name} url={url}")
            return session
        except Exception:
            if session_id not in self._sessions:
                await session.close_connection()
                self.profiles.release(profile_name, session_id)
                if session.status in ("created", "running"):
                    session.status = "error"
                # init 失败的会话也留痕（0-action 会话，状态 error）
                now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                try:
                    await self.storage.session_log.record_open(
                        session_id=session_id, actor=actor_name, profile=profile_name,
                        mode=actor_mode, url=url or "", run_params=init_params or {},
                        created_at=now, status="error",
                    )
                    await self.storage.session_log.record_close(
                        session_id=session_id, closed_at=now, status="error",
                    )
                except Exception as log_err:
                    logger.warning(f"[{session_id}] session_log 记录失败: {log_err}")
            raise

    # ---------- invoke ----------

    def get(self, session_id: str) -> Optional[Session]:
        return self._sessions.get(session_id)

    def _require_active(self, session_id: str) -> Session:
        session = self.get(session_id)
        if not session:
            if session_id in self._closed:
                raise LookupError("closed")  # 410
            raise KeyError(session_id)       # 404
        return session

    async def invoke(self, session_id: str, action: str, params: Optional[Dict] = None) -> Dict:
        from src.actors.base import ActionNotFoundError

        session = self._require_active(session_id)
        if not session.actions_done or session.status != "running":
            raise RuntimeError(f"Session {session_id} is not running (status={session.status})")

        started_at = time.time()
        try:
            result = await session.actor.execute_action(session, action, params or {})
            duration_ms = int((time.time() - started_at) * 1000)
            session.actions_done.append(action)
            await self.storage.action_log.record(
                session_id=session_id, actor=session.actor_name, action=action,
                params=params or {}, started_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started_at)),
                duration_ms=duration_ms, status="success",
                storage_stats=result.get("storage_stats") if isinstance(result, dict) else None,
            )
            return result
        except ActionNotFoundError:
            raise
        except Exception as e:
            duration_ms = int((time.time() - started_at) * 1000)
            await self.storage.action_log.record(
                session_id=session_id, actor=session.actor_name, action=action,
                params=params or {}, started_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started_at)),
                duration_ms=duration_ms, status="error", error=str(e),
            )
            raise

    # ---------- close ----------

    async def close(self, session_id: str, force: bool = False) -> Dict:
        session = self._require_active(session_id)
        logger.info(f"[{session_id}] Closing session (force={force})")

        cleanup_result: Dict = {}
        if session.actor and not force:
            try:
                cleanup_result = await session.actor.cleanup(session) or {}
            except Exception as e:
                logger.warning(f"[{session_id}] actor.cleanup failed: {e}")

        await session.close_connection()
        self.profiles.release(session.profile.name, session_id)
        session.status = "closed"
        self._sessions.pop(session_id, None)
        self._closed.append(session_id)
        await self.storage.session_log.record_close(
            session_id=session_id,
            closed_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            status="closed",
        )
        return {"status": "closed", "session_id": session_id, "cleanup": cleanup_result}

    async def close_all(self):
        """服务器 shutdown 时逐个收尾"""
        for sid in list(self._sessions.keys()):
            try:
                await self.close(sid)
            except Exception as e:
                logger.warning(f"[{sid}] close_all error: {e}")

    def list_sessions(self) -> List[Dict]:
        return [s.info() for s in self._sessions.values()]
