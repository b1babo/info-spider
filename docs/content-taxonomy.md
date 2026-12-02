# 内容类型与 Actor 输入输出（Content Taxonomy）

> 本文如实记录**当前实现**：12 个 actor、每个 action 的输入/输出、产出的 `resource_type`、
> 关键字段约定与关系表达方式。最后一节列出已知问题（也是后续 schema 优化的输入）。
>
> 更新时间：2026-12-01（基于 commit ed17ef6 之后的代码）

## 一、内容三大类

库里所有资源按性质分三类，**同一张 resources 表、同一个 6 指标 Analytics schema**：

| 大类 | resource_type | 特征 |
|---|---|---|
| **关键词类** | `keyword`、`trend` | 主体是"词"；无作者/无互动指标或指标语义被挪用；价值在词与词的关系 |
| **平台内容类** | `tweet`、`article`、`post`、`product`、`comment` | 有作者、发布时间、互动指标；comment 只作嵌套不进主表 |
| **搜索/抽取类** | `search_result`、`web_result`、`related_search`、`people_also_ask`、`related_product`、`page_meta`、`page_section` | 对某个查询词/URL 的应答；指标全 0；价值在 rank 与查询词的关系 |

## 二、resource_type 总目录

| type | 含义 | 产出方 | id 形态 | 指标语义 |
|---|---|---|---|---|
| `keyword` | Google 搜索建议词 | google_suggest ×3 action | `kw_<hash>` | 全 0 |
| `trend` | Twitter 热门话题 | twitter_trending | **空**（靠 URL 去重） | reply_count **误用为**相关推文数 |
| `original` | reddit 帖子 / **google trends 趋势摘要（漏填，见问题④）** / **product_hunt 产品（漏填）** | reddit ×2、google_trends ×3、product_hunt | 平台原生 id | 正常互动指标 |
| `tweet` | 推文 | twitter_tweet、random_reading、twitter_user（**类型漏填为 `""`，见问题①**） | tweet id | 正常 |
| `article` | X 长文（Grok 文章） | twitter_article、twitter_user.fetch_articles、twitter_tweet（自动判断）、random_reading | tweet rest_id | 正常 |
| `comment` | 评论（**仅嵌套于 comment_resource，不进 resources 主表**） | reddit ×2、product_hunt | 评论 id | like=赞数 |
| `search_result` | Google 自然搜索结果 | google_search.scroll_and_extract | `_generate_result_id(url)` | 全 0 |
| `web_result` | Bing 自然搜索结果 | bing_search.scroll_and_extract | 同上 | 全 0 |
| `related_search` | 相关搜索词 | google + bing | 同上 | 全 0 |
| `people_also_ask` | 相关问题 | google + bing | 同上 | 全 0 |
| `related_product` | Google 购物建议 | google_search 独有 | 同上 | 全 0 |
| `page_meta` | 任意页面的 title+meta | google/bing.extract_page | `pg_<md5(url)[:12]>` | 全 0 |
| `page_section` | 任意页面的 H2 章节 | 同上 | `pg_<base>_<rank>` | 全 0 |

## 三、各 Actor 输入输出明细

约定：**输入** = run 时 URL + action 参数；**产出** = 落库的 Resource（数量为每次执行典型规模）。

---

### 1. google_suggest_actor `[api]` — 关键词挖掘

输入一个词，输出一批**新词**。是纯"关键词 → 关键词"的放大器。

| action | 输入 | 产出 |
|---|---|---|
| `get_suggestions` | `keyword*`, `language` | `keyword` ×~10，每条 `hashtags=["seed:<keyword>"]`（血缘） |
| `expand_keywords` | `seed*`, `alphabet`, `questions`, `modifiers`, `language` | `keyword` ×~几十，seed=输入词 |
| `batch_expand` | `seeds*`(数组), `max_per_seed`, `delay` | `keyword` × Σ每种子，各条带自己的 seed |

keyword 字段约定：`content`=词本身；`resource_url`=google.com/search?q=<词>；`description`="搜索建议 · 种子词「x」"；`author_name`="Google Suggest API"；`resource_create_time`=抓取时刻。

---

### 2/3. google_search_actor 与 bing_search_actor `[browser]` — 搜索引擎 SERP

run 时 URL = 搜索结果页（如 `https://www.google.com/search?q=...`）。

| action | 输入 | 产出 |
|---|---|---|
| `scroll_and_extract` | `scroll_times`, `max` | google: `search_result` + `related_search` + `people_also_ask` + `related_product`；bing: `web_result` + `related_search` + `people_also_ask` |
| `extract_page` | `max_sections` | `page_meta` ×1 + `page_section` ×N（**通用页面抽取**，对任意已导航 URL 有效，不限于搜索页） |

字段约定：`search_result`/`web_result`：`content`=snippet，`description`=结果标题；`related_search`：`content`=相关词；`people_also_ask`：`content`=问题文本。
**关系 hack**：每条的 `urls` JSON 里带 `{"type":..., "rank":n, "query":"<搜索词>"}` —— 查询词血缘目前只能从这里读。

---

### 4. google_trends_actor `[browser]` — 趋势分析

| action | 输入 | 产出 |
|---|---|---|
| `search_trends` | `keyword*`, `time_range`, `geo` | 趋势摘要 ×1：`id=gt_<kw>_<range>`，`content`=时间线摘要文本，`description`="Google Trends for: kw"，`hashtags`=top+rising queries（≤10 个相关词），**analytics: like=搜索峰值，view=平均热度**（语义挪用） |
| `compare_keywords` | `keywords*`(数组), `time_range`, `geo` | 每个关键词各 ×1 条同上 |
| `regional_interest` | `keyword*`, `geo`, `time_range` | 同上 ×1 + 地区 CSV 落盘 `data/sessions/{sid}/`（地区明细只在文件里，**不进库**） |

**注意**：trends 资源没有赋 `resource_type`，落库为默认值 `original`（问题④）。`hashtags` 里装的是相关查询词（关系数据混进标签字段）。

---

### 5. twitter_trending_actor `[browser]` — X 热门话题

run 时 URL = x.com/explore/trends。

| action | 输入 | 产出 |
|---|---|---|
| `scroll_and_extract` | `scroll_times`, `max`, `reset` | `trend` ×N：`content`=话题名，`description`=domain_context，`analytics.reply_count`=相关推文数（**语义挪用**），无 id、无 hashtags |
| `intercept_response` | `enable` | 开关，无产出 |

---

### 6. twitter_user_actor `[browser]` — 用户主页

run 时 URL = 用户主页（x.com/<handle>）。

| action | 输入 | 产出 |
|---|---|---|
| `fetch_tweets` | `url` | **仅导航**到 /with_replies 页，无产出 |
| `scroll_and_extract` | `scroll_times`, `max`, `time_range`, `reset`, `fetch_body` | 推文 `tweet` ×N（**当前 resource_type 为空串，见问题①**）；`fetch_body=true` 时长文另存 `article` |
| `fetch_articles` | `max`, `time_range`, `fetch_body`, `scroll_times` | `article` ×N（`description`=预览，`content`=正文） |
| `intercept_response` | `enable` | 开关，无产出 |

tweet 字段约定：`id`=tweet id；`resource_url`=作者/status/ID；`content`=全文（note_tweet 优先）；`urls`=外链展开；`resource_media`；正常 6 指标。

---

### 7. twitter_article_actor `[browser]` — 文章列表

| action | 输入 | 产出 |
|---|---|---|
| `scroll_and_extract` | `scroll_times`, `max`, `time_range`, `fetch_body` | `article` ×N（`id`=tweet rest_id，`content`=正文，`description`=预览） |

---

### 8. twitter_random_reading_actor `[browser]` — 首页推荐流

| action | 输入 | 产出 |
|---|---|---|
| `scroll_and_extract` | `scroll_times`, `max`, `time_range`, `reset` | `tweet` + `article` **混合流** ×N（模拟随机阅读） |

---

### 9. twitter_tweet_actor `[browser]` — 单条推文

| action | 输入 | 产出 |
|---|---|---|
| `visit` | `tweet_url*`, `extract_replies`, `max_replies` | 自动判断：普通推文 → `tweet` ×1；长文 → `article` ×1。**回复仅出现在 action 返回 JSON 里（前 5 条预览），不落库** |

---

### 10/11. reddit_community_actor 与 reddit_post_actor `[browser]`

| action | 输入 | 产出 |
|---|---|---|
| community.`scroll_and_extract` | `scroll_times`, `max`, `max_comments_depth`, `max_comments_per_level`, `reset` | `original`（帖子）×N：`content`=标题+正文，`description`=标题，`hashtags`=**post Flair**（不是版块名）；评论树嵌套 `comment_resource` |
| post.`visit` | `post_url*`, `extract_comments`, `max_comments` | `original` ×1（`content`=正文[:1500]）+ `comment_resource` 嵌套树 |

comment 嵌套约定：`resource_type="comment"`，`analytics.like_count`=score，`analytics.reply_count`=子评论数；落库时展开进 **comments 表**（`comment_of` 当前帖子），不进 resources 主表。

---

### 12. product_hunt_actor `[api]` — 产品榜

| action | 输入 | 产出 |
|---|---|---|
| `extract` | `days_back`, `per_page`, `topic`, `max` | 产品 ×N：`id`=PH 产品 id，`content`=tagline，`description`=产品描述，`hashtags`=**topics**，`analytics`: like=votes、reply=comments；评论嵌套 `comment_resource`。**resource_type 漏填，落库为 `original`（问题④）** |

## 四、数据关系的现行表达（含 hack）

| 关系 | 现行载体 | 状态 |
|---|---|---|
| keyword → 种子词 | `hashtags=["seed:<词>"]` 前缀约定 | 可用，但混在标签字段，UI 靠前缀识别 |
| search_result 等 → 搜索词 | `urls` JSON 里的 `"query"` 字段 | 可用，但不可按查询词检索 |
| trend → 相关查询词 | `hashtags`（trends） | 混用 |
| 帖子/产品 → 评论 | `comment_resource` → comments 表 | 正常 |
| reddit 帖子 → Flair / 产品 → topics | `hashtags` | 正常标签语义 |
| tweet → 回复 | **不落库**（仅 action JSON 预览） | 缺失 |
| tweet/article → 引用、转发、所属线程 | 模型有 `reference_resource`/`share_resource`/`conversation_resource` 字段但**无 actor 填充、storage 不落库**（只存在于 raw_json） | 死字段 |
| page_section → 所属页面 | `pg_<base>_<rank>` id 前缀 + `urls.heading` | 约定式，无外键 |

## 五、已知问题清单（后续 schema 优化的输入）

1. **`twitter_user_actor.scroll_and_extract` 推文 `resource_type=""`**（user.py:588）——应为 `tweet`
2. **google_trends 三种趋势资源漏填类型** → 落库为 `original`，与 reddit 帖子混为一谈；应为 `trend`
3. **product_hunt 产品漏填类型** → 同样落库为 `original`；应为 `product`
4. **`original` 默认值语义模糊**：ResourceBase.resource_type 默认 `original`，reddit 帖子显式用它，trends/product 靠默认值"捡到"它——建议收敛：默认值改为显式必填或按平台细分（reddit→`post`）
5. **指标语义挪用**：trend.reply_count=推文数、trends.like=峰值/view=均值——展示层需按类型特判（现状 UI 已对 keyword 特判，其余类型未处理）
6. **关系表达靠字段复用 hack**（seed:/query/hashtags 混装），无结构化关系存储；引用/转发/线程模型字段是死字段
7. **回复不落库**：twitter_tweet 的 replies、regional_interest 的地区数据只在 action 返回值/文件里，重启即丢

> 与 [api-design.md](api-design.md) 的错误语义、去重说明互补。
> **本文档记录的是 2026-12-01 时点的实现现状**；第五节问题清单的解决方案已定稿为
> [schema-design.md](schema-design.md)（类型改名、output_ids/comment_ids 关系、评论入主表），实施以该文档为准。
