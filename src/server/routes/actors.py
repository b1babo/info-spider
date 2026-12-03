"""能力路由：GET /actors · GET /actors/{name} · POST /actors/{name}/run"""
from typing import Optional

from fastapi import APIRouter, Depends

from src.server.deps import get_sessions, get_profiles
from src.sessions.manager import SessionManager
from src.profiles.manager import ProfileManager, ProfileBusyError, ProfileUnreachableError
from src.actors.registry import ActorRegistry
from src.server import errors
from src.server.schemas import RunRequest, SessionOut, ActorsResponse

router = APIRouter(tags=["actors"])


def _translate_run_error(e: Exception) -> Exception:
    """SessionManager 抛出的底层异常 → AppError"""
    if isinstance(e, errors.AppError):
        return e
    if isinstance(e, ProfileBusyError):
        return errors.ProfileBusy(str(e))
    if isinstance(e, ProfileUnreachableError):
        return errors.UpstreamUnavailable(str(e))
    msg = str(e)
    if msg.startswith("Actor not found"):
        return errors.ActorNotFound(msg)
    if "mode mismatch" in msg:
        return errors.ModeMismatch(msg)
    if "profile is required" in msg:
        return errors.BadRequest(msg)
    if msg.startswith("Profile not found"):
        return errors.ProfileNotFound(msg)
    if msg.startswith("session init failed"):
        return errors.SessionInitFailed(msg)
    return errors.UpstreamUnavailable(f"session start failed: {msg}")


@router.get("/actors", response_model=ActorsResponse)
async def list_actors():
    return {"actors": ActorRegistry.list_actors()}


@router.get("/actors/{actor_name}")
async def get_actor(actor_name: str):
    for a in ActorRegistry.list_actors():
        if a["name"] == actor_name:
            return a
    raise errors.ActorNotFound(f"Actor not found: {actor_name}")


@router.post("/actors/{actor_name}/run", response_model=SessionOut,
             status_code=201,
             responses={409: {"description": "Profile 被占用"},
                        400: {"description": "模式不匹配 / 参数错误"},
                        503: {"description": "browser profile CDP 预检失败"}})
async def run_actor(actor_name: str, body: RunRequest,
                    sessions: SessionManager = Depends(get_sessions),
                    profiles: ProfileManager = Depends(get_profiles)):
    """实例化一个 session：能力 + 连接 + 初始化参数 → session_id（run 即 create/init）"""
    if not ActorRegistry.get(actor_name):
        raise errors.ActorNotFound(f"Actor not found: {actor_name}")
    if body.profile and not profiles.get(body.profile):
        raise errors.ProfileNotFound(f"Profile not found: {body.profile}")
    # run_schema 预检：缺必填 url/init 参数 → 400（不建 CDP 连接、不占 profile 名额）
    violation = ActorRegistry.get(actor_name)().validate_run(body.url, body.params)
    if violation:
        raise errors.BadRequest(violation)

    try:
        session = await sessions.run(actor_name, body.profile, body.url, body.params)
    except Exception as e:
        raise _translate_run_error(e)
    return SessionOut(**session.info())
