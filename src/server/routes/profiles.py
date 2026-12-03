"""连接路由：GET/POST /profiles · GET/PUT /profiles/{name} · POST /profiles/{name}/check"""
import re

from fastapi import APIRouter, Depends

from src.config import DEFAULT_CONFIG_PATH, append_profile_to_config, update_profile_in_config
from src.models import Profile
from src.browser.paths import resolve_browser_exe
from src.server.deps import get_profiles
from src.profiles.manager import ProfileManager
from src.server import errors
from src.server.schemas import CreateProfileRequest, ProfilesResponse, UpdateProfileRequest

router = APIRouter(tags=["profiles"])


@router.get("/browser-exe")
async def browser_exe():
    """解析本机浏览器可执行文件路径（PATH → App Paths 注册表 → 常见安装位）。
    UI 在「启动浏览器」命令上方以注释展示，复制即可直接执行；找不到的类型为 null。"""
    return {bt: resolve_browser_exe(bt) for bt in ("msedge", "chrome")}


def _build_profile(name: str, body, params: dict) -> Profile:
    """校验请求字段并构造领域模型（Create/Update 共用）"""
    if body.mode == "browser":
        if not body.browser_host or not body.port:
            raise errors.BadRequest("browser 模式需要 browser_host 与 port（远程调试端口）")
        if not (1 <= body.port <= 65535):
            raise errors.BadRequest(f"端口非法: {body.port}")
    try:
        return Profile(
            name=name, mode=body.mode,
            browser_host=body.browser_host, port=body.port,
            browser_type=body.browser_type or "msedge",
            proxy=body.proxy, params=params,
            max_sessions=body.max_sessions,
        )
    except errors.AppError:
        raise
    except Exception as e:
        raise errors.BadRequest(f"Profile 参数非法：{e}")


def _profile_detail(profiles: ProfileManager, name: str) -> dict:
    """列表信息 + 原始连接字段（proxy/params 明文、max_sessions 未解析值）——编辑表单预填用"""
    p = profiles.get(name)
    info = next(i for i in profiles.list_profiles() if i["name"] == name)
    return {**info, **p.model_dump(exclude={"name"})}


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

    profile = _build_profile(name, body, body.params or {})
    try:
        append_profile_to_config(DEFAULT_CONFIG_PATH, profile)
    except errors.AppError:
        raise
    except Exception as e:
        raise errors.BadRequest(f"新增 profile 失败：{e}")

    profiles.add(profile)
    return _profile_detail(profiles, name)


@router.get("/profiles/{name}")
async def get_profile(name: str, profiles: ProfileManager = Depends(get_profiles)):
    """单个连接详情：列表信息 + 原始配置字段（params 含明文密钥，仅本机控制台使用）"""
    p = profiles.get(name)
    if not p:
        raise errors.ProfileNotFound(f"Profile not found: {name}")
    return _profile_detail(profiles, name)


@router.put("/profiles/{name}",
            responses={400: {"description": "参数校验失败 / 写入失败"},
                       404: {"description": "profile 不存在"}})
async def update_profile(name: str, body: UpdateProfileRequest,
                         profiles: ProfileManager = Depends(get_profiles)):
    """更新连接配置：config.yaml 同名条目整体替换（其余条目与注释不动）并热加载。

    名称不可改（会话按名称引用连接）；进行中的会话继续持有旧连接不受影响，
    关闭后新会话按新配置连接。browser 模式表单不编辑 params，请求为空时保留原值。
    """
    existing = profiles.get(name)
    if not existing:
        raise errors.ProfileNotFound(f"Profile not found: {name}")

    params = body.params or (existing.params if body.mode == "browser" else {})
    profile = _build_profile(name, body, params)
    try:
        update_profile_in_config(DEFAULT_CONFIG_PATH, profile)
    except errors.AppError:
        raise
    except Exception as e:
        raise errors.BadRequest(f"更新 profile 失败：{e}")

    profiles.update(profile)
    return _profile_detail(profiles, name)


@router.post("/profiles/{name}/check")
async def check_profile(name: str, profiles: ProfileManager = Depends(get_profiles)):
    if not profiles.get(name):
        raise errors.ProfileNotFound(f"Profile not found: {name}")
    return await profiles.check(name)
