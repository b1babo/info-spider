"""会话路由：GET /sessions · GET /sessions/{sid} · POST actions/close · DELETE"""
from fastapi import APIRouter, Depends

from src.server.deps import get_sessions
from src.sessions.manager import SessionManager
from src.actors.base import ActionNotFoundError
from src.server import errors
from src.server.schemas import ActionRequest, SessionOut, SessionsResponse

router = APIRouter(tags=["sessions"])


def _require(sessions: SessionManager, sid: str):
    try:
        return sessions._require_active(sid)
    except KeyError:
        raise errors.SessionNotFound(f"Session not found: {sid}")
    except LookupError:  # tombstone 命中：曾经存在但已关闭
        raise errors.SessionClosed(f"Session already closed: {sid}")


@router.get("/sessions", response_model=SessionsResponse)
async def list_sessions(sessions: SessionManager = Depends(get_sessions)):
    return {"sessions": sessions.list_sessions()}


@router.get("/sessions/{session_id}", response_model=SessionOut)
async def get_session(session_id: str, sessions: SessionManager = Depends(get_sessions)):
    return SessionOut(**_require(sessions, session_id).info())


@router.post("/sessions/{session_id}/actions/{action_name}")
async def invoke_action(session_id: str, action_name: str, body: ActionRequest,
                        sessions: SessionManager = Depends(get_sessions)):
    """执行一个业务 action（业务失败返回 200 + status=error，不占 5xx）"""
    _require(sessions, session_id)
    try:
        result = await sessions.invoke(session_id, action_name, body.params)
    except ActionNotFoundError as e:
        raise errors.ActionNotFound(str(e).split(". Available")[0])
    except errors.AppError:
        raise
    except Exception as e:
        # action 执行了但失败：业务错误 → 200 + status=error（见 api-design.md 规则 4）
        return {"status": "error", "error": f"{type(e).__name__}: {e}", "action": action_name}
    if isinstance(result, dict):
        result.setdefault("action", action_name)
        result.setdefault("session_id", session_id)
    return result


@router.post("/sessions/{session_id}/close")
async def close_session(session_id: str, sessions: SessionManager = Depends(get_sessions)):
    """收尾：actor.cleanup + 释放连接 + 释放 profile"""
    _require(sessions, session_id)
    try:
        return await sessions.close(session_id)
    except errors.AppError:
        raise
    except Exception as e:
        raise errors.UpstreamUnavailable(f"close failed: {e}")


@router.delete("/sessions/{session_id}")
async def discard_session(session_id: str, sessions: SessionManager = Depends(get_sessions)):
    """强制丢弃（跳过 actor.cleanup，连接仍会释放）"""
    _require(sessions, session_id)
    try:
        return await sessions.close(session_id, force=True)
    except errors.AppError:
        raise
    except Exception as e:
        raise errors.UpstreamUnavailable(f"discard failed: {e}")
