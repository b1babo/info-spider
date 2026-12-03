// 平台元数据：slug → 展示名 / 颜色（颜色对应 styles.css 的 --p-* 变量）
export interface PlatformMeta {
  id: string;
  label: string;
  color: string;
}

export const PLATFORMS: PlatformMeta[] = [
  { id: "x", label: "Twitter/X", color: "var(--p-x)" },
  { id: "reddit", label: "Reddit", color: "var(--p-reddit)" },
  { id: "product_hunt", label: "Product Hunt", color: "var(--p-ph)" },
  { id: "google_trends", label: "Google Trends", color: "var(--p-gt)" },
  { id: "google_suggest", label: "Google Suggest", color: "var(--p-gs)" },
  { id: "google_search", label: "Google Search", color: "var(--p-gsearch)" },
  { id: "bing", label: "Bing", color: "var(--p-bing)" },
  { id: "web", label: "Web", color: "var(--p-web)" },
];

const PLATFORM_MAP: Record<string, PlatformMeta> = Object.fromEntries(
  PLATFORMS.map(p => [p.id, p]),
);

export function platformMeta(slug: string): PlatformMeta {
  return PLATFORM_MAP[slug] ?? { id: slug, label: slug, color: "var(--text-3)" };
}
