// 平台元数据：slug → 展示名 / 颜色（颜色对应 styles.css 的 --p-* 变量）/ 色块缩写（列表行首 pmark）
export interface PlatformMeta {
  id: string;
  label: string;
  color: string;
  /** 行首色块缩写（同设计稿 PlatformMark）：1-2 字符 */
  mark: string;
}

export const PLATFORMS: PlatformMeta[] = [
  { id: "x", label: "Twitter/X", color: "var(--p-x)", mark: "X" },
  { id: "reddit", label: "Reddit", color: "var(--p-reddit)", mark: "r/" },
  { id: "product_hunt", label: "Product Hunt", color: "var(--p-ph)", mark: "P" },
  { id: "hacker_news", label: "Hacker News", color: "var(--p-hn)", mark: "Y" },
  { id: "arxiv", label: "arXiv", color: "var(--p-arxiv)", mark: "aX" },
  { id: "google_trends", label: "Google Trends", color: "var(--p-gt)", mark: "G" },
  { id: "google_suggest", label: "Google Suggest", color: "var(--p-gs)", mark: "G" },
  { id: "google_search", label: "Google Search", color: "var(--p-gsearch)", mark: "G" },
  { id: "bing", label: "Bing", color: "var(--p-bing)", mark: "b" },
  { id: "web", label: "Web", color: "var(--p-web)", mark: "W" },
];

const PLATFORM_MAP: Record<string, PlatformMeta> = Object.fromEntries(
  PLATFORMS.map(p => [p.id, p]),
);

export function platformMeta(slug: string): PlatformMeta {
  return PLATFORM_MAP[slug] ?? { id: slug, label: slug, color: "var(--text-3)", mark: (slug[0] ?? "?").toUpperCase() };
}
