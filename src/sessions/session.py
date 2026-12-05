"""
Session —— actor 的一次运行实例（指针，不持久化；服务器重启即失效，数据已落库）。

actor 通过 session 拿到：
- session.page      浏览器页面（browser 模式）
- session.url       run 时传入的目标 URL
- session.save_resources(resources)   即存即落库（UPSERT + 历史快照）
- session.get_data_dir()              会话专属文件目录（如需保存附件）
"""
import logging
import time
import uuid
from pathlib import Path
from typing import Dict, Any, List, Optional, TYPE_CHECKING

from src.browser.connector import BrowserConnection
from src.api_client import build_api_client

if TYPE_CHECKING:
    from src.actors.base import BaseActor
    from src.models import Profile, Resource
    from src.storage import Storage

logger = logging.getLogger(__name__)


class Session:
    def __init__(self, actor_name: str, profile: "Profile", url: Optional[str],
                 init_params: Dict[str, Any], storage: "Storage"):
        self.session_id = f"sess_{uuid.uuid4().hex[:8]}"
        self.actor_name = actor_name
        self.profile = profile
        self.url = url
        self.init_params = init_params
        self.storage = storage

        self.actor: Optional["BaseActor"] = None
        self.conn = BrowserConnection()
        self.api_client = None  # api 模式：actor 可按需 build_api_client(profile)

        self.status: str = "created"          # created | running | closed | error
        self.created_at: float = time.time()
        self.actions_done: List[str] = []
        self.error: Optional[str] = None

    # ---------- actor 使用的接口 ----------

    @property
    def page(self):
        """browser 模式的页面对象"""
        return self.conn.page

    async def save_resources(self, resources: List["Resource"], parent_resource=None,
                             relation: str | None = None) -> Dict[str, Any]:
        """actor 的 extract 产出即存即落库。

        parent_resource：本次采集的输入建档（keyword/page/主推文），单父或父列表——
        先落库，子项 pk 追加进其关系数组（词谱系/查询谱系由此串联）
        relation：子项关系显式声明（"comment" = 对话类，挂 comment_ids），缺省按子项类型路由"""
        return await self.storage.save_resources(
            resources, self.session_id, self.actor_name, parent_resource, relation
        )

    def get_data_dir(self) -> Path:
        """会话专属数据目录 data/sessions/{session_id}/"""
        d = Path("data") / "sessions" / self.session_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    # ---------- 生命周期（由 SessionManager 调用） ----------

    async def connect(self):
        """browser 模式：建立连接；api 模式：跳过"""
        if self.profile.mode == "api":
            logger.info(f"[{self.session_id}] API mode - no browser connection")
            self.status = "running"
            return
        await self.conn.connect(self.profile)
        self.status = "running"

    async def close_connection(self):
        if self.api_client:
            try:
                await self.api_client.aclose()
            except Exception:
                pass
            self.api_client = None
        await self.conn.close()

    def info(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "actor": self.actor_name,
            "profile": self.profile.name,
            "mode": self.profile.mode,
            "url": self.url,
            "status": self.status,
            "created_at": self.created_at,
            "uptime_seconds": round(time.time() - self.created_at, 1),
            "actions_done": list(self.actions_done),
            "current_url": (self.page.url if self.page else None),
            "error": self.error,
        }
