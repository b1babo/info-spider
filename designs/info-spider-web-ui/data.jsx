// ============ 模拟数据层（对应 Actor × Session API + SQLite 表结构） ============
// RESOURCES     → resources 表
// history       → analytics_history 表（互动数据历史）
// ACTORS        → GET /actors（src/actors/ 自动发现，12 个，action 与服务端一致）
// SESSIONS      → GET /api/sessions（运行时会话，内存态）
// ACTION_RUNS   → action_runs 表（每次 action 执行记录）
// 日期基准：今天 = 2026-11-30，全部数据自洽可计算

const NOW = new Date("2026-11-30T15:20:00");

const PLATFORMS = [
  { id: "x",       name: "X/Twitter",     mark: "X",  color: "var(--p-x)" },
  { id: "reddit",  name: "Reddit",        mark: "r/", color: "var(--p-reddit)" },
  { id: "ph",      name: "Product Hunt",  mark: "P",  color: "var(--p-ph)" },
  { id: "gt",      name: "Google Trends", mark: "G",  color: "var(--p-gt)" },
  { id: "gs",      name: "Google Suggest",mark: "G",  color: "var(--p-gs)" },
  { id: "gsearch", name: "Google 搜索",    mark: "G",  color: "var(--p-gsearch)" },
  { id: "bing",    name: "Bing 搜索",      mark: "b",  color: "var(--p-bing)" },
];

const PLATFORM_MAP = Object.fromEntries(PLATFORMS.map(p => [p.id, p]));

// 任务/任务模板/调度概念已废弃 —— 能力(Actor) + 连接(Profile) → run 实例化为会话(Session)

// ---------- Profile（连接层，GET /profiles） ----------
const PROFILES = [
  { name: "twitter", mode: "browser", target: "msedge @ 192.168.2.119:9222 (CDP)",
    health: "online", note: "远程浏览器 · CDP 单连接" },
  { name: "reddit", mode: "browser", target: "msedge @ 192.168.2.119:9223 (CDP)",
    health: "offline", note: "连接被拒绝 · 最近一次失败 11-27 18:02" },
  { name: "product_hunt", mode: "api", target: "api.producthunt.com · token OovE••••••••",
    health: "unchecked", note: "纯 API，无需浏览器" },
  { name: "api_with_proxy", mode: "api", target: "proxy http://127.0.0.1:20171",
    health: "online", note: "本地代理可用 · 11-30 实测通过" },
];

// ---------- Actor（能力层，GET /actors —— 与服务端 src/actors/ 自动发现结果一致，仅业务 action） ----------
// params: [名称, 必填?]；init/cleanup 生命周期由 run/close 端点托管，不对外暴露
const ACTORS = [
  { name: "twitter_user_actor", cls: "TwitterUserActor", mode: "browser",
    desc: "Twitter/X 用户主页抓取：推文 + 文章双列表",
    actions: [
      { name: "intercept_response", desc: "拦截平台 API 响应辅助解析", params: [{ p: "enable" }] },
      { name: "fetch_tweets", desc: "切换到帖子列表页", params: [{ p: "url" }] },
      { name: "fetch_articles", desc: "切换到文章列表页", params: [{ p: "max" }, { p: "time_range" }, { p: "fetch_body" }, { p: "scroll_times" }] },
      { name: "scroll_and_extract", desc: "滚动并提取当前列表，即存即落库", params: [{ p: "scroll_times" }, { p: "max" }, { p: "time_range" }, { p: "reset" }, { p: "fetch_body" }] },
    ] },
  { name: "twitter_trending_actor", cls: "TwitterTrendingActor", mode: "browser",
    desc: "Twitter/X 趋势页（Explore · Trending）",
    actions: [
      { name: "intercept_response", desc: "拦截趋势 API 响应", params: [{ p: "enable" }] },
      { name: "scroll_and_extract", desc: "滚动并提取趋势词条，立即入库", params: [{ p: "scroll_times" }, { p: "max" }, { p: "reset" }] },
    ] },
  { name: "twitter_random_reading_actor", cls: "TwitterRandomReadingActor", mode: "browser",
    desc: "Twitter/X 首页随机推荐（为你推荐 / 关注双 Tab）",
    actions: [
      { name: "scroll_and_extract", desc: "滚动并提取时间线推文", params: [{ p: "scroll_times" }, { p: "max" }, { p: "time_range" }, { p: "reset" }] },
    ] },
  { name: "twitter_tweet_actor", cls: "TwitterTweetActor", mode: "browser",
    desc: "单条推文/文章处理，自动判断类型",
    actions: [
      { name: "visit", desc: "访问单条 URL 并提取（含评论）", params: [{ p: "tweet_url", req: true }, { p: "extract_replies" }, { p: "max_replies" }] },
    ] },
  { name: "twitter_article_actor", cls: "TwitterArticleActor", mode: "browser",
    desc: "Twitter/X 文章列表滚动抓取 + 逐篇正文（Markdown 落盘）",
    actions: [
      { name: "scroll_and_extract", desc: "滚动文章列表并逐篇抓取完整正文", params: [{ p: "scroll_times" }, { p: "max" }, { p: "time_range" }, { p: "fetch_body" }] },
    ] },
  { name: "reddit_community_actor", cls: "RedditCommunityActor", mode: "browser",
    desc: "Reddit 社区帖子列表抓取",
    actions: [
      { name: "scroll_and_extract", desc: "滚动并提取帖子（含评论树）", params: [{ p: "scroll_times" }, { p: "max" }, { p: "max_comments_depth" }, { p: "max_comments_per_level" }, { p: "reset" }] },
    ] },
  { name: "reddit_post_actor", cls: "RedditPostActor", mode: "browser",
    desc: "单个 Reddit 帖子深度抓取",
    actions: [
      { name: "visit", desc: "访问单个帖子 URL 并提取", params: [{ p: "post_url", req: true }, { p: "extract_comments" }, { p: "max_comments" }] },
    ] },
  { name: "google_trends_actor", cls: "GoogleTrendsActor", mode: "browser",
    desc: "Google Trends 趋势分析与地区兴趣",
    actions: [
      { name: "search_trends", desc: "按关键词抓取趋势", params: [{ p: "keyword", req: true }, { p: "time_range" }, { p: "geo" }] },
      { name: "compare_keywords", desc: "多关键词对比", params: [{ p: "keywords", req: true }, { p: "time_range" }, { p: "geo" }] },
      { name: "regional_interest", desc: "地区兴趣分布", params: [{ p: "keyword", req: true }, { p: "geo" }, { p: "time_range" }] },
    ] },
  { name: "google_suggest_actor", cls: "GoogleSuggestActor", mode: "api",
    desc: "Google 搜索建议关键词挖掘，无需浏览器",
    actions: [
      { name: "get_suggestions", desc: "获取单个关键词的搜索建议", params: [{ p: "keyword", req: true }, { p: "language" }] },
      { name: "expand_keywords", desc: "种子词扩展（字母表/疑问/修饰词）", params: [{ p: "seed", req: true }, { p: "alphabet" }, { p: "questions" }, { p: "modifiers" }, { p: "language" }] },
      { name: "batch_expand", desc: "批量扩展多个种子词", params: [{ p: "seeds", req: true }, { p: "max_per_seed" }, { p: "delay" }] },
    ] },
  { name: "google_search_actor", cls: "GoogleSearchActor", mode: "browser",
    desc: "Google 搜索结果抓取（浏览器模式）",
    actions: [
      { name: "extract_page", desc: "提取当前页结果（不滚动）", params: [{ p: "max_sections" }] },
      { name: "scroll_and_extract", desc: "滚动并提取搜索结果", params: [{ p: "scroll_times" }, { p: "max" }] },
    ] },
  { name: "bing_search_actor", cls: "BingSearchActor", mode: "browser",
    desc: "Bing 搜索结果抓取（浏览器模式）",
    actions: [
      { name: "extract_page", desc: "提取当前页结果（不滚动）", params: [{ p: "max_sections" }] },
      { name: "scroll_and_extract", desc: "滚动并提取搜索结果", params: [{ p: "scroll_times" }, { p: "max" }] },
    ] },
  { name: "product_hunt_actor", cls: "ProductHuntActor", mode: "api",
    desc: "Product Hunt API 抓取，无需浏览器",
    actions: [
      { name: "extract", desc: "拉取产品数据并入库", params: [{ p: "days_back" }, { p: "per_page" }, { p: "topic" }, { p: "max" }] },
    ] },
];

const ACTOR_MAP = Object.fromEntries(ACTORS.map(a => [a.name, a]));

// ---------- 活跃会话（GET /api/sessions：run 即实例化，sess_id 调 action，close 收尾） ----------
const SESSIONS = [
  { session_id: "sess_7f3a9c2e", actor: "twitter_user_actor", profile: "twitter", mode: "browser",
    url: "https://x.com/GitHub_Daily", status: "running", created: "2026-11-30T15:02:00Z",
    actions_done: ["init", "fetch_tweets", "scroll_and_extract"] },
  { session_id: "sess_4f02a3d9", actor: "google_suggest_actor", profile: "api_with_proxy", mode: "api",
    url: null, status: "running", created: "2026-11-30T15:14:00Z",
    actions_done: ["init", "get_suggestions"] },
];

// ---------- 工具 ----------
function hashSeed(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = (h * 16777619) >>> 0; }
  return h;
}
function mulberry(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// analytics_history 生成器：从当前值向过去回溯出抓取历史
function makeHistory(seedStr, current, points, spanDays, lastSeenOffsetH) {
  const rnd = mulberry(hashSeed(seedStr));
  const out = [];
  const span = spanDays * 24 * 3600 * 1000;
  for (let i = points - 1; i >= 0; i--) {
    const prog = i === 0 ? 1 : 1 - (i / points) * (0.55 + rnd() * 0.35);
    const jitter = i === 0 ? 1 : 0.92 + rnd() * 0.16;
    const f = Math.max(0.08, prog * jitter);
    const agoMs = i === 0 ? (lastSeenOffsetH || 1) * 3600 * 1000 : (i / (points - 1)) * span;
    out.push({
      t: new Date(NOW.getTime() - agoMs).toISOString(),
      views: Math.max(0, Math.round(current.views * f)),
      likes: Math.max(0, Math.round(current.likes * f)),
      replies: Math.max(0, Math.round(current.replies * f)),
      shares: Math.max(0, Math.round(current.shares * f)),
      bookmarks: Math.max(0, Math.round(current.bookmarks * f)),
    });
  }
  return out; // 时间升序
}

let _rid = 0;
function R(o) {
  _rid++;
  const hist = makeHistory(o.id || String(_rid), o.analytics, o.histPoints || 6, o.histSpan || 5, o.seenAgoH || 2);
  return Object.assign({ pk: _rid, history: hist }, o);
}

// ---------- 资源数据（内容基于项目真实抓取场景） ----------
const RESOURCES = [
  // ===== X / Twitter — GitHub_Daily =====
  R({
    id: "2076245197172924806", platform: "x", actor: "twitter_user_actor",
    author: { name: "GitHub Daily", handle: "@GitHub_Daily" },
    content: "又发现一款开源免费的语音转文字工具：Golos，可作为 Wispr Flow 开源平替。\n\n按住 Option 键说话，松开手文字就贴在光标处，支持微信、浏览器、代码编辑器等应用。\n\n整个工具就一个二进制可执行文件，没有界面也不用常驻服务，资源占用很小。",
    url: "https://x.com/GitHub_Daily/status/2076245197172924806",
    created: "2026-11-28T10:00:04Z", firstSeen: "2026-11-28T12:41:00Z",
    hashtags: ["开源", "语音识别"], media: 1,
    links: [{ u: "https://t.co/elKGXS5EQE", x: "github.com/basilysf1709/golos" }],
    analytics: { views: 18412, likes: 486, replies: 64, shares: 132, bookmarks: 541 },
    histPoints: 7, histSpan: 2.5, seenAgoH: 3,
    comments: [
      { author: "Kevin Wu", handle: "@kevbuilds", time: "2026-11-28T11:02:00Z", content: "试了下识别准确率不错，就是目前还不支持自定义热词表？", likes: 12 },
      { author: "老张", handle: "@zhangdev", time: "2026-11-28T12:20:00Z", content: "单二进制太爽了，直接扔到服务器上跑 Whisper 都省了", likes: 8 },
    ],
  }),
  R({
    id: "2076207473195954625", platform: "x", actor: "twitter_user_actor",
    author: { name: "GitHub Daily", handle: "@GitHub_Daily" },
    content: "求职前写简历想找个模板，很多点进去都是要充会员，或者藏着掖着不给你看完整版。\n\n推荐这个开源简历生成器：Résumé Forge，Markdown 写内容，一键导出 PDF，主题全是干净的排版，不会让 HR 看了皱眉。",
    url: "https://x.com/GitHub_Daily/status/2076207473195954625",
    created: "2026-11-28T06:30:11Z", firstSeen: "2026-11-28T12:42:00Z",
    hashtags: ["开源", "求职"], media: 2,
    links: [{ u: "https://t.co/aXk22lm", x: "github.com/sofar/resume-forge" }],
    analytics: { views: 12305, likes: 312, replies: 38, shares: 87, bookmarks: 429 },
    histPoints: 7, histSpan: 2.5, seenAgoH: 3,
  }),
  R({
    id: "2076177261305454896", platform: "x", actor: "twitter_user_actor",
    author: { name: "GitHub Daily", handle: "@GitHub_Daily" },
    content: "Docker 镜像加速再用一个月就真没了，是时候把自己的镜像同步一份到阿里云私有仓库了。\n\n写了个脚本，一条命令把常用的 40 个镜像全部拉下来重新打 tag 推送，有需要的自取。",
    url: "https://x.com/GitHub_Daily/status/2076177261305454896",
    created: "2026-11-27T14:12:40Z", firstSeen: "2026-11-27T20:05:00Z",
    hashtags: ["Docker", "DevOps"], media: 0,
    links: [{ u: "https://t.co/df8sK2l", x: "gist.github.com/github-daily/mirror-sync" }],
    analytics: { views: 22874, likes: 763, replies: 121, shares: 289, bookmarks: 1102 },
    histPoints: 8, histSpan: 3, seenAgoH: 5,
    comments: [
      { author: "Nate", handle: "@natex", time: "2026-11-27T15:44:00Z", content: "早就该这么干了，公共加速器说关就关，镜像本地化才是正解", likes: 31 },
      { author: "Momo", handle: "@momo_ops", time: "2026-11-27T18:03:00Z", content: "脚本里加上 skopeo 会更快，copy 直接走 registry-to-registry", likes: 15 },
    ],
  }),
  R({
    id: "2076154605181055057", platform: "x", actor: "twitter_user_actor",
    author: { name: "GitHub Daily", handle: "@GitHub_Daily" },
    content: "终端里的 AI 结对编程工具越来越卷了。这个叫 Codeman 的开源项目直接复用你已有的 Claude 订阅，不用再单独充 API，支持多会话并行，TUI 界面做得很干净。",
    url: "https://x.com/GitHub_Daily/status/2076154605181055057",
    created: "2026-11-27T04:55:02Z", firstSeen: "2026-11-27T10:12:00Z",
    hashtags: ["AI", "终端工具"], media: 1,
    links: [{ u: "https://t.co/c9k2Lm", x: "github.com/ampire-dev/codeman" }],
    analytics: { views: 15930, likes: 402, replies: 55, shares: 96, bookmarks: 388 },
    histPoints: 7, histSpan: 3, seenAgoH: 6,
  }),
  R({
    id: "2076119387123400213", platform: "x", actor: "twitter_user_actor",
    author: { name: "GitHub Daily", handle: "@GitHub_Daily" },
    content: "分享一个冷知识：PostgreSQL 的 pg_stat_statements 扩展打开之后，慢查询、执行计划、缓存命中率一目了然，很多人装了 pgAdmin 却不知道这个原生神器。",
    url: "https://x.com/GitHub_Daily/status/2076119387123400213",
    created: "2026-11-26T09:21:47Z", firstSeen: "2026-11-26T13:30:00Z",
    hashtags: ["PostgreSQL"], media: 0, links: [],
    analytics: { views: 9871, likes: 245, replies: 19, shares: 41, bookmarks: 302 },
    histPoints: 6, histSpan: 4, seenAgoH: 10,
  }),
  R({
    id: "2076052817400112937", platform: "x", actor: "twitter_user_actor",
    author: { name: "GitHub Daily", handle: "@GitHub_Daily" },
    content: "开源的自托管导航页最近很火，试了 dashy、homarr 和 flare，最后留下 flare：单个 YAML 配置，搜索栏直接聚合各个服务的搜索，内存占用不到 30M。",
    url: "https://x.com/GitHub_Daily/status/2076052817400112937",
    created: "2026-11-25T08:40:33Z", firstSeen: "2026-11-25T12:00:00Z",
    hashtags: ["自托管", "导航页"], media: 1, links: [],
    analytics: { views: 7420, likes: 158, replies: 27, shares: 33, bookmarks: 190 },
    histPoints: 6, histSpan: 5, seenAgoH: 12,
  }),
  R({
    id: "2075987300123841002", platform: "x", actor: "twitter_user_actor",
    author: { name: "GitHub Daily", handle: "@GitHub_Daily" },
    content: "做了一个监控 GitHub Trending 的 Telegram 机器人，每小时推送一次按语言过滤的榜单，支持关键词订阅提醒。跑了一周，比刷网页效率高多了，代码开源。",
    url: "https://x.com/GitHub_Daily/status/2075987300123841002",
    created: "2026-11-24T11:05:20Z", firstSeen: "2026-11-24T14:22:00Z",
    hashtags: ["GitHub", "Telegram Bot"], media: 0,
    links: [{ u: "https://t.co/xx1Lm", x: "github.com/someone/trending-bot" }],
    analytics: { views: 5312, likes: 97, replies: 14, shares: 22, bookmarks: 88 },
    histPoints: 5, histSpan: 6, seenAgoH: 20,
  }),
  R({
    id: "2075935657395147010", platform: "x", actor: "twitter_user_actor",
    author: { name: "GitHub Daily", handle: "@GitHub_Daily" },
    content: "视频号下载工具更新：支持批量解析、自动合并音视频流、保留最高画质。原理还是本地解密，不上传任何数据，代码一如既往开源。",
    url: "https://x.com/GitHub_Daily/status/2075935657395147010",
    created: "2026-11-23T13:18:09Z", firstSeen: "2026-11-23T16:40:00Z",
    hashtags: ["下载工具"], media: 0, links: [],
    analytics: { views: 6104, likes: 121, replies: 22, shares: 48, bookmarks: 154 },
    histPoints: 5, histSpan: 7, seenAgoH: 24,
  }),

  // ===== X / Twitter — 其他任务 =====
  R({
    id: "1994822103847129", platform: "x", actor: "twitter_user_actor",
    author: { name: "Navtoor", handle: "@heynavtoor" },
    content: "把博客从 Next.js 迁回了 Astro，构建时间从 4 分钟降到 40 秒。内容为主的项目真没必要上全栈框架，静态优先才是正道。",
    url: "https://x.com/heynavtoor/status/1994822103847129",
    created: "2026-11-27T02:10:00Z", firstSeen: "2026-11-27T09:30:00Z",
    hashtags: [], media: 0, links: [],
    analytics: { views: 2140, likes: 64, replies: 8, shares: 6, bookmarks: 21 },
    histPoints: 6, histSpan: 3, seenAgoH: 8,
  }),
  R({
    id: "1994775192034811", platform: "x", actor: "twitter_user_actor",
    author: { name: "Navtoor", handle: "@heynavtoor" },
    content: "年度最值订阅：GitHub Copilot 学生包 + Cursor 免费 Pro。整理了一篇如何合法白嫖整套 AI 开发环境的指南，评论区自取。",
    url: "https://x.com/heynavtoor/status/1994775192034811",
    created: "2026-11-25T17:44:00Z", firstSeen: "2026-11-26T08:15:00Z",
    hashtags: ["AI"], media: 0, links: [],
    analytics: { views: 3980, likes: 142, replies: 33, shares: 27, bookmarks: 118 },
    histPoints: 6, histSpan: 4, seenAgoH: 14,
  }),
  R({
    id: "1995201193847122", platform: "x", actor: "twitter_tweet_actor",
    author: { name: "Simon Willison", handle: "@simonw" },
    content: "TIL: you can pass a system prompt to sqlite-vec's embedding functions now. The whole local-RAG stack fits in a single file database.",
    url: "https://x.com/simonw/status/1995201193847122",
    created: "2026-11-28T19:02:00Z", firstSeen: "2026-11-28T21:10:00Z",
    hashtags: [], media: 0, links: [],
    analytics: { views: 8804, likes: 351, replies: 28, shares: 62, bookmarks: 277 },
    histPoints: 5, histSpan: 2, seenAgoH: 4,
    comments: [
      { author: "Dan", handle: "@danlocalai", time: "2026-11-28T20:15:00Z", content: "single-file RAG is such a underrated deployment pattern", likes: 9 },
    ],
  }),
  R({
    id: "1995100021193847", platform: "x", actor: "twitter_random_reading_actor",
    author: { name: "Shu Ding", handle: "@shuding_" },
    content: "visualization of sorting algorithms at 240fps makes the O(n²) ones feel genuinely painful to watch. weirdly good teaching tool.",
    url: "https://x.com/shuding_/status/1995100021193847",
    created: "2026-11-29T10:30:00Z", firstSeen: "2026-11-29T12:05:00Z",
    hashtags: [], media: 1, links: [],
    analytics: { views: 15230, likes: 628, replies: 44, shares: 71, bookmarks: 203 },
    histPoints: 4, histSpan: 1.5, seenAgoH: 3,
  }),

  // ===== Reddit — r/programming =====
  R({
    id: "1p2x8kl", platform: "reddit", actor: "reddit_community_actor",
    author: { name: "u/functional_fan", handle: "r/programming" },
    content: "SQLite is the most deployed database in history, and the code is some of the best C you'll ever read — a deep dive into why its test suite is 590x larger than the library itself.",
    url: "https://www.reddit.com/r/programming/comments/1p2x8kl/",
    created: "2026-11-29T08:12:00Z", firstSeen: "2026-11-29T10:40:00Z",
    hashtags: [], media: 0,
    links: [{ u: "https://www.sqlite.org/testing.html", x: "sqlite.org/testing.html" }],
    analytics: { views: 48210, likes: 2312, replies: 187, shares: 312, bookmarks: 0 },
    histPoints: 5, histSpan: 1.5, seenAgoH: 5,
    comments: [
      { author: "u/db_maintainer", time: "2026-11-29T09:01:00Z", content: "The branch test coverage alone is worth studying. every mutation is killed by design, not by luck.", likes: 84 },
      { author: "u/cthulhu_reads", time: "2026-11-29T11:22:00Z", content: "thats 590x?? I thought jemalloc had a crazy test ratio at 30x", likes: 41 },
    ],
  }),
  R({
    id: "1p1z9md", platform: "reddit", actor: "reddit_community_actor",
    author: { name: "u/asm_guy", handle: "r/programming" },
    content: "Why is nobody talking about how the new Zig 0.15 self-hosted compiler cut our CI build times by 60%? Benchmark details and repro inside.",
    url: "https://www.reddit.com/r/programming/comments/1p1z9md/",
    created: "2026-11-28T14:55:00Z", firstSeen: "2026-11-28T18:20:00Z",
    hashtags: [], media: 0, links: [],
    analytics: { views: 31870, likes: 1408, replies: 342, shares: 89, bookmarks: 0 },
    histPoints: 6, histSpan: 2, seenAgoH: 8,
  }),
  R({
    id: "1p0k42v", platform: "reddit", actor: "reddit_community_actor",
    author: { name: "u/legacy_hunter", handle: "r/programming" },
    content: "We deleted 40,000 lines of dead code last quarter and nothing broke. A post-mortem of how it accumulated over 12 years and the tooling we built to safely remove it.",
    url: "https://www.reddit.com/r/programming/comments/1p0k42v/",
    created: "2026-11-27T09:30:00Z", firstSeen: "2026-11-27T13:10:00Z",
    hashtags: [], media: 0, links: [],
    analytics: { views: 27440, likes: 1876, replies: 203, shares: 145, bookmarks: 0 },
    histPoints: 6, histSpan: 3, seenAgoH: 12,
    comments: [
      { author: "u/sunk_cost", time: "2026-11-27T10:11:00Z", content: "dead code is worse than dead features because someone WILL wire it back up eventually", likes: 156 },
    ],
  }),
  R({
    id: "1ozw88q", platform: "reddit", actor: "reddit_community_actor",
    author: { name: "u/cache_miss", handle: "r/programming" },
    content: "The US Copyright Office just released guidance on AI-generated code ownership. Spoiler: purely AI-generated functions may not be copyrightable at all.",
    url: "https://www.reddit.com/r/programming/comments/1ozw88q/",
    created: "2026-11-26T16:08:00Z", firstSeen: "2026-11-26T19:45:00Z",
    hashtags: [], media: 0, links: [],
    analytics: { views: 54930, likes: 2984, replies: 687, shares: 421, bookmarks: 0 },
    histPoints: 7, histSpan: 4, seenAgoH: 16,
  }),
  R({
    id: "1oyu33n", platform: "reddit", actor: "reddit_community_actor",
    author: { name: "u/vec_addict", handle: "r/programming" },
    content: "Postgres 19 beta: async I/O io_uring by default, and a 2.1x speedup on our analytical workloads. Testing methodology and configs shared.",
    url: "https://www.reddit.com/r/programming/comments/1oyu33n/",
    created: "2026-11-25T11:42:00Z", firstSeen: "2026-11-25T15:30:00Z",
    hashtags: [], media: 0, links: [],
    analytics: { views: 19850, likes: 934, replies: 128, shares: 67, bookmarks: 0 },
    histPoints: 6, histSpan: 5, seenAgoH: 20,
  }),
  R({
    id: "1oxs71c", platform: "reddit", actor: "reddit_community_actor",
    author: { name: "u/lambda_lifer", handle: "r/programming" },
    content: "After 8 years of Scala in production, we migrated our core services to Go. Honest writeup: what we gained, what we lost, and what we'd do differently.",
    url: "https://www.reddit.com/r/programming/comments/1oxs71c/",
    created: "2026-11-23T08:20:00Z", firstSeen: "2026-11-23T12:55:00Z",
    hashtags: [], media: 0, links: [],
    analytics: { views: 22110, likes: 1105, replies: 411, shares: 78, bookmarks: 0 },
    histPoints: 5, histSpan: 7, seenAgoH: 30,
  }),
  R({
    id: "1p3a02f", platform: "reddit", actor: "reddit_post_actor",
    author: { name: "u/infra_gremlin", handle: "r/ClaudeAI" },
    content: "I built a local-first pipeline that scrapes Hacker News with Playwright and stores everything in SQLite with full analytics history. Growth curves per post are way more interesting than point-in-time scores.",
    url: "https://www.reddit.com/r/ClaudeAI/comments/1p3a02f/",
    created: "2026-11-30T06:00:00Z", firstSeen: "2026-11-30T09:12:00Z",
    hashtags: [], media: 0, links: [],
    analytics: { views: 4210, likes: 189, replies: 47, shares: 12, bookmarks: 0 },
    histPoints: 4, histSpan: 1, seenAgoH: 2,
    comments: [
      { author: "u/schema_first", time: "2026-11-30T07:30:00Z", content: "point-in-time scores are a design smell, snapshots belong in a separate table", likes: 22 },
    ],
  }),

  // ===== Product Hunt =====
  R({
    id: "ph-89231", platform: "ph", actor: "product_hunt_actor",
    author: { name: "NotepadLM", handle: "notepadlm.app" },
    content: "NotepadLM — Turn your messy notes into a searchable knowledge base with AI. Import from Notion, Obsidian or plain markdown; ask questions across all your notes at once.",
    url: "https://www.producthunt.com/posts/notepadlm",
    created: "2026-11-30T00:00:00Z", firstSeen: "2026-11-30T08:20:00Z",
    hashtags: ["AI", "知识管理"], media: 1, links: [],
    analytics: { views: 9420, likes: 412, replies: 86, shares: 45, bookmarks: 0 },
    histPoints: 4, histSpan: 1, seenAgoH: 3,
  }),
  R({
    id: "ph-89188", platform: "ph", actor: "product_hunt_actor",
    author: { name: "Shuttle", handle: "shuttle.rs" },
    content: "Shuttle Atlas — Deploy full-stack Rust apps with a single command. Provisioning, databases, and TLS handled automatically; you just write code.",
    url: "https://www.producthunt.com/posts/shuttle-atlas",
    created: "2026-11-29T00:00:00Z", firstSeen: "2026-11-29T08:15:00Z",
    hashtags: ["Rust", "部署"], media: 1, links: [],
    analytics: { views: 6830, likes: 288, replies: 52, shares: 30, bookmarks: 0 },
    histPoints: 4, histSpan: 1.5, seenAgoH: 6,
  }),
  R({
    id: "ph-89140", platform: "ph", actor: "product_hunt_actor",
    author: { name: "Pencill", handle: "pencill.io" },
    content: "Pencill — A local-first whiteboard that feels like paper. Infinite canvas, hand-drawn aesthetic, real-time collaboration without an account.",
    url: "https://www.producthunt.com/posts/pencill",
    created: "2026-11-28T00:00:00Z", firstSeen: "2026-11-28T08:25:00Z",
    hashtags: ["白板", "协作"], media: 2, links: [],
    analytics: { views: 5210, likes: 204, replies: 38, shares: 22, bookmarks: 0 },
    histPoints: 5, histSpan: 2.5, seenAgoH: 10,
  }),
  R({
    id: "ph-89077", platform: "ph", actor: "product_hunt_actor",
    author: { name: "Cronly", handle: "cronly.dev" },
    content: "Cronly — Cron job monitoring for small teams. Get pinged when a scheduled task silently dies, with retry insights and a free tier that actually covers hobby projects.",
    url: "https://www.producthunt.com/posts/cronly",
    created: "2026-11-27T00:00:00Z", firstSeen: "2026-11-27T08:10:00Z",
    hashtags: ["监控", "DevOps"], media: 0, links: [],
    analytics: { views: 3980, likes: 156, replies: 29, shares: 14, bookmarks: 0 },
    histPoints: 5, histSpan: 3, seenAgoH: 14,
  }),
  R({
    id: "ph-89022", platform: "ph", actor: "product_hunt_actor",
    author: { name: "Fontpair AI", handle: "fontpair.ai" },
    content: "Fontpair AI — AI font pairing for real projects. Describe your product, get Google-Fonts-only pairings with live previews on your own copy.",
    url: "https://www.producthunt.com/posts/fontpair-ai",
    created: "2026-11-26T00:00:00Z", firstSeen: "2026-11-26T08:30:00Z",
    hashtags: ["设计"], media: 1, links: [],
    analytics: { views: 3140, likes: 118, replies: 21, shares: 9, bookmarks: 0 },
    histPoints: 5, histSpan: 4, seenAgoH: 18,
  }),
  R({
    id: "ph-88960", platform: "ph", actor: "product_hunt_actor",
    author: { name: "Tunnelcat", handle: "tunnelcat.sh" },
    content: "Tunnelcat — ngrok alternative you can self-host in 5 minutes. Single Go binary, WebSocket tunnels, wildcard subdomains, no rate limits.",
    url: "https://www.producthunt.com/posts/tunnelcat",
    created: "2026-11-24T00:00:00Z", firstSeen: "2026-11-24T08:12:00Z",
    hashtags: ["自托管", "网络"], media: 0, links: [],
    analytics: { views: 4730, likes: 231, replies: 44, shares: 38, bookmarks: 0 },
    histPoints: 5, histSpan: 6, seenAgoH: 26,
  }),

  // ===== Google Trends =====
  R({
    id: "gt-ai-agent-1130", platform: "gt", actor: "google_trends_actor",
    author: { name: "Google Trends", handle: "keyword: AI agent" },
    content: "关键词「AI agent」近 12 个月搜索热度持续上升，本周热度指数 92/100，美国、印度、中国为热度前三地区。相关上升查询：agentic workflow、multi-agent framework、AI agent builder。",
    url: "https://trends.google.com/trends/explore?q=AI%20agent",
    created: "2026-11-30T04:00:00Z", firstSeen: "2026-11-30T08:00:00Z",
    hashtags: ["AI agent"], media: 0, links: [],
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    trend: { score: 92, delta: +8 }, histPoints: 6, histSpan: 30, seenAgoH: 4,
  }),
  R({
    id: "gt-local-llm-1129", platform: "gt", actor: "google_trends_actor",
    author: { name: "Google Trends", handle: "keyword: local LLM" },
    content: "关键词「local LLM」本周热度 78/100，较上月 +14%。上升最快的相关查询是「ollama gpu requirements」和「local llm rag tutorial」。",
    url: "https://trends.google.com/trends/explore?q=local%20LLM",
    created: "2026-11-29T04:00:00Z", firstSeen: "2026-11-29T08:05:00Z",
    hashtags: ["LLM"], media: 0, links: [],
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    trend: { score: 78, delta: +14 }, histPoints: 6, histSpan: 30, seenAgoH: 6,
  }),
  R({
    id: "gt-rust-gui-1128", platform: "gt", actor: "google_trends_actor",
    author: { name: "Google Trends", handle: "keyword: rust gui" },
    content: "关键词「rust gui」热度 54/100，环比 +6%。值得关注：Dioxus 和 Slint 的搜索量首次超过 Tauri 的讨论热度。",
    url: "https://trends.google.com/trends/explore?q=rust%20gui",
    created: "2026-11-28T04:00:00Z", firstSeen: "2026-11-28T08:02:00Z",
    hashtags: ["Rust"], media: 0, links: [],
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    trend: { score: 54, delta: +6 }, histPoints: 6, histSpan: 30, seenAgoH: 8,
  }),
  R({
    id: "gt-web-scraping-1126", platform: "gt", actor: "google_trends_actor",
    author: { name: "Google Trends", handle: "keyword: web scraping" },
    content: "关键词「web scraping」热度 63/100，环比 -3%，热度回落但仍高于去年同期 22%。地区热度第一为印度，第二为美国。",
    url: "https://trends.google.com/trends/explore?q=web%20scraping",
    created: "2026-11-26T04:00:00Z", firstSeen: "2026-11-26T08:10:00Z",
    hashtags: ["爬虫"], media: 0, links: [],
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    trend: { score: 63, delta: -3 }, histPoints: 6, histSpan: 30, seenAgoH: 20,
  }),
  R({
    id: "gt-sqlite-1124", platform: "gt", actor: "google_trends_actor",
    author: { name: "Google Trends", handle: "keyword: sqlite" },
    content: "关键词「sqlite」热度 71/100，环比 +9%。值得注意的是「sqlite vector search」作为新兴查询首次进入上升榜，与本地 RAG 热潮相关。",
    url: "https://trends.google.com/trends/explore?q=sqlite",
    created: "2026-11-24T04:00:00Z", firstSeen: "2026-11-24T08:00:00Z",
    hashtags: ["SQLite"], media: 0, links: [],
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    trend: { score: 71, delta: +9 }, histPoints: 6, histSpan: 30, seenAgoH: 28,
  }),

  // ===== Google Suggest =====
  R({
    id: "gs-py-async-1130", platform: "gs", actor: "google_suggest_actor",
    author: { name: "Google Suggest", handle: "seed: python async" },
    content: "种子词「python async」扩展出 42 个长尾关键词。高价值新增：python async for loop（12,100 月搜索）、python async vs threading（8,400）、python async await tutorial（6,600）。疑问类：does python async run in parallel？",
    url: "https://www.google.com/complete?q=python+async",
    created: "2026-11-30T07:00:00Z", firstSeen: "2026-11-30T09:00:00Z",
    hashtags: ["python"], media: 0, links: [],
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    suggest: { count: 42, newCount: 18 }, histPoints: 5, histSpan: 14, seenAgoH: 2,
  }),
  R({
    id: "gs-vec-db-1129", platform: "gs", actor: "google_suggest_actor",
    author: { name: "Google Suggest", handle: "seed: vector database" },
    content: "种子词「vector database」扩展 38 个关键词，其中「vector database vs sqlite」搜索量本周首次进入榜单，值得关注本地向量检索的上升趋势。",
    url: "https://www.google.com/complete?q=vector+database",
    created: "2026-11-29T07:00:00Z", firstSeen: "2026-11-29T09:05:00Z",
    hashtags: ["向量数据库"], media: 0, links: [],
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    suggest: { count: 38, newCount: 9 }, histPoints: 5, histSpan: 14, seenAgoH: 4,
  }),
  R({
    id: "gs-playwright-1128", platform: "gs", actor: "google_suggest_actor",
    author: { name: "Google Suggest", handle: "seed: playwright" },
    content: "种子词「playwright」扩展 55 个关键词。疑问类占比 34%：how to scroll in playwright、playwright vs selenium speed、playwright wait for element。商业意图词 6 个。",
    url: "https://www.google.com/complete?q=playwright",
    created: "2026-11-28T07:00:00Z", firstSeen: "2026-11-28T09:02:00Z",
    hashtags: ["playwright"], media: 0, links: [],
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    suggest: { count: 55, newCount: 21 }, histPoints: 5, histSpan: 14, seenAgoH: 8,
  }),
  R({
    id: "gs-mcp-1127", platform: "gs", actor: "google_suggest_actor",
    author: { name: "Google Suggest", handle: "seed: mcp server" },
    content: "种子词「mcp server」扩展 47 个关键词，环比新增 15 个。「mcp server list」月搜索量破 3 万，工具目录类站点机会明显。",
    url: "https://www.google.com/complete?q=mcp+server",
    created: "2026-11-27T07:00:00Z", firstSeen: "2026-11-27T09:08:00Z",
    hashtags: ["MCP"], media: 0, links: [],
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    suggest: { count: 47, newCount: 15 }, histPoints: 5, histSpan: 14, seenAgoH: 12,
  }),
  R({
    id: "gs-selfhost-1125", platform: "gs", actor: "google_suggest_actor",
    author: { name: "Google Suggest", handle: "seed: self hosted" },
    content: "种子词「self hosted」扩展 61 个关键词，字母表扩展命中 a/e/k 三组。高商业意图：「self hosted crm free」（5,400）、「self hosted k8s dashboard」（2,900）。",
    url: "https://www.google.com/complete?q=self+hosted",
    created: "2026-11-25T07:00:00Z", firstSeen: "2026-11-25T09:10:00Z",
    hashtags: ["自托管"], media: 0, links: [],
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    suggest: { count: 61, newCount: 24 }, histPoints: 5, histSpan: 14, seenAgoH: 22,
  }),

  // ===== Google 搜索 =====
  R({
    id: "gsrch-async-1130", platform: "gsearch", actor: "google_search_actor",
    author: { name: "Google 搜索", handle: "query: python async await" },
    content: "Python async/await 入门 — Real Python",
    description: "系统讲解 asyncio 事件循环、协程与 Task 的区别，附 12 个可运行示例，是目前最完整的 async 教程之一。",
    url: "https://realpython.com/asyncio-python-async-await/",
    created: "2026-11-30T06:30:00Z", firstSeen: "2026-11-30T08:40:00Z",
    hashtags: [], media: 0, links: [], rank: 1,
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    histPoints: 3, histSpan: 7, seenAgoH: 3,
  }),
  R({
    id: "gsrch-async-1130-2", platform: "gsearch", actor: "google_search_actor",
    author: { name: "Google 搜索", handle: "query: python async await" },
    content: "AsyncIO in Python — 官方文档中文译读",
    description: "对 asyncio 官方文档的逐段解读，重点标注了 await 语义和 Task 取消行为中容易踩坑的部分。",
    url: "https://docs.python.org/3/library/asyncio.html",
    created: "2026-11-30T06:30:00Z", firstSeen: "2026-11-30T08:40:00Z",
    hashtags: [], media: 0, links: [], rank: 2,
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    histPoints: 3, histSpan: 7, seenAgoH: 3,
  }),
  R({
    id: "gsrch-async-1129", platform: "gsearch", actor: "google_search_actor",
    author: { name: "Google 搜索", handle: "query: asyncio vs threading" },
    content: "When to use async, threading or multiprocessing in Python",
    description: "用 CPU/IO 密集矩阵给出选择建议：IO 密集选 asyncio，CPU 密集选 multiprocessing，混合场景给出组合方案。",
    url: "https://stackoverflow.com/questions/asyncio-vs-threading",
    created: "2026-11-29T06:30:00Z", firstSeen: "2026-11-29T08:45:00Z",
    hashtags: [], media: 0, links: [], rank: 1,
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    histPoints: 3, histSpan: 7, seenAgoH: 6,
  }),
  R({
    id: "gsrch-async-1128", platform: "gsearch", actor: "google_search_actor",
    author: { name: "Google 搜索", handle: "query: asyncio vs threading" },
    content: "Python Concurrency: The Complete Guide",
    description: "对比 GIL 限制下三种并发模型的性能差异，基准测试显示 asyncio 在 10k 并发连接下内存占用最低。",
    url: "https://superfastpython.com/python-concurrency-guide/",
    created: "2026-11-28T06:30:00Z", firstSeen: "2026-11-28T08:50:00Z",
    hashtags: [], media: 0, links: [], rank: 3,
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    histPoints: 3, histSpan: 7, seenAgoH: 10,
  }),

  // ===== Bing 搜索 =====
  R({
    id: "bing-playwright-1130", platform: "bing", actor: "bing_search_actor",
    author: { name: "Bing 搜索", handle: "query: playwright scroll extraction" },
    content: "Playwright 自动滚动采集完整指南",
    description: "演示 scroll_into_view 与 wheel 事件两种滚动方式对懒加载页面抓取完整率的影响，附完整代码仓库。",
    url: "https://playwright.dev/docs/scrolling",
    created: "2026-11-30T05:00:00Z", firstSeen: "2026-11-30T07:20:00Z",
    hashtags: [], media: 0, links: [], rank: 1,
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    histPoints: 3, histSpan: 7, seenAgoH: 4,
  }),
  R({
    id: "bing-playwright-1129", platform: "bing", actor: "bing_search_actor",
    author: { name: "Bing 搜索", handle: "query: playwright scroll extraction" },
    content: "使用 Playwright 抓取无限滚动页面的实战笔记",
    description: "对比 scroll_times 与 max 双阈值停止策略，实测 20 次滚动可覆盖 95% 的列表内容。",
    url: "https://dev.to/playwright-infinite-scroll",
    created: "2026-11-29T05:00:00Z", firstSeen: "2026-11-29T07:25:00Z",
    hashtags: [], media: 0, links: [], rank: 2,
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    histPoints: 3, histSpan: 7, seenAgoH: 8,
  }),
  R({
    id: "bing-sqlite-1128", platform: "bing", actor: "bing_search_actor",
    author: { name: "Bing 搜索", handle: "query: sqlite wal concurrent writes" },
    content: "SQLite WAL 模式并发写入完全解读",
    description: "解释 WAL 模式下读写并发原理、busy_timeout 调优，以及为什么多写者场景应该排队而不是重试。",
    url: "https://www.sqlite.org/wal.html",
    created: "2026-11-28T05:00:00Z", firstSeen: "2026-11-28T07:30:00Z",
    hashtags: [], media: 0, links: [], rank: 1,
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    histPoints: 3, histSpan: 7, seenAgoH: 12,
  }),
  R({
    id: "bing-sqlite-1127", platform: "bing", actor: "bing_search_actor",
    author: { name: "Bing 搜索", handle: "query: sqlite wal concurrent writes" },
    content: "SQLite concurrent access patterns compared",
    description: "四种连接管理模式的基准对比：共享连接、连接池、每线程连接与 WAL 模式的组合取舍。",
    url: "https://kb.sqlite.concurrent-patterns",
    created: "2026-11-27T05:00:00Z", firstSeen: "2026-11-27T07:35:00Z",
    hashtags: [], media: 0, links: [], rank: 2,
    analytics: { views: 0, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
    histPoints: 3, histSpan: 7, seenAgoH: 16,
  }),
];

// Google Trends 资源的历史 = 热度指数历史（而非互动数据）
RESOURCES.forEach(r => {
  if (r.platform === "gt" && r.trend) {
    r.history = makeHistory(r.id + ":score", { views: r.trend.score, likes: 0, replies: 0, shares: 0, bookmarks: 0 },
      r.histPoints, r.histSpan, r.seenAgoH);
  }
});

// ---------- action 执行历史（action_runs 表：session_id + actor + action + 存储统计） ----------
const ACTION_RUNS = [
  { id: 8,  actor: "google_suggest_actor",   platform: "gs",   session: "sess_d44a0b17", action: "expand_keywords",    started: "2026-11-30T09:00:00Z", dur: 4,  total: 61, added: 24, skipped: 37, status: "success" },
  { id: 7,  actor: "product_hunt_actor",     platform: "ph",   session: "sess_51c8e0a2", action: "extract",            started: "2026-11-30T08:20:00Z", dur: 12, total: 20, added: 6,  skipped: 14, status: "success" },
  { id: 6,  actor: "bing_search_actor",      platform: "bing", session: "sess_9b1f773c", action: "scroll_and_extract", started: "2026-11-30T07:20:00Z", dur: 38, total: 25, added: 2,  skipped: 23, status: "success" },
  { id: 5,  actor: "google_search_actor",    platform: "gsrch",session: "sess_2ea6d5b8", action: "scroll_and_extract", started: "2026-11-30T06:30:00Z", dur: 41, total: 50, added: 4,  skipped: 46, status: "success" },
  { id: 4,  actor: "reddit_post_actor",      platform: "reddit",session: "sess_c3f0914d", action: "visit",             started: "2026-11-30T09:12:00Z", dur: 15, total: 1,  added: 1,  skipped: 0,  status: "success" },
  { id: 3,  actor: "twitter_trending_actor", platform: "x",    session: "sess_e7a2b4f1", action: "scroll_and_extract", started: "2026-11-29T21:10:00Z", dur: 22, total: 50, added: 0,  skipped: 50, status: "success" },
  { id: 2,  actor: "twitter_user_actor",     platform: "x",    session: "sess_7f3a9c2e", action: "fetch_tweets",       started: "2026-11-30T15:03:00Z", dur: 12, total: 42, added: 8,  skipped: 34, status: "success" },
  { id: 1,  actor: "bing_search_actor",      platform: "bing", session: "sess_40d8a6e9", action: "scroll_and_extract", started: "2026-11-27T18:02:00Z", dur: 60, total: 0,  added: 0,  skipped: 0,  status: "error", error: "浏览器连接超时 (192.168.2.119:9222)" },
  { id: 9,  actor: "reddit_community_actor", platform: "reddit",session: "sess_6f5c2d30", action: "scroll_and_extract", started: "2026-11-26T13:10:00Z", dur: 52, total: 20, added: 6,  skipped: 14, status: "success" },
  { id: 10, actor: "twitter_user_actor",     platform: "x",    session: "sess_7f3a9c2e", action: "scroll_and_extract", started: "2026-11-30T15:06:00Z", dur: 88, total: 30, added: 2,  skipped: 28, status: "success" },
  { id: 11, actor: "google_trends_actor",    platform: "gt",   session: "sess_1a9f4c85", action: "search_trends",      started: "2026-11-24T08:05:00Z", dur: 31, total: 5,  added: 5,  skipped: 0,  status: "success" },
  { id: 12, actor: "twitter_user_actor",     platform: "x",    session: "sess_7c1d82f6", action: "scroll_and_extract", started: "2026-11-21T12:30:00Z", dur: 102, total: 38, added: 4, skipped: 34, status: "success" },
  { id: 13, actor: "google_suggest_actor",   platform: "gs",   session: "sess_4f02a3d9", action: "get_suggestions",    started: "2026-11-30T15:14:30Z", dur: 5,  total: 61, added: 19, skipped: 42, status: "success" },
];

// ---------- 派生数据 ----------
// 1) 把一部分资源的内容发布时间铺开到月中（让趋势图分布接近真实）
const CREATED_OVERRIDES = {
  "2076052817400112937": { created: "2026-11-18T08:40:33Z" },
  "2075987300123841002": { created: "2026-11-12T11:05:20Z" },
  "2075935657395147010": { created: "2026-11-06T13:18:09Z" },
  "1994775192034811":    { created: "2026-11-15T17:44:00Z" },
  "1oyu33n":   { created: "2026-11-17T11:42:00Z" },
  "1oxs71c":   { created: "2026-11-10T08:20:00Z" },
  "1ozw88q":   { created: "2026-11-13T16:08:00Z" },
  "ph-89022":  { created: "2026-11-18T00:00:00Z" },
  "ph-88960":  { created: "2026-11-11T00:00:00Z" },
  "gt-rust-gui-1128":      { id: "gt-rust-gui-1121", created: "2026-11-21T04:00:00Z" },
  "gt-web-scraping-1126":  { id: "gt-web-scraping-1113", created: "2026-11-13T04:00:00Z" },
  "gt-sqlite-1124":        { id: "gt-sqlite-1104", created: "2026-11-04T04:00:00Z" },
  "gs-playwright-1128":    { id: "gs-playwright-1119", created: "2026-11-19T07:00:00Z" },
  "gs-mcp-1127":           { id: "gs-mcp-1113", created: "2026-11-13T07:00:00Z" },
  "gs-selfhost-1125":      { id: "gs-selfhost-1106", created: "2026-11-06T07:00:00Z" },
  "gsrch-async-1129":      { id: "gsrch-async-1121", created: "2026-11-21T06:30:00Z" },
  "gsrch-async-1128":      { id: "gsrch-async-1114", created: "2026-11-14T06:30:00Z" },
  "bing-playwright-1129":  { id: "bing-playwright-1120", created: "2026-11-20T05:00:00Z" },
  "bing-sqlite-1128":      { id: "bing-sqlite-1112", created: "2026-11-12T05:00:00Z" },
  "bing-sqlite-1127":      { id: "bing-sqlite-1105", created: "2026-11-05T05:00:00Z" },
};
RESOURCES.forEach(r => {
  const o = CREATED_OVERRIDES[r.id];
  if (o) Object.assign(r, o);
});

// 2) 入库时间（firstSeen）铺开到近 30 天，不早于内容发布时间
const SEEN_DAY_OFFSETS = [0,1,1,2,3,3,4,5,6,7,7,8,9,10,10,11,12,13,14,14,15,16,17,18,18,19,20,21,22,23,24,25,26,27,28,29,2,5,9,13,17,21,26];
RESOURCES.forEach((r, i) => {
  const off = SEEN_DAY_OFFSETS[i % SEEN_DAY_OFFSETS.length];
  const floor = new Date(r.created).getTime() + 1800000;
  const target = NOW.getTime() - off * 86400000 - ((i * 37) % 11) * 3600000;
  r.firstSeen = new Date(Math.max(floor, target)).toISOString();
});

function daysAgoIso(n, hour) {
  const d = new Date(NOW.getTime() - n * 86400000);
  d.setUTCHours(hour || 8, 0, 0, 0);
  return d.toISOString();
}

// 近 30 天每日入库量（按 firstSeen 统计，分平台）
function buildDailySeries(resources, days) {
  const dates = [];
  for (let i = days - 1; i >= 0; i--) {
    const d = new Date(NOW.getTime() - i * 86400000);
    dates.push(d.toISOString().slice(0, 10));
  }
  const byPlatform = {};
  PLATFORMS.forEach(p => { byPlatform[p.id] = dates.map(() => 0); });
  const dateIdx = Object.fromEntries(dates.map((d, i) => [d, i]));
  resources.forEach(r => {
    const key = (r.firstSeen || "").slice(0, 10);
    if (key in dateIdx && byPlatform[r.platform]) byPlatform[r.platform][dateIdx[key]]++;
  });
  const total = dates.map((_, i) => PLATFORMS.reduce((s, p) => s + byPlatform[p.id][i], 0));
  return { dates, byPlatform, total };
}

// KPI 统计（全部由数据实时计算）
function computeStats(resources) {
  const weekAgo = NOW.getTime() - 7 * 86400000;
  const twoWeekAgo = NOW.getTime() - 14 * 86400000;
  const thisWeek = resources.filter(r => new Date(r.firstSeen).getTime() >= weekAgo).length;
  const lastWeek = resources.filter(r => {
    const t = new Date(r.firstSeen).getTime();
    return t >= twoWeekAgo && t < weekAgo;
  }).length;
  const likes = resources.reduce((s, r) => s + (r.analytics.likes || 0), 0);
  const views = resources.reduce((s, r) => s + (r.analytics.views || 0), 0);
  const weekDelta = lastWeek === 0 ? null : Math.round(((thisWeek - lastWeek) / lastWeek) * 1000) / 10;
  return { total: resources.length, thisWeek, lastWeek, weekDelta, likes, views };
}

// ---------- 格式化 ----------
function fmtNum(n) {
  if (n == null) return "—";
  if (n >= 10000) return (n / 1000).toFixed(1).replace(/\.0$/, "") + "k";
  if (n >= 1000) return n.toLocaleString("en-US");
  return String(n);
}
function fmtPct(p) {
  if (p == null) return "持平";
  return (p > 0 ? "+" : "") + p + "%";
}
function relTime(iso) {
  const t = new Date(iso).getTime();
  const diff = NOW.getTime() - t;
  const m = Math.floor(diff / 60000);
  if (m < 1) return "刚刚";
  if (m < 60) return m + " 分钟前";
  const h = Math.floor(m / 60);
  if (h < 24) return h + " 小时前";
  const d = Math.floor(h / 24);
  if (d < 7) return d + " 天前";
  const dt = new Date(iso);
  return (dt.getUTCMonth() + 1) + " 月 " + dt.getUTCDate() + " 日";
}
function fmtDate(iso) {
  const dt = new Date(iso);
  const y = dt.getUTCFullYear();
  const m = dt.getUTCMonth() + 1;
  const d = dt.getUTCDate();
  return y === NOW.getUTCFullYear() ? `${m} 月 ${d} 日` : `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}
function fmtDateShort(iso) {
  const dt = new Date(iso);
  return (dt.getUTCMonth() + 1) + "/" + dt.getUTCDate();
}
function fmtDur(sec) {
  if (sec < 60) return sec + " 秒";
  return Math.floor(sec / 60) + " 分 " + (sec % 60) + " 秒";
}

Object.assign(window, {
  NOW, PLATFORMS, PLATFORM_MAP, RESOURCES, ACTION_RUNS,
  PROFILES, ACTORS, ACTOR_MAP, SESSIONS,
  buildDailySeries, computeStats,
  fmtNum, fmtPct, relTime, fmtDate, fmtDateShort, fmtDur,
});
