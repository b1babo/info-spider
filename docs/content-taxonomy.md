# 内容类型与 Actor 输入输出（Content Taxonomy）

> 本文如实记录**当前实现**（2026-12-02 schema 定稿实施后）。
> 结构设计依据（关系模型、列定义、id 约定）见 [schema-design.md](schema-design.md)；
> 本文回答"每种内容是什么、谁产出它、输入输出是什么"。

## 一、resource_type 总目录（13 种）

所有资源同一张 `resources` 表、同一套 6 指标 `Analytics`。类型只描述"我是什么"；
与谁产生我、我产出谁无关——那由 `output_ids` / `comment_ids` 两个数组承载。

| type | 显示名 | 大类 | 产出方 | id 形态 | 指标语义特例 |
|---|---|---|---|---|---|
| `keyword` | 关键词 | 关键词类 | google_suggest、google/bing search（相关搜索+查询词建档）、google_trends（输入建档+相关查询词）、hackernews.search（查询词建档）、arxiv（检索词建档） | `kw_<hash(词)>`（跨平台统一） | 全 0；看产出数 |
| `hot_topic` | 热搜话题 | 关键词类 | twitter_trending | 空（靠 URL 去重） | reply_count = 相关推文数 |
| `keyword_trend` | 关键词趋势 | 关键词类 | google_trends ×3 action | `gt_<词>_<range>_<geo>` | like=峰值热度、view=均值热度；conditions 记 time_range/geo |
| `tweet` | 推文 | 内容类 | twitter_user、tweet（含回复）、random_reading | tweet rest_id | 正常 |
| `article` | 长文 | 内容类 | twitter_article、twitter_user.fetch_articles、tweet（自动判断）、random_reading、rss（订阅条目）、arxiv（论文） | tweet rest_id（tweet→article 可升级）/ guid·link（rss）/ arXiv id（arxiv） | 正常（rss 条目指标全 0；arxiv rank=结果排位） |
| `post` | 帖子 | 内容类 | reddit ×2、hackernews（story） | reddit 帖子 id / HN objectID | HN：like=points、reply=评论数 |
| `product` | 产品 | 内容类 | product_hunt | PH 产品 id | like=votes、reply=评论数 |
| `comment` | 评论 | 内容类 | reddit ×2、product_hunt（嵌套展开）、hackernews.fetch_item（评论树） | 平台评论 id | like=赞；**不写 analytics_history 快照** |
| `search_result` | 搜索结果 | 搜索/抽取类 | google + bing（统一） | `<hash(url)>` | 其余全 0；`rank` = SERP 排名 |
| `people_also_ask` | 相关问题 | 搜索/抽取类 | google_search 独有（bing 的相关问题区块解析为 keyword 相关搜索；bing 的 PAA 手风琴 stub 未实现，且该区块在当前环境加载失败） | `gs_paa_<hash>` | 其余全 0；`rank` = 排名 |
| `shopping_result` | 购物建议 | 搜索/抽取类 | google_search 独有 | `gs_rp_<hash>` | 其余全 0；`rank` = 排名 |
| `page` | 页面 | 搜索/抽取类 | web_page_actor、rss（订阅源本身建档为父） | `pg_<md5(url)[:12]>` | 全 0 |
| `page_section` | 页面章节 | 搜索/抽取类 | 同上 | `pg_<base>_<rank>` | 其余全 0；`rank` = 章节序号；挂在 page 的 output_ids |

## 二、两种关系（全部在 resource 行上）

| 关系 | 字段 | 内容 |
|---|---|---|
| ① 输入→输出 | `output_ids`（JSON pk 数组） | 种子词→建议词；查询词→搜索结果/相关词/PAA/购物建议；page→章节；评论→楼中楼；趋势词→keyword_trend+相关查询词 |
| ② 资源→对话类子节点 | `comment_ids`（JSON pk 数组） | post→评论树、product→评论、主推文→回复推文（评论/回复本身也是行；reddit 楼中楼树形靠评论自身 output_ids；X 回复行仍是 tweet 类型，`save_resources(relation="comment")` 显式声明对话关系） |

- **词谱系跨平台串联**：`keyword_id(词)` = `kw_<md5(词)[:16]>`，suggest 建议词、google/bing 的查询词与相关搜索词、trends 输入词、hackernews 搜索词、arxiv 检索词命中同一行。例：suggest 先建「claude code」，随后 google_search 用它作查询词 → 同一行 capture_count+1，其 output_ids 同时挂建议词和搜索结果；arxiv 用同一词搜文献 → 论文也挂进同一词条下。
- **输入不建档**的情形：用户主页、版块页、榜单页（输入只是导航地址，作者/来源信息在行的 author/hashtags/URL 里）；此时产出的父数组为空。
- 反向查询（谁产出我）：`json_each(output_ids)` 扫描；详情页"谱系"区块即此。

## 三、conditions（生我时的搜索条件）

| 场景 | conditions |
|---|---|
| keyword_trend | `time_range`、`geo` |
| keyword（suggest 产出） | `language`、`expand`（alphabet/questions/modifiers） |
| 其余 | 空（查询词在父；rank 是 analytics 指标，不进 conditions） |

## 四、各 Actor 输入输出明细

约定：**输入建档** = run/action 的输入若是"内容"（词/页面/主推文）则建为父资源；**产出** = 落库 Resource（进父的 output_ids）。run 参数一律语义化（query/username/subreddit/tweet_url 等），入口 URL 由 actor 固定构建不对外暴露——`url` 键仅 web_page_actor 与 rss_actor（目标即任意 URL）。

### 1. google_suggest_actor `[api]` — 关键词挖掘

| action | 输入建档 | 产出 | conditions |
|---|---|---|---|
| `get_suggestions` | ✅ keyword（种子词） | keyword ×~10 | language |
| `expand_keywords` | ✅ keyword | keyword ×~几十 | language + expand 模式 |
| `batch_expand` | ✅ keyword ×多个（各指各父） | keyword × Σ每种子 | 同上 |

keyword 字段：`content`=词本身；`resource_url`=google.com/search?q=<词>；`author_name`="Google Suggest API"。~~hashtags 记 seed:xxx~~ 已废除——血缘在父资源的 output_ids。

### 2/3. google_search_actor 与 bing_search_actor `[browser]` — SERP

run 时必填 query（入口 URL 由 actor 固定构建，不对外暴露；引擎区分靠 platform）。

| action | 输入建档 | 产出 |
|---|---|---|
| `scroll_and_extract` | ✅ keyword（查询词） | search_result + keyword（相关搜索）+ people_also_ask +（google）shopping_result（购物包按出口地区出现与否） |

### 4. google_trends_actor `[browser]` — 趋势

| action | 输入建档 | 产出 | conditions |
|---|---|---|---|
| `search_trends` | ✅ keyword | keyword_trend ×1 + 相关查询词 keyword ×N | time_range、geo |
| `compare_keywords` | ✅ keyword ×多个（多父） | keyword_trend ×1（合并报告）+ 相关查询词 | 同上 |
| `regional_interest` | ✅ keyword | 同上（+地区 CSV 落盘 data/sessions/{sid}/） | 同上 |

相关查询词不再塞 hashtags——建档为 keyword 进输入词的 output_ids。

### 5. twitter_trending_actor `[browser]` — X 热门话题（固定入口 x.com/explore/trending，零参数）

| action | 输入建档 | 产出 |
|---|---|---|
| `scroll_and_extract` | ❌ 榜单页不建档 | hot_topic ×N（reply_count=相关推文数） |
| `intercept_response` | — | 开关，无产出 |

### 6. twitter_user_actor `[browser]` — 用户主页（run 必填 username → x.com/<username>）

| action | 输入建档 | 产出 |
|---|---|---|
| `fetch_tweets` | — | 仅导航 /with_replies，无产出 |
| `scroll_and_extract` | ❌ 主页不建档 | tweet ×N（引用/转推/线程来源记在 resource_links，type=quoted_tweet 等；fetch_body=true 时长文另存 article） |
| `fetch_articles` | ❌ | article ×N |
| `intercept_response` | — | 开关 |

### 7/8. twitter_article_actor / twitter_random_reading_actor `[browser]`（article run 必填 username；random_reading 固定入口 x.com/home 零参数）

| action | 输入建档 | 产出 |
|---|---|---|
| article.`scroll_and_extract` | ❌ | article ×N |
| random_reading.`scroll_and_extract` | ❌ | tweet + article 混合流 ×N |

### 9. twitter_tweet_actor `[browser]` — 单条推文（run 必填 tweet_url → init 即导航，visit 可零参数）

| action | 输入建档 | 产出 |
|---|---|---|
| `visit` | ✅ 主推文（tweet/article） | 回复 tweet ×N（`extract_replies` 默认开启；TweetDetail 拦截 + reply_to 链式过滤——只收 reply_to 指向主推文或已收回复的推文（楼中楼），"发现更多"推荐模块与推广注入排除；回复声明对话关系挂主推文 comment_ids（关系②，行仍是 tweet 类型）且带 reply_to 溯源链接；action 返回值只带前 5 条预览） |

### 10/11. reddit_community_actor 与 reddit_post_actor `[browser]`（community run 必填 subreddit；post run 必填 post_url，visit 可零参数）

| action | 输入建档 | 产出 | 评论 |
|---|---|---|---|
| community.`scroll_and_extract` | ❌ 版块不建档 | post ×N（hashtags=Flair） | comment ×N 进 comment_ids；楼中楼走评论自身 output_ids |
| post.`visit` | ❌ | post ×1 | 同上 |

### 12. product_hunt_actor `[api]` — 产品榜

| action | 输入建档 | 产出 | 评论 |
|---|---|---|---|
| `extract` | ❌ topic 过滤不建档 | product ×N（hashtags=topics） | comment ×N 进 comment_ids |

### 13. web_page_actor `[browser]` — 通用页面抽取

任意 URL 的正文抽取（从 google/bing 搜索 actor 迁出——搜索 actor 只产搜索结果，
页面抽取独立成 actor，入口 url 必填）。platform=`web`（与站点无关）。

| action | 输入建档 | 产出 |
|---|---|---|
| `extract` | ✅ page（输入即内容：url 指向的页面建档为 page） | page_section ×N |

### 14. hackernews_actor `[api]` — Hacker News（Algolia 免key）

platform=`hacker_news`；story → `post`（like=points、reply=评论数）；HN item id 全局唯一（story 与 comment 共用 id 空间）直接作平台 id。

| action | 输入建档 | 产出 | 评论 |
|---|---|---|---|
| `front_page` | ❌ 榜单不建档 | post ×N（rank=0） | — |
| `search` | ✅ keyword（查询词） | post ×N（rank=结果排位） | — |
| `fetch_item` | ❌ 目标帖不重建档 | post ×1（story 本身 UPSERT） | comment ×N 进 comment_ids；楼中楼递归走评论自身 output_ids |

### 15. rss_actor `[api]` — RSS/Atom 订阅源（url 必填，同 web_page_actor 类）

标准库双格式解析（RSS 2.0 含 dc:creator/content:encoded + Atom），不引第三方。源与条目 platform=`web`。

| action | 输入建档 | 产出 |
|---|---|---|
| `fetch` | ✅ page（订阅源本身，id=`pg_<md5(url)[:12]>` 与 web_page_actor 同规则 → 同一 feed 重复抓取命中同一行） | article ×N（id=guid/link；hashtags=分类；指标全 0——feed 不带互动数据） |

### 16. arxiv_actor `[api]` — arXiv 论文检索（export.arxiv.org 官方 API 免key）

run 必填 query（检索词；cs.AI 等分类名自动转 `cat:` 限定）。platform=`arxiv`；论文 id 去版本号（v1→v2 重复抓取命中同一行）。

| action | 输入建档 | 产出 | conditions |
|---|---|---|---|
| `search` | ✅ keyword（检索词，`kw_<hash>` 与 suggest/search/trends 同词同行） | article ×N（rank=结果排位；hashtags=arXiv 分类；author_display_name=作者列表） | query、sort、start |

## 五、UI 呈现约定（已实现）

- **typeMeta 查表**（`web-ui/src/lib/resourceTypes.ts`）：每类型的显示名/大类/指标子集——hot_topic 的 reply 列显示"相关推文"，keyword_trend 显示"峰值/均值热度"，comment 显示"赞"，搜索系显示"排名"（rank 指标），page_section 显示"章节序号"，全 0 类型隐藏指标区；详情页增长历史表按同一指标子集动态渲染列
- **资源库**：平台 × 类型双维筛选 chips；行卡片对词类资源优先显示"产出 n / 评论 n"
- **详情页谱系区块**：父资源（json_each 反查一跳）→ 本资源 → 产出（output_ids）→ 评论（comment_ids），全部可点击跳转；右栏显示采集条件（conditions）

> 历史（2026-12-01 之前的 hack：seed: 前缀、urls.query 血缘、original 万能类型、comments 附表）已全部废除，见 git 历史。
