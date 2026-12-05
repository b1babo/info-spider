// API DTO：与 src/server/schemas.py 及各路由返回结构一一对应
export interface ActionParam {
  name: string;
  type: string;
  required?: boolean;
  default?: unknown;
  description?: string;
}

/** action.params / actor.run.params 的结构是 {"params": [...]}（沿用 BaseActor params_schema） */
export interface ActionParam {
  name: string;
  type: string;
  required?: boolean;
  default?: unknown;
  description?: string;
}

/** action 返回值 schema：键 → 类型 + 说明（供 agent/MCP outputSchema 映射） */
export interface ResultSchema {
  [key: string]: { type: string; description?: string };
}

export interface ActionInfo {
  name: string;
  description: string;
  params: { params: ActionParam[] };
  result: ResultSchema;
}

/** run 初始化的 url 规格（url=null 表示该 actor 不用 URL，如固定导航/纯 API） */
export interface RunUrlSpec {
  required?: boolean;
  /** 语义固定的入口页：输入框预填，init 缺省回退到它 → 可零参数运行 */
  default?: string;
  description?: string;
  example?: string;
}

/** actor.run：run 初始化参数 schema（params 与 action 的 params 同构） */
export interface RunSchema {
  url: RunUrlSpec | null;
  params: ActionParam[];
  /** 列出的 url/params 至少提供一个（如 search 系的 ["query", "url"]） */
  requires_any?: string[];
}

export interface ActorInfo {
  name: string;
  class: string;
  description: string;
  mode: "browser" | "api";
  run: RunSchema;
  actions: ActionInfo[];
}

/** 重抓方式解析（GET /api/resources/{pk}/refetch）：actor 的 refetch 声明匹配结果，
 * 前端据此预填运行弹层并自动串 run → action → close */
export interface RefetchInfo {
  resource_pk: number;
  actor: string;
  mode: "browser" | "api";
  action: string;
  url: string | null;
  params: Record<string, unknown>;
}

export interface SessionInfo {
  session_id: string;
  actor: string;
  profile: string;
  mode: string;
  url: string | null;
  status: string;
  created_at: number; // epoch 秒
  uptime_seconds: number;
  actions_done: string[];
  current_url?: string | null;
  error?: string | null;
}

export interface ProfileInfo {
  name: string;
  mode: string;
  target: string;
  health: string; // online | offline | unchecked
  checked_at?: string | null; // 最近一次探测时间（ISO UTC；unchecked 时为 null）
  busy: boolean; // 并发名额已满
  busy_count?: number; // 当前占用数
  max_sessions?: number; // 并发上限（默认 3）
  busy_sessions?: string[]; // 占用中的 session_id 列表
  busy_by?: string | null;
  // browser 模式原始连接字段（供拼启动命令）
  browser_host?: string;
  port?: number;
  browser_type?: string;
}

/** GET/PUT /api/profiles/{name}：列表信息 + 原始配置字段（编辑表单预填用）。
 *  注意 max_sessions 此处是未解析的配置值（null=未设置），与列表里的默认解析值不同 */
export interface ProfileDetail extends ProfileInfo {
  proxy?: string | null;
  params?: Record<string, unknown>;
}

export interface Analytics {
  views: number;
  likes: number;
  replies: number;
  shares: number;
  bookmarks: number;
  references: number;
  /** 搜索结果位置（SERP rank，1 = 第一名）；非搜索类恒 0 */
  rank: number;
}

export interface ResourceSummary {
  pk: number;
  id: string;
  platform: string;
  resource_type: string;
  url: string | null;
  content: string;
  description: string | null;
  author: { name: string; display_name: string | null; url: string | null };
  hashtags: string[];
  output_count: number; // 关系①：产出资源的数量
  comment_count: number; // 关系②：评论数量
  created: string | null;
  first_seen_at: string;
  last_seen_at: string;
  capture_count: number;
  /** 建档会话（INSERT 时写入，UPDATE 永不覆盖；老数据/评论行为空） */
  first_session_id?: string;
  analytics: Analytics;
  /** 点赞快照序列（时间升序，最近 12 条）——列表行 sparkline 用，仅列表接口返回 */
  likes_history?: number[];
  /** 父关系来源（仅详情端点 parents 返回）：output=派生产出，comment=对话类（被回复推文/所属帖子） */
  via?: "output" | "comment";
}

export interface AnalyticsSnapshot {
  captured_at: string;
  session_id: string | null;
  view_count: number;
  like_count: number;
  reply_count: number;
  share_count: number;
  bookmark_count: number;
  referenced_count: number;
  rank: number;
}

/** 正文内链接实体（raw.resource_links）：混装两类语义，按常量组分桶（镜像 src/models.py）：
 *  CONTENT_LINK_TYPES 内容组成（part-of）= link/image/video —— 对象不是资源，是内容自身的一部分
 *  REF_LINK_TYPES 资源指涉（refers-to）= quoted_tweet/retweeted_tweet/conversation_thread/reply_to ——
 *  对象本身是推文资源，有独立身份 */
export interface ResourceLink {
  type: string;      // CONTENT_LINK_TYPES 或 REF_LINK_TYPES 中的值
  url: string;      // 主地址（图片 CDN / 最高码率 mp4 / 展开后外链 / 溯源推文地址）
  expanded_url: string;
  author: string;    // 溯源条目的来源作者（非溯源为空）
}

export interface ResourceDetail extends ResourceSummary {
  raw: Record<string, unknown>;
  history: AnalyticsSnapshot[];
  conditions: Record<string, unknown>; // 生我时的搜索条件
  output_ids: number[];
  comment_ids: number[];
  /** 谱系：父（反查一跳）/ 产出 / 评论（评论也是资源，完整摘要） */
  parents: ResourceSummary[];
  outputs: ResourceSummary[];
  comments: ResourceSummary[];
}

export interface Paged<T> {
  total: number;
  items: T[];
  limit: number;
  offset: number;
}

export interface Stats {
  total: number;
  by_platform: Record<string, number>;
  by_actor: Record<string, number>;
  this_week: number;
  prev_week: number;
  total_likes: number;
  runs_recent: number;
}

/** GET /api/stats/daily → {days, daily: {"2026-11-30": {x: 3, ...}}} */
export interface DailySeries {
  days: number;
  daily: Record<string, Record<string, number>>;
}

/** GET /api/stats/composition — 内容构成画像 */
export interface CompositionStats {
  by_type: { type: string; count: number }[];
  top_authors: { name: string; count: number; likes: number }[];
  top_hashtags: { tag: string; count: number }[];
  /** 发布日期 → 条数（稀疏，近 90 天；前端补连续） */
  created_hist: Record<string, number>;
}

/** GET /api/stats/actors — 能力健康度（按 actor 聚合） */
export interface ActorStatsItem {
  actor: string;
  runs: number;
  errors: number;
  avg_ms: number;
  total: number;   // 累计抓取
  added: number;   // 累计入库
  skipped: number; // 累计去重跳过
  first_at: string;
  last_at: string;
}

/** GET /api/stats/growth — 增长追踪：相邻快照配对求 Δ */
export interface GrowthMover {
  pk: number;
  platform: string;
  resource_type: string;
  content: string;
  author: string;
  likes_now: number;
  delta_likes: number;
  delta_views: number;
  delta_replies: number;
}

export interface GrowthStats {
  movers: GrowthMover[];
  /** 日期 → 当日新增互动量（快照差值合计，可为负） */
  daily_delta: Record<string, { likes: number; views: number; replies: number }>;
}

/** GET /api/stats/lineage — 词谱系产出力榜（父资源按产出数，分平台计数） */
export interface LineageItem {
  pk: number;
  platform: string; // 父资源所在平台
  resource_type: string;
  content: string;
  author: string;
  total: number;
  by_platform: Record<string, number>;
}

/** GET /api/stats/keywords — 关键词分布（词云语料：全库 content+description 分词计频） */
export interface KeywordStat {
  word: string;
  count: number;
}

export interface ActionRun {
  id: number;
  session_id: string;
  actor: string;
  action: string;
  started_at: string; // ISO UTC
  duration_ms: number;
  total: number;
  added: number;
  skipped: number;
  status: string;
  error: string | null;
  params?: Record<string, unknown>;
}

/** GET /sessions-history：action_runs 按 session_id 聚合（历史会话，只读） */
export interface SessionHistoryItem {
  session_id: string;
  actor: string;
  profile: string;
  mode: string;
  url: string;
  run_params: Record<string, unknown>;
  created_at: string; // ISO UTC
  closed_at: string | null;
  status: "run" | "closed" | "error";
  // 以下来自 action_runs 汇总（0-action 会话为 0 / null）
  run_count: number;
  first_run_at: string | null;
  last_run_at: string | null;
  total_collected: number;
  total_added: number;
  total_skipped: number;
  error_count: number;
}

export interface RunRequest {
  profile?: string;
  url?: string;
  params?: Record<string, unknown>;
}

/** POST /profiles —— 新增连接配置（写回 config.yaml 并热加载） */
export interface CreateProfileRequest {
  name: string;
  mode: "browser" | "api";
  browser_host?: string;
  port?: number;
  browser_type?: string;
  proxy?: string;
  params?: Record<string, unknown>;
  max_sessions?: number;
}

/** PUT /profiles/{name} —— 更新连接配置（名称在路径上，不可改） */
export type UpdateProfileRequest = Omit<CreateProfileRequest, "name">;

/** GET /browser-exe —— 本机浏览器可执行文件路径（null = 未安装/未找到） */
export interface BrowserExeInfo {
  msedge: string | null;
  chrome: string | null;
}
