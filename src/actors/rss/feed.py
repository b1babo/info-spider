"""
RSS Actor - 纯API模式（订阅源抓取，无浏览器）

目标即任意 feed 地址（run 时必填 url，与 web_page_actor 同类："目标即任意 URL"），
标准库 xml.etree 手写双格式解析（RSS 2.0 与 Atom），不引第三方 feedparser：

- 源本身建档为父 page（platform=web，id=pg_<hash(url)>，与 web_page_actor 同规则）
- 条目 → article（platform=web，id=guid/link，作者/分类标签/发布时间尽力提取）

指标全 0（feed 不带互动数据）——增长快照链路留给浏览器 actor 复抓。
"""
import hashlib
import logging
import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin

from src.actors.base import BaseActor
from src.api_client import build_api_client
from src.models import Resource

logger = logging.getLogger(__name__)

# RSS 条目 description 常是 HTML，剥标签后截断入库
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _strip_html(text: str) -> str:
    return _WS_RE.sub(" ", _TAG_RE.sub(" ", text or "")).strip()


def _to_iso(raw: str) -> Optional[str]:
    """RSS pubDate（RFC 822）与 Atom published/updated（ISO 8601）归一为 YYYY-MM-DDTHH:MM:SSZ"""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(raw)  # RFC 822
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))  # ISO 8601
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _local(tag: str) -> str:
    """剥掉 XML 命名空间：{http://www.w3.org/2005/Atom}entry → entry"""
    return tag.rsplit("}", 1)[-1]


def _text(el: ET.Element) -> str:
    return (el.text or "").strip() if el is not None else ""


def _find_child(el: ET.Element, name: str) -> Optional[ET.Element]:
    return next((c for c in el if _local(c.tag) == name), None)


def _find_all(el: ET.Element, name: str) -> List[ET.Element]:
    return [c for c in el if _local(c.tag) == name]


def parse_feed(xml_text: str, feed_url: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """解析 RSS 2.0 / Atom feed，返回 (源元数据, 条目列表)。

    双格式差异全部在解析层抹平：
    - RSS 2.0: <rss><channel><item>（title/link/pubDate/description/guid/dc:creator/category）
    - Atom:    <feed><entry>（title/link[@href]/published/summary|content/id/author/name/category[@term]）
    """
    root = ET.fromstring(xml_text)
    root_name = _local(root.tag)

    if root_name == "rss":  # RSS 2.0（含 0.9x/2.0）
        channel = _find_child(root, "channel")
        if channel is None:
            raise ValueError("RSS feed 缺少 <channel>")
        base = channel
        def entry_link(entry: ET.Element) -> str:
            return _text(_find_child(entry, "link"))
        def entry_author(entry: ET.Element) -> str:
            return (_text(_find_child(entry, "author"))          # RSS 2.0 <author>
                    or _text(_find_child(entry, "creator"))      # Dublin Core <dc:creator>
                    or _text(_find_child(_find_child(entry, "source"), "creator")))
        def entry_date(entry: ET.Element) -> str:
            return (_text(_find_child(entry, "pubDate"))
                    or _text(_find_child(entry, "date")))        # dc:date
        def entry_categories(entry: ET.Element) -> List[str]:
            return [_text(c) for c in _find_all(entry, "category") if _text(c)]
    elif root_name == "feed":  # Atom
        base = root
        def entry_link(entry: ET.Element) -> str:
            for link in _find_all(entry, "link"):
                href = (link.get("href") or "").strip()
                rel = link.get("rel") or "alternate"
                if href and rel == "alternate":
                    return href
            for link in _find_all(entry, "link"):  # 回落：无 rel 的第一个 link
                if (link.get("href") or "").strip():
                    return link.get("href").strip()
            return ""
        def entry_author(entry: ET.Element) -> str:
            author = _find_child(entry, "author")
            return _text(_find_child(author, "name")) if author is not None else ""
        def entry_date(entry: ET.Element) -> str:
            return _text(_find_child(entry, "published")) or _text(_find_child(entry, "updated"))
        def entry_categories(entry: ET.Element) -> List[str]:
            return [c.get("term") for c in _find_all(entry, "category")
                    if (c.get("term") or "").strip()]
    else:
        raise ValueError(f"不是 RSS/Atom feed（根元素 <{root_name}>）")

    # 源元数据（feed link 相对地址按源 URL 补全）
    feed_link = ""
    if root_name == "rss":
        feed_link = _text(_find_child(base, "link"))
    else:
        for link in _find_all(base, "link"):
            rel = link.get("rel") or "alternate"
            if rel == "alternate" and (link.get("href") or "").strip():
                feed_link = link.get("href").strip()
                break
    meta = {
        "title": _text(_find_child(base, "title")),
        "link": urljoin(feed_url, feed_link) if feed_link else feed_url,
        "description": _strip_html(_text(_find_child(base, "description"))
                                   or _text(_find_child(base, "subtitle"))),
    }

    entries = []
    items = _find_all(base, "item") if root_name == "rss" else _find_all(base, "entry")
    for item in items:
        content = (_text(_find_child(item, "encoded"))     # content:encoded（RSS 全文）
                   or _text(_find_child(item, "content"))  # Atom <content>
                   or _text(_find_child(item, "description"))
                   or _text(_find_child(item, "summary")))
        entries.append({
            "title": _strip_html(_text(_find_child(item, "title"))),
            "link": urljoin(feed_url, entry_link(item)),
            "id": _text(_find_child(item, "guid")) or _text(_find_child(item, "id")) or entry_link(item),
            "author": _strip_html(entry_author(item)),
            "date": _to_iso(entry_date(item)),
            "content": _strip_html(content)[:4000],
            "categories": entry_categories(item),
        })
    return meta, entries


class RssActor(BaseActor):
    """RSS/Atom 订阅源 Actor - 纯 API 模式"""

    actor_name = "rss_actor"
    actor_description = (
        "RSS/Atom 订阅源抓取（纯API模式）· 目标即任意 feed 地址（run 时必填 url，"
        "同 web_page_actor），源建档为父 page，条目 → article（platform=web）"
    )
    mode = "api"

    # 入口即目标 feed：url 必填（与 web_page_actor 同类，无固定入口）
    run_schema = {
        "url": {
            "required": True,
            "description": "RSS/Atom feed 地址（任意站点）",
            "example": "https://hnrss.org/frontpage",
        },
        "params": [],
    }

    def setup_actions(self):
        """注册所有业务 Actions（create/status/close 已并入生命周期）"""

        self.register_action(
            "fetch",
            self.action_fetch,
            description="拉取 feed 并解析落库（源 → 父 page，条目 → article 进其 output_ids）",
            params_schema={
                "params": [
                    {"name": "max_items", "type": "integer", "required": False, "default": 50,
                     "description": "最多入库条数（feed 顺序截断，通常最新在前）"},
                ]
            },
            result_schema={
                "status": {"type": "string", "description": "success | error"},
                "feed_title": {"type": "string", "description": "源标题（父 page 资源内容）"},
                "count": {"type": "integer", "description": "实际入库的条目数"},
                "storage_stats": {"type": "object", "description": "落库统计 {total, added, updated, skipped}"},
            },
        )

        # 状态变量
        self.feed_url = ""
        self.entry_count = 0

    # ===== 生命周期 =====

    async def init(self, session, params: Dict[str, Any]) -> Dict[str, Any]:
        """会话初始化：记录目标 feed 地址、构建 api 客户端（url 必填已在 run 端点预检）"""
        self.feed_url = (params.get("url") or session.url or "").strip()
        session.api_client = build_api_client(session.profile)
        self.entry_count = 0
        return {
            "status": "success",
            "message": "RSS actor initialized",
            "actor": self.actor_name,
            "url": self.feed_url,
        }

    async def cleanup(self, session) -> Dict[str, Any]:
        """会话收尾（api_client 由 SessionManager 统一关闭）"""
        logger.info("[cleanup] 清理 RSS actor")
        collected = self.entry_count
        self.feed_url = ""
        self.entry_count = 0
        return {"status": "success", "message": "RSS actor cleaned up",
                "entries_collected": collected}

    # ===== Actions =====

    async def action_fetch(self, session, action_params: Dict[str, Any]) -> Dict[str, Any]:
        """拉取并解析 feed：源建档为父 page（id 同 web_page_actor 规则），条目进其 output_ids"""
        if not self.feed_url:
            return {"status": "error", "message": "url is required"}
        max_items = int(action_params.get("max_items", 50))

        try:
            resp = await session.api_client.get(self.feed_url)
            resp.raise_for_status()
            meta, entries = parse_feed(resp.text, self.feed_url)
        except ET.ParseError as e:
            return {"status": "error", "message": f"feed 解析失败（不是合法 XML）: {e}"}
        except ValueError as e:
            return {"status": "error", "message": f"feed 格式不支持: {e}"}

        # 源本身建档为父 page（与 web_page_actor 的 pg_<hash> 同规则 → 同一 feed 重复抓取命中同一行）
        rid_base = hashlib.md5(self.feed_url.encode("utf-8")).hexdigest()[:12]
        parent = Resource(
            id=f"pg_{rid_base}",
            resource_type="page",
            resource_url=self.feed_url,
            resource_content=meta["description"],
            description=meta["title"] or self.feed_url,
            resource_platform="web",
        )

        children = []
        for entry in entries[:max_items]:
            if not entry["id"] and not entry["link"]:
                continue  # 无 guid 又无 link 的条目没有稳定 id，跳过防误去重
            children.append(Resource(
                id=entry["id"],
                resource_type="article",
                resource_url=entry["link"],
                resource_content=entry["title"],
                description=entry["content"],
                resource_author_name=entry["author"],
                resource_platform="web",
                resource_create_time=entry["date"],
                hashtags=entry["categories"],
            ))
        self.entry_count += len(children)

        stats = await session.save_resources(children, parent_resource=parent)
        logger.info(f"[fetch] {meta['title'] or self.feed_url} 入库 {len(children)} 条, "
                    f"added={stats.get('added')}")
        return {"status": "success", "feed_title": meta["title"],
                "count": len(children), "storage_stats": stats}
