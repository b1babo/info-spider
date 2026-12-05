"""存储层门面：初始化一次，全进程共享"""
import logging
from pathlib import Path
from typing import Optional

from src.models import Resource, DedupConfig
from src.storage.database import Database
from src.storage.resources import ResourceStorage
from src.storage.action_log import ActionLog
from src.storage.session_log import SessionLog

logger = logging.getLogger(__name__)


class Storage:
    """SQLite 存储门面 —— 数据即存即落库，session 崩溃不丢数据"""

    def __init__(self, db_path: Path, dedup: DedupConfig):
        self.db = Database(db_path)
        self.resources = ResourceStorage(self.db, dedup)
        self.action_log = ActionLog(self.db)
        self.session_log = SessionLog(self.db)

    async def save_resources(self, resources: list[Resource], session_id: str, actor: str,
                             parent_resource=None, relation: str | None = None) -> dict:
        return await self.resources.save_resources(resources, session_id, actor,
                                                   parent_resource, relation)

    def close(self):
        self.db.close()


_storage: Optional[Storage] = None


def init_storage(db_path: Path, dedup: DedupConfig) -> Storage:
    global _storage
    _storage = Storage(db_path, dedup)
    return _storage


def get_storage() -> Storage:
    if _storage is None:
        raise RuntimeError("Storage not initialized — call init_storage() first")
    return _storage
