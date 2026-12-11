"""任意页面正文抽取（通用，与站点无关）.

供 ``web_page_actor`` 使用：run 导航到任意 URL 后调用 ``extract_and_save``，
一次性抽取页面元数据、全文、H2 章节，保存为 Resource 记录：

- ``page``：页面本身（description=页面标题（og:title 优先），resource_content=正文全文
  （简化 Readability：语义容器 article/main/[role=main] 兜底段落密度下钻），
  author/created/hashtags 来自 JSON-LD 与 og:*/citation_* 元数据）
- ``page_section``：每个 H2 章节（heading 哈希做资源 id，重抓按标题原位更新，与序号无关），
  description=章节标题，resource_content=正文要点，``analytics.rank``=章节序号；
  首个 H2 之前的正文作为 ``(lead)`` 章节排第一；整页无 H2 时全文落一条 ``(full)`` 章节。
  章节 pk 进 page 的 output_ids

zed-agent 侧（serp.fetch_page_content）消费返回的 {title, meta_description,
sections, full_text} 还原正文。与搜索结果抽取（scroll_and_extract）互不干扰。
"""
import hashlib
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from src.models import Analytics, Resource

logger = logging.getLogger(__name__)

# 单章节正文上限（字符），防止超大页面撑爆 payload
_SECTION_BODY_LIMIT = 4000
# 页面全文上限（存 page.resource_content）
_FULLTEXT_LIMIT = 50000
# hashtags 上限（来自 keywords / article:tag）
_MAX_HASHTAGS = 15

# 页面抽取：元数据（JSON-LD + og:/citation:/基本 meta）+ 首个 H2 前引言 + 全文 + H2 章节
_EXTRACT_JS = """
(maxSections) => {
  // ===== 元数据 =====
  const metaCache = {};
  for (const m of document.querySelectorAll('meta')) {
    const key = (m.getAttribute('property') || m.getAttribute('name') || '').toLowerCase();
    if (key && !(key in metaCache)) metaCache[key] = m.getAttribute('content') || '';
  }
  const pick = (...keys) => { for (const k of keys) if (metaCache[k]) return metaCache[k]; return ''; };
  const meta = {
    title: pick('og:title', 'citation_title'),
    description: pick('og:description', 'description'),
    author: pick('citation_author', 'article:author', 'author', 'parsely-author'),
    published: pick('article:published_time', 'citation_date', 'date', 'parsely-pub-date'),
    keywords: pick('keywords', 'article:tag', 'parsely-tags'),
  };
  try {
    for (const s of document.querySelectorAll("script[type='application/ld+json']")) {
      let data;
      try { data = JSON.parse(s.textContent); } catch { continue; }
      const nodes = Array.isArray(data) ? data : (data['@graph'] || [data]);
      for (const n of nodes) {
        if (!n || typeof n !== 'object') continue;
        if (!/Article|BlogPosting|NewsArticle|Posting|WebPage/i.test(String(n['@type'] || ''))) continue;
        if (!meta.published && n.datePublished) meta.published = String(n.datePublished);
        if (!meta.author) {
          const a = n.author;
          if (typeof a === 'string') meta.author = a;
          else if (a && a.name) meta.author = a.name;
          else if (Array.isArray(a) && a.length && a[0] && a[0].name) meta.author = a[0].name;
        }
        if (!meta.title && n.headline) meta.title = String(n.headline);
        if (!meta.description && n.description) meta.description = String(n.description);
        if (!meta.keywords && n.keywords)
          meta.keywords = Array.isArray(n.keywords) ? n.keywords.join(',') : String(n.keywords);
      }
    }
  } catch {}

  // ===== 全文：语义容器选起点 + 段落密度下钻 =====
  // 打分排除 comment 类命名子树（Readability 同款约定）：评论区段落多但不是正文
  let fullText = '';
  try {
    const commentish = (n) => {
      // 只命中真正的评论区容器（列表/线程/区块），不误伤 commentOnSelection 这类可评论正文
      for (let e = n; e && e !== document.body; e = e.parentElement) {
        const sig = (e.id || '') + '|' + (e.getAttribute('class') || '');
        if (/comments?[-_]?(list|thread|section|wrapper|container|panel|area)/i.test(sig)) return true;
      }
      return false;
    };
    const score = (el) => {
      // Readability 同款：段落量 × (1 - 链接密度)，导航/侧栏/目录是链接堆，被压下去
      let total = 0, link = 0;
      for (const n of el.querySelectorAll('p, li, blockquote')) {
        if (commentish(n)) continue;
        const txt = (n.innerText || '').trim();
        if (txt.length <= 40) continue;
        total += txt.length;
        for (const a of n.querySelectorAll('a')) link += (a.innerText || '').trim().length;
      }
      if (total === 0) return 0;
      return total * (1 - link / total);
    };
    const cands = [...document.querySelectorAll('article, main, [role="main"]')];
    // 语义容器优先选起点，随后一律自起点按段落密度下钻：
    // 仅当最优子容器保住 ≥70% 分数才继续，否则停住（避免钻进评论区等单一旁支）
    let cur = cands.sort((a, b) => score(b) - score(a))[0] || document.body;
    let base = score(cur);
    while (cur) {
      let best = null, bestScore = 0;
      for (const c of cur.children) {
        const s = score(c);
        if (s > bestScore) { bestScore = s; best = c; }
      }
      if (best && bestScore >= base * 0.7) { cur = best; base = bestScore; } else break;
    }
    fullText = ((cur && cur.innerText) || '').trim().slice(0, 50000);
  } catch {}

  const seen = new Set();
  const grab = (el) => {
    if (!el || seen.has(el)) return '';
    seen.add(el);
    return (el.innerText || '').trim();
  };

  // ===== H2 章节：沿 h2 后续兄弟节点走到下一个 H1/H2 =====
  const sections = [];
  let firstContentH2 = null;
  for (const h of document.querySelectorAll('h2')) {
    if (sections.length >= maxSections) break;
    const heading = (h.innerText || '').trim();
    if (!heading) continue;
    const parts = [];
    let node = h.nextElementSibling;
    while (node && node.tagName !== 'H1' && node.tagName !== 'H2') {
      if (!seen.has(node)) {
        if (['P', 'UL', 'OL', 'BLOCKQUOTE'].includes(node.tagName)) {
          const text = grab(node);
          if (text) parts.push(text);
        } else if (['DIV', 'SECTION', 'ARTICLE'].includes(node.tagName)) {
          for (const p of node.querySelectorAll('p, li, blockquote')) {
            const text = grab(p);
            if (text) parts.push(text);
          }
          seen.add(node);
        }
      }
      node = node.nextElementSibling;
    }
    const body = parts.join('\\n\\n').slice(0, 4000);
    if (body) {
      sections.push({heading, body});
      if (!firstContentH2) firstContentH2 = h;
    }
  }

  // ===== 引言：首个内容 H2 之前的正文（向前走兄弟节点，规则与章节对称） =====
  // 锚点用"第一个抓到正文的 H2"而非 DOM 首个 h2（页头 logo 等装饰性 h2 会锚错位置）
  let lead = '';
  if (firstContentH2) {
    const parts = [];
    const seenB = new Set();
    const grabB = (el) => {
      if (!el || seenB.has(el)) return '';
      seenB.add(el);
      return (el.innerText || '').trim();
    };
    let node = firstContentH2.previousElementSibling;
    while (node) {
      const tag = node.tagName;
      if (tag === 'H1' || tag === 'H2' || tag === 'HEADER' || tag === 'NAV') break;
      if (['P', 'UL', 'OL', 'BLOCKQUOTE'].includes(tag)) {
        const text = grabB(node);
        if (text) parts.unshift(text);
      } else if (['DIV', 'SECTION', 'ARTICLE'].includes(tag)) {
        const ps = [...node.querySelectorAll('p, li, blockquote')].slice(0, 25);
        if (ps.length) {
          for (const p of ps.reverse()) {
            const text = grabB(p);
            if (text) parts.unshift(text);
          }
        }
      }
      node = node.previousElementSibling;
    }
    lead = parts.join('\\n\\n').slice(0, 4000);
  }

  return {sections, lead, full_text: fullText, meta};
}
"""


def _normalize_time(raw: Optional[str]) -> Optional[str]:
    """发布时间归一为 ISO 8601（UTC），失败时原样保留"""
    if not raw:
        return None
    raw = str(raw).strip()
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    except ValueError:
        return raw or None


def _keywords_to_tags(raw: Optional[str]) -> List[str]:
    """keywords / article:tag 字符串 → hashtags 列表（去重、限长、限量）"""
    if not raw:
        return []
    parts = [p.strip() for p in re.split(r"[,，;；]", str(raw))]
    return [p for p in dict.fromkeys(parts) if 1 < len(p) <= 40][:_MAX_HASHTAGS]


async def extract_page_content(session, max_sections: int = 20) -> Dict[str, Any]:
    """在当前已导航页面上抽取元数据 / 全文 / 引言 / H2 章节."""
    page = session.page
    title = await page.title()
    result: Dict[str, Any] = {
        "url": page.url,
        "title": (title or "").strip(),
        "sections": [],
        "lead": "",
        "full_text": "",
        "meta": {},
    }
    try:
        result.update(await page.evaluate(_EXTRACT_JS, max_sections))
    except Exception as e:
        logger.warning(f"[extract_page] 页面抽取失败: {e}")

    meta = result.get("meta") or {}
    # og:title / headline 通常比 document.title 干净（少 " — 站名" 后缀）
    result["title"] = (meta.get("title") or result["title"]).strip()
    return result


def page_resources(result: Dict[str, Any], platform: str) -> Tuple[Resource, List[Resource]]:
    """抽取结果转 Resource 记录，返回 (page 父资源, page_section 子列表).

    入库时把 section 列表作为产出传给 save_resources(parent_resource=page)，
    章节 pk 即进 page 的 output_ids。"""
    rid_base = hashlib.md5(result["url"].encode("utf-8")).hexdigest()[:12]
    meta: Dict[str, Any] = result.get("meta") or {}
    full_text = (result.get("full_text") or "").strip()
    page = Resource(
        id=f"pg_{rid_base}",
        resource_type="page",
        resource_url=result["url"],
        resource_content=full_text or (meta.get("description") or "").strip(),
        description=result.get("title", ""),
        resource_author_name=(meta.get("author") or "").strip(),
        resource_create_time=_normalize_time(meta.get("published")),
        hashtags=_keywords_to_tags(meta.get("keywords")),
        resource_platform=platform,
        analytics=Analytics(),
    )

    # 章节序列：引言排第一，其后 H2 章节；整页无 H2 时全文落一条 (full) 章节
    section_raw: List[Dict[str, str]] = []
    if result.get("lead"):
        section_raw.append({"heading": "(lead)", "body": result["lead"]})
    section_raw.extend(result.get("sections", []))
    if not section_raw and full_text:
        section_raw.append({"heading": "(full)", "body": full_text})

    # 章节 id 按标题哈希（与序号无关）：重抓同标题原位更新，避免序号漂移互相覆盖
    sections = []
    used_ids: Dict[str, int] = {}
    for rank, sec in enumerate(section_raw, start=1):
        heading = (sec.get("heading") or "").strip()
        key = heading.lower() or f"rank{rank}"
        used_ids[key] = used_ids.get(key, 0) + 1
        sec_id = f"pg_{rid_base}_{hashlib.md5(key.encode('utf-8')).hexdigest()[:8]}"
        if used_ids[key] > 1:
            sec_id = f"{sec_id}_{used_ids[key]}"
        sections.append(
            Resource(
                id=sec_id,
                resource_type="page_section",
                resource_url=result["url"],
                resource_content=sec.get("body", "")[:_SECTION_BODY_LIMIT],
                description=heading,
                resource_platform=platform,
                analytics=Analytics(rank=rank),
            )
        )
    return page, sections


async def extract_and_save(session, platform: str, max_sections: int = 20) -> Dict[str, Any]:
    """抽取当前页面并保存（web_page_actor 的 extract action，即存即落库）."""
    result = await extract_page_content(session, max_sections)
    page_res, section_res = page_resources(result, platform)

    stats = await session.save_resources(section_res, parent_resource=page_res)
    meta: Dict[str, Any] = result.get("meta") or {}

    logger.info(
        f"[extract_page] url={result['url']} 章节={len(result.get('sections', []))} "
        f"全文={len(result.get('full_text', ''))}字 added={stats.get('added')}"
    )
    return {
        "status": "success",
        "url": result["url"],
        "title": result.get("title", ""),
        "meta_description": (meta.get("description") or "").strip(),
        "author": (meta.get("author") or "").strip(),
        "published_at": _normalize_time(meta.get("published")),
        "hashtags": _keywords_to_tags(meta.get("keywords")),
        "full_text_chars": len(result.get("full_text", "")),
        "section_count": len(result.get("sections", [])),
        "storage_stats": stats,
    }
