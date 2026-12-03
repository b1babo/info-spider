"""连接路由：GET /profiles · POST /profiles · POST /profiles/{name}/check"""
import re

from fastapi import APIRouter, Depends

from src.config import DEFAULT_CONFIG_PATH, append_profile_to_config
from src.models import Profile
from src.server.deps import get_profiles
from src.profiles.manager import ProfileManager
from src.server import errors
from src.server.schemas import CreateProfileRequest, ProfilesResponse

router = APIRouter(tags=["profiles"])


@router.get("/profiles", response_model=ProfilesResponse)
async def list_profiles(profiles: ProfileManager = Depends(get_profiles)):
    return {"profiles": profiles.list_profiles()}


@router.post("/profiles", status_code=201,
             responses={400: {"description": "参数校验失败 / 名称重复 / 写入失败"}})
async def create_profile(body: CreateProfileRequest,
                         profiles: ProfileManager = Depends(get_profiles)):
    """新增连接配置：写回 config.yaml（文本化追加，保留注释与密钥）并热加载"""
    name = body.name.strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        raise errors.BadRequest("profile 名只能包含字母、数字、下划线、连字符")
    if profiles.has(name):
        raise errors.BadRequest(f"Profile 已存在: {name}")

    if body.mode == "browser":
        if not body.browser_host or not body.port:
            raise errors.BadRequest("browser 模式需要 browser_host 与 port（远程调试端口）")
        if not (1 <= body.port <= 65535):
            raise errors.BadRequest(f"端口非法: {body.port}")
    try:
        profile = Profile(
            name=name, mode=body.mode,
            browser_host=body.browser_host, port=body.port,
            browser_type=body.browser_type or "msedge",
            proxy=body.proxy, params=body.params or {},
            max_sessions=body.max_sessions,
        )
        append_profile_to_config(DEFAULT_CONFIG_PATH, profile)
    except errors.AppError:
        raise
    except Exception as e:
        raise errors.BadRequest(f"新增 profile 失败：{e}")

    profiles.add(profile)
    return next(p for p in profiles.list_profiles() if p["name"] == name)


@router.get("/profiles/{name}")
async def get_profile(name: str, profiles: ProfileManager = Depends(get_profiles)):
    for p in profiles.list_profiles():
        if p["name"] == name:
            return p
    raise errors.ProfileNotFound(f"Profile not found: {name}")


@router.post("/profiles/{name}/check")
async def check_profile(name: str, profiles: ProfileManager = Depends(get_profiles)):
    if not profiles.get(name):
        raise errors.ProfileNotFound(f"Profile not found: {name}")
    return await profiles.check(name)
