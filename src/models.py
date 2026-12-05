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
    # 搜索结果在结果页中的位置（SERP rank，1 = 第一名）；非搜索类资源恒 0
    rank: int = 0


class Author(BaseModel):
    id: str = ""

    author_url: str = ""
    author_name: str = ""
    author_display_name: str = ""

    following_count: int = 0
    followers_count: int = 0
    description: str = ""


# resource_links 混装两类语义，按常量组分桶（存储仍是一个列表，不拆字段；
# UI/agent 消费时以此为准，web-ui 侧有镜像常量，见 docs/schema-design.md）：
CONTENT_LINK_TYPES = frozenset({
    "link", "image", "video",
})  # 内容组成（part-of）：对象不是资源，是这条内容自身的一部分；
    # 跨平台通用——reddit/HN/product_hunt 的外链与媒体也存 resource_links
REF_LINK_TYPES = frozenset({
    "quoted_tweet",       # 引用了谁
    "retweeted_tweet",    # 转的是谁
    "conversation_thread",  # 线程前文
    "reply_to",           # 回复了谁（兼是子行身上唯一的"我回复了谁"记录——结构关系记在父行 comment_ids，子行没有 parent 字段）
})  # 资源指涉（refers-to）：对象本身是一条推文资源，有独立平台身份，可按 URL 解析到库内 pk；仅 twitter actor 写入


class ResourceLink(MyBase):
    """从 resource content 中提取的链接实体（twitter entities 家族同构归一）。
    type 分属两类语义（见上方常量组）：CONTENT_LINK_TYPES 内容组成 / REF_LINK_TYPES 资源指涉。
    渲染方式（画廊/列表/溯源）由 UI 按 type 分桶"""
    type: str = ""            # CONTENT_LINK_TYPES 或 REF_LINK_TYPES 中的值
    url: str = ""             # 主地址（图片 CDN / 最高码率 mp4 / 展开后外链 / 溯源推文地址）
    expanded_url: str = ""    # twitter t.co 展开地址（仅 link 有意义）
    author: str = ""          # 溯源条目（REF_LINK_TYPES）的来源作者（内容组成为空）


# resource_type 只描述"我是什么"，必填枚举（见 docs/schema-design.md）：
# 与谁产生我、我产出谁无关——产出关系由 output_ids / comment_ids 数组承载
RESOURCE_TYPES = Literal[
    "keyword",            # 词：搜索建议、相关搜索词（输入建档同用此类型，词谱系由此串联）
    "hot_topic",          # X 热搜榜单项
    "keyword_trend",      # 关键词的搜索趋势报告（google trends）
    "tweet",              # 推文（含回复推文）
    "article",            # X 长文
    "post",               # reddit 帖子
    "product",            # product hunt 产品
    "comment",            # 评论（也是资源，入主表）
    "search_result",      # 搜索引擎自然结果（google/bing 统一）
    "people_also_ask",    # 相关问题
    "shopping_result",    # google 购物建议
    "page",               # 通用页面抽取：页面本身
    "page_section",       # 通用页面抽取：H2 章节
]


def keyword_id(word: str) -> str:
    """关键词统一 id：suggest 建议词、搜索查询词、trends 输入词共用同一规则，
    同一个词在各处建档命中同一条资源，词谱系借此串联"""
    import hashlib
    return f"kw_{hashlib.md5(word.strip().lower().encode('utf-8')).hexdigest()[:16]}"


class ResourceBase(MyBase):
    id: str = ""
    resource_type: RESOURCE_TYPES
    resource_url: str = ""
    resource_content: str = ""

    resource_author_name: str = ""
    resource_author_display_name: str = ""
    resource_author_url: str = ""

    resource_platform: str = ""

    # 从 content 提取的链接实体（外链/图片/视频/溯源，见 ResourceLink）。
    # 注意与 resource_url 区分：后者是资源自身的地址
    resource_links: List[ResourceLink] = Field(default_factory=list)

    hashtags: List[str] = Field(default_factory=list)

    resource_create_time: Optional[str] = None
    resource_update_time: Optional[str] = None

    is_pinned: bool = False
    analytics: Analytics = Field(default_factory=Analytics)

    # 生我时的搜索条件（time_range / geo / language…），多数资源为空
    conditions: Dict[str, Any] = Field(default_factory=dict)


class Resource(ResourceBase):
    description: str = ""
    # 内存嵌套：storage 落库时展开为独立的 comment 资源行并回填 comment_ids
    # （若本资源自身是 comment，则嵌套的是楼中楼，走 output_ids）
    comment_resource: List = Field(default_factory=list)


# ====================
# 平台标识（展示名 → slug）
# ====================

_PLATFORM_SLUGS = {
    "x/twitter": "x",
    "reddit": "reddit",
    "product hunt": "product_hunt",
    "hacker news": "hacker_news",
    "arxiv": "arxiv",
    "google trends": "google_trends",
    "google suggest": "google_suggest",
    "google search": "google_search",
    "bing search": "bing",
    "web": "web",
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
