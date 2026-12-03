"""HTTP DTO（与 src.models 领域模型解耦）"""
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class RunRequest(BaseModel):
    """POST /actors/{actor}/run —— profile 可省略（该模式下唯一可用时自动选择）"""
    profile: Optional[str] = None
    url: Optional[str] = None
    params: Dict[str, Any] = Field(default_factory=dict, description="其余初始化参数，透传给 actor.init")


class CreateProfileRequest(BaseModel):
    """POST /profiles —— 新增连接配置（写回 config.yaml 并热加载）"""
    name: str
    mode: Literal["browser", "api"] = "browser"
    browser_host: Optional[str] = None
    port: Optional[int] = None
    browser_type: str = "msedge"
    proxy: Optional[str] = None
    params: Dict[str, Any] = Field(default_factory=dict, description="API 模式扩展参数，如 api_key/token")
    max_sessions: Optional[int] = None


class UpdateProfileRequest(BaseModel):
    """PUT /profiles/{name} —— 更新连接配置（名称在路径上，不可改）"""
    mode: Literal["browser", "api"]
    browser_host: Optional[str] = None
    port: Optional[int] = None
    browser_type: str = "msedge"
    proxy: Optional[str] = None
    params: Dict[str, Any] = Field(default_factory=dict)
    max_sessions: Optional[int] = None


class ActionRequest(BaseModel):
    params: Dict[str, Any] = Field(default_factory=dict)


class UpdateResourceRequest(BaseModel):
    """PUT /resources/{pk} —— 编辑资源（目前支持 hashtags；空数组 = 显式清空）"""
    hashtags: Optional[List[str]] = None

    @field_validator("hashtags")
    @classmethod
    def _clean(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return None
        cleaned = []
        for t in v:
            t = (t or "").strip().lstrip("#")
            if t and t not in cleaned:
                cleaned.append(t)
        if len(cleaned) > 32:
            raise ValueError("标签最多 32 个")
        return cleaned


class SessionOut(BaseModel):
    session_id: str
    actor: str
    profile: str
    mode: str
    url: Optional[str] = None
    status: str
    created_at: float
    uptime_seconds: float
    actions_done: list
    current_url: Optional[str] = None
    error: Optional[str] = None


class SessionsResponse(BaseModel):
    sessions: list


class ActorsResponse(BaseModel):
    actors: list


class ProfilesResponse(BaseModel):
    profiles: list


class DetailMessage(BaseModel):
    detail: str
