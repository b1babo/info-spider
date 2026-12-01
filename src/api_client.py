"""API 模式 actor 共用的 httpx 客户端（带 profile 代理配置）"""
import logging
from typing import Optional, TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from src.models import Profile

logger = logging.getLogger(__name__)


def build_api_client(profile: "Profile", timeout: float = 30.0) -> httpx.AsyncClient:
    """按 profile 构造异步 HTTP 客户端（api 模式）"""
    proxies: Optional[str] = getattr(profile, "proxy", None)
    return httpx.AsyncClient(
        proxy=proxies,
        timeout=timeout,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Info-Spider/1.0"},
    )
