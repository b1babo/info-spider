// 资源类型元数据（对标 platforms.ts 的 platformMeta）：
// 每种 resource_type 的显示名 / 大类 / 有意义的指标子集（语义挪用在展示层改名）
export type MetricKey = "views" | "likes" | "replies" | "shares" | "bookmarks" | "references" | "rank";

export interface TypeMeta {
  id: string;
  label: string;
  group: "关键词类" | "内容类" | "搜索/抽取类";
  /** 指标子集（顺序即展示顺序）；label 可改写挪用语义（如 hot_topic 的 replies = 相关推文） */
  metrics?: { key: MetricKey; label: string }[];
  /** 无有意义指标（全 0）的类型隐藏指标区 */
  hideMetrics?: boolean;
}

export const RESOURCE_TYPES: TypeMeta[] = [
  // 关键词类
  { id: "keyword", label: "关键词", group: "关键词类", hideMetrics: true },
  { id: "hot_topic", label: "热搜话题", group: "关键词类",
    metrics: [{ key: "replies", label: "相关推文" }] },
  { id: "keyword_trend", label: "关键词趋势", group: "关键词类",
    metrics: [{ key: "likes", label: "峰值热度" }, { key: "views", label: "均值热度" }] },
  // 内容类
  { id: "tweet", label: "推文", group: "内容类" },
  { id: "article", label: "长文", group: "内容类" },
  { id: "post", label: "帖子", group: "内容类" },
  { id: "product", label: "产品", group: "内容类" },
  { id: "comment", label: "评论", group: "内容类",
    metrics: [{ key: "likes", label: "赞" }] },
  // 搜索/抽取类（rank = SERP 位置 / 章节序号，第 1 名 = 1；其余指标搜索结果恒 0）
  { id: "search_result", label: "搜索结果", group: "搜索/抽取类",
    metrics: [{ key: "rank", label: "排名" }] },
  { id: "people_also_ask", label: "相关问题", group: "搜索/抽取类",
    metrics: [{ key: "rank", label: "排名" }] },
  { id: "shopping_result", label: "购物建议", group: "搜索/抽取类",
    metrics: [{ key: "rank", label: "排名" }] },
  { id: "page", label: "页面", group: "搜索/抽取类", hideMetrics: true },
  { id: "page_section", label: "页面章节", group: "搜索/抽取类",
    metrics: [{ key: "rank", label: "章节序号" }] },
];

const TYPE_MAP: Record<string, TypeMeta> = Object.fromEntries(
  RESOURCE_TYPES.map(t => [t.id, t]),
);

const DEFAULT_METRICS: { key: MetricKey; label: string }[] = [
  { key: "views", label: "浏览" },
  { key: "likes", label: "点赞" },
  { key: "replies", label: "回复" },
  { key: "shares", label: "分享" },
  { key: "bookmarks", label: "收藏" },
  { key: "references", label: "引用" },
];

export function typeMeta(id: string): TypeMeta {
  return TYPE_MAP[id] ?? { id, label: id || "未知", group: "内容类" };
}

/** 该类型应展示的指标（含语义改名）；hideMetrics 的类型返回空 */
export function metricsFor(id: string): { key: MetricKey; label: string }[] {
  const tm = typeMeta(id);
  if (tm.hideMetrics) return [];
  return tm.metrics ?? DEFAULT_METRICS;
}
