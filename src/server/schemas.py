"""HTTP DTO（与 src.models 领域模型解耦）"""
from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, Field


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
