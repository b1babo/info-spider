"""HTTP DTO（与 src.models 领域模型解耦）"""
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class RunRequest(BaseModel):
    """POST /actors/{actor}/run —— profile 可省略（该模式下唯一可用时自动选择）"""
    profile: Optional[str] = None
    url: Optional[str] = None
    params: Dict[str, Any] = Field(default_factory=dict, description="其余初始化参数，透传给 actor.init")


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
