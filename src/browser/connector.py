"""
浏览器连接：CDP connect_over_cdp → 复用已有 context（保留登录态）→ 新建 page。
一个 profile 同时只有一个 session 使用（占用锁在 ProfileManager）。
连接对象挂在 Session 上，由 SessionManager 负责 close。
"""
import logging
from typing import Optional, TYPE_CHECKING

from playwright.async_api import Browser, BrowserContext, Page, async_playwright

if TYPE_CHECKING:
    from src.models import Profile
    from src.sessions.session import Session

logger = logging.getLogger(__name__)


class BrowserConnection:
    """持有一次会话的 playwright/browser/context/page"""

    def __init__(self):
        self._playwright = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None

    def is_page_accessible(self) -> bool:
        if self.page is None:
            return False
        try:
            _ = self.page.url
            return True
        except Exception:
            return False

    async def connect(self, profile: "Profile"):
        """连接远程/本地浏览器并新建 page（保留登录信息的 context）"""
        logger.info(f"[connector] Connecting to {profile.browser_host}:{profile.port} ...")
        self._playwright = await async_playwright().start()
        browser_url = f"http://{profile.browser_host or 'localhost'}:{profile.port}"
        self.browser = await self._playwright.chromium.connect_over_cdp(browser_url)

        if not self.browser.contexts:
            self.context = await self.browser.new_context()
        else:
            self.context = self.browser.contexts[0]

        self.page = await self.context.new_page()
        logger.info(f"[connector] Connected, page ready")

    async def close(self):
        for attr in ("page", "browser"):
            obj = getattr(self, attr, None)
            if obj:
                try:
                    await obj.close()
                except Exception:
                    pass
                setattr(self, attr, None)
        if self._playwright:
            try:
                await self._playwright.stop()
            except Exception:
                pass
            self._playwright = None
        logger.info("[connector] Connection closed")
