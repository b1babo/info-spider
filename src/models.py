"""
领域数据模型 —— 与 HTTP 层解耦，存储和 Actor 都用这一层。
（TaskConfig / ActionConfig 已随任务模型移除）
"""
from pydantic import BaseModel, Field, field_validator, model_validator
from typing import Any, List, Literal, Optional, Dict
from datetime import datetime, timezone


# ====================
# 输出数据模型（抓取到的数据）
# ====================

class MyBase(BaseModel):
    pass


class Analytics(MyBase):
    view_count: int = 0
    like_count: int = 0
    reply_count: int = 0
    share_count: int = 0
    bookmark_count: int = 0
    referenced_count: int = 0


class Author(BaseModel):
    id: str = ""

    author_url: str = ""
    author_name: str = ""
    author_display_name: str = ""

    following_count: int = 0
    followers_count: int = 0
    description: str = ""


class ResourceMedia(MyBase):
    media_type: str = ""
    media_url: str = ""


class ResourceBase(MyBase):
    id: str = ""
    # share original conversation
    resource_type: str = "original"
    resource_url: str = ""
    resource_content: str = ""

    resource_author_name: str = ""
    resource_author_display_name: str = ""
    resource_author_url: str = ""

    resource_platform: str = ""
    resource_platform_url: str = ""

    urls: List = Field(default_factory=list)

    resource_media: List[ResourceMedia] = Field(default_factory=list)
    hashtags: List[str] = Field(default_factory=list)

    resource_create_time: Optional[str] = None
    resource_update_time: Optional[str] = None

    is_pinned: bool = False
    analytics: Analytics = Field(default_factory=Analytics)


class Comment(ResourceBase):
    pass


class Resource(ResourceBase):
    description: str = ""
    reference_resource: List = Field(default_factory=list)
    share_resource: List = Field(default_factory=list)
    conversation_resource: List = Field(default_factory=list)

    comment_resource: List = Field(default_factory=list)


# ====================
# 平台标识（展示名 → slug）
# ====================

_PLATFORM_SLUGS = {
    "x/twitter": "x",
    "reddit": "reddit",
    "product hunt": "product_hunt",
    "google trends": "google_trends",
    "google suggest": "google_suggest",
    "google search": "google_search",
    "bing search": "bing",
}


def platform_slug(name: str) -> str:
    """把 actor 填写的平台展示名归一化为 slug（用于存储过滤与统计）"""
    key = (name or "").strip().lower()
    if key in _PLATFORM_SLUGS:
        return _PLATFORM_SLUGS[key]
    return key.replace("/", "_").replace(" ", "_") or "unknown"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ====================
# 配置模型（config.yaml）
# ====================

class Profile(BaseModel):
    name: str = Field(..., description="配置名称")

    # 运行模式
    mode: Literal["browser", "api"] = Field("browser", description="运行模式：browser(连接浏览器) 或 api(纯API请求)")

    # 浏览器模式字段
    port: Optional[int] = Field(None, description="远程调试端口")
    browser_host: Optional[str] = Field("localhost", description="浏览器主机地址（支持远程 IP 或域名）")
    browser_type: str = Field("msedge", description="msedge 或 chrome")

    # API 模式字段
    proxy: Optional[str] = Field(None, description="代理服务器地址 (格式: http://host:port 或 socks5://host:port)")

    params: Dict[str, Any] = Field(default_factory=dict, description="额外的扩展配置参数，如 API 密钥等")

    # 并发控制
    max_sessions: Optional[int] = Field(
        None, description="同 profile 并发 session 上限（默认 3；设 1 恢复互斥占用）")

    @model_validator(mode='after')
    def check_mode_requirements(self):
        if self.mode == 'browser':
            if not self.port:
                raise ValueError("在 'browser' 模式下，必须配置 'port'")
        return self


class DedupConfig(BaseModel):
    """全局去重策略（不再按任务配置）"""
    strategy: Literal["none", "id", "url", "both"] = Field("both", description="none=不去重 / id=按资源ID / url=按规范化URL / both=任一命中")
    url_normalize: bool = Field(True, description="URL 去重时是否规范化（去跟踪参数等）")
    ttl_days: int = Field(30, description="analytics_history 快照保留天数")


class StorageConfig(BaseModel):
    path: str = Field("data/spider.db", description="SQLite 数据库文件路径")
    dedup: DedupConfig = Field(default_factory=DedupConfig)


class ServerConfig(BaseModel):
    host: str = Field("127.0.0.1", description="服务器监听地址")
    port: int = Field(7666, description="服务器监听端口")


class AppConfig(BaseModel):
    server: ServerConfig = Field(default_factory=ServerConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    profiles: List[Profile] = Field(default_factory=list)

    def get_profile(self, name: str) -> Optional[Profile]:
        for p in self.profiles:
            if p.name == name:
                return p
        return None
