# 数据结构设计（resources 定稿）

> **状态：已定稿、待实施**（2026-12-02 讨论定型）。
> 当前线上实现与各类型现状、历史问题清单见 [content-taxonomy.md](content-taxonomy.md)；
> 实施时以本文档为准（整库重建，不考虑向后兼容）。

## 一、设计原则

1. **`resource_type` 只描述"我是什么"**——与谁产生我、我产出谁无关
2. **产出关系正向承载**：资源用 `output_ids` 数组记录"我产生过哪些资源"
3. **评论也是资源**：`resource_type="comment"` 入主表，享有完整的作者/内容/指标列；父资源用 `comment_ids` 数组引用

由此：没有独立关系表、没有类型化 relation、没有 comments 附表。资源之间的全部联系 = 两个 id 数组。

## 二、两种关系

| 关系 | 承载字段 | 方向 |
|---|---|---|
| ① 输入→输出（词生词、查询→结果、页→章节、评论→楼中楼） | `output_ids`（JSON 数组） | 父 → 子（正向） |
| ② 资源→对话类子节点（评论 + X 推文回复） | `comment_ids`（JSON 数组） | 帖/推文 → 评论/回复（正向） |

- 多对多是自然的：同一建议词被两个种子扩展出来 → 两个父的 `output_ids` 都含它，资源本体只有一行（id 去重）
- 反向查询（"谁产出我"）：`json_each(output_ids)` 扫描即可；将来成为高频查询再加生成列 + 索引，现在不做
- 输入本身不是"内容"而只是导航地址时（用户主页、版块页、榜单页），不建档，父数组为空——来源信息已在行的 author / hashtags / URL 里

## 三、`resources` 完整列定义

### 身份

| 列 | 类型 | 说明 |
|---|---|---|
| `pk` | INTEGER PK | **主键**（primary key），库内行号，自增。所有库内引用（两个数组、`analytics_history.resource_pk`）指向它。注意与 `id` 区分：`pk` 是库内技术身份（重建库会变），`id` 是平台世界的业务身份（永不变化） |
| `id` | TEXT | 平台原生资源 ID / 库内派生 ID（约定见第四节），**去重键①** |
| `resource_url` | TEXT | 资源链接 |
| `url_normalized` | TEXT | 规范化 URL，**去重键②** |
| `platform` | TEXT | 平台 slug：x / reddit / product_hunt / google_suggest / google_trends / google_search / bing |

### 类型

| 列 | 类型 | 说明 |
|---|---|---|
| `resource_type` | TEXT NOT NULL | **自身类型，必填枚举，无默认值**（漏填在建模型就报错）：`keyword`、`hot_topic`、`keyword_trend`、`tweet`、`article`、`post`、`product`、`comment`、`search_result`、`people_also_ask`、`shopping_result`、`page`、`page_section` |

改名对照（旧 → 新）：

| 旧 | 新 | 原因 |
|---|---|---|
| `original`（reddit 帖子） | `post` | 与 tweet/product 平行命名 |
| `original`（google_trends 漏填） | `keyword_trend` | 它是关键词的趋势报告，不是帖子 |
| `original`（product_hunt 漏填） | `product` | 内容本体命名 |
| `""`（twitter_user bug） | `tweet` | 修 bug |
| `trend`（X 热搜） | `hot_topic` | 榜单项语义；与关键词趋势区分 |
| `web_result`（bing） | `search_result` | 与 google 统一，引擎区分靠 platform |
| `related_search` | 并入 `keyword` | 本质是词；来源区别记在父关系与 conditions |
| `related_product`（google 购物） | `shopping_result` | 避免与 `product`（PH 产品）撞名 |
| `page_meta` | `page` | 它就是页面本身 |
| `comment` | `comment`（入主表） | 评论也是资源；comments 附表废除 |

### 内容

| 列 | 类型 | 说明 |
|---|---|---|
| `resource_content` | TEXT | 正文 / 词本身 / snippet / 时间线摘要 |
| `description` | TEXT | 标题 / 预览 / 描述 |
| `hashtags` | TEXT(JSON) | **只装真标签**（reddit Flair、PH topics）；词性内容一律走关系 |
| `raw_json` | TEXT | 模型完整 JSON（`resource_links`、`is_pinned` 等只存在这里，不设列） |

### 作者

| 列 | 类型 | 说明 |
|---|---|---|
| `author_name` | TEXT | handle / userId / 非人作者名（"Google Suggest API" 等） |
| `author_display_name` | TEXT | 显示名 |
| `author_url` | TEXT | 作者主页 |
| ~~author_id~~ | 已砍 | 死列 |

### 互动指标（INTEGER，默认 0；挪用语义在 UI typeMeta 层改标签）

```
view_count  like_count  reply_count  share_count  bookmark_count  referenced_count  rank
```

`rank` = 位置类指标：搜索结果的 SERP 排名（第 1 名 = 1）、页面章节序号；非搜索类恒 0。
（搜索位置原来错放在 urls 里，已迁入；原 `urls` + `resource_media` 已合并为
`resource_links`（List[ResourceLink]）——从 content 提取的链接实体统一入口，渲染方式由 UI 按 type 分桶）

**resource_links 的两类语义约定**（存储混装一个列表，models.py 常量组显式约定，UI 有镜像常量）：

| 常量组 | type 值 | 范畴 | 写入方 |
|---|---|---|---|
| `CONTENT_LINK_TYPES` | link / image / video | 内容组成（part-of）：对象不是资源，是这条内容自身的一部分 | 跨平台通用（reddit/HN/PH 的外链与媒体同走此字段） |
| `REF_LINK_TYPES` | quoted_tweet / retweeted_tweet / conversation_thread / reply_to | 资源指涉（refers-to）：对象本身是推文资源，有独立平台身份，可按 URL 解析到库内 pk | 仅 twitter actor |

reply_to 兼有结构半边角色：回复关系的正向数组记在父行 comment_ids，子行没有 parent 字段，
reply_to 链接是子行身上唯一的"我回复了谁"记录。

### 时间与统计

| 列 | 类型 | 说明 |
|---|---|---|
| `resource_create_time` | TEXT | 平台上的发布时间（关键词类 = 抓取时刻） |
| `first_seen_at` / `last_seen_at` | TEXT | 首次 / 最近捕获 |
| `capture_count` | INTEGER | 被抓到次数（重复抓 +1） |
| `last_session_id` / `last_actor` | TEXT | 最近一次抓取的会话 / actor |

### 关系字段 🆕

| 列 | 类型 | 说明 |
|---|---|---|
| `output_ids` | TEXT(JSON) | 关系①：本资源产出过的资源 **pk** 数组（建议词、搜索结果、章节、楼中楼…） |
| `comment_ids` | TEXT(JSON) | 关系②：对话类子节点的 pk 数组（评论 + X 回复；X 回复行仍是 tweet 类型，采集时 `save_resources(relation="comment")` 显式声明）；数组长度 = 评论/回复数（不设 count 列） |
| `conditions` | TEXT(JSON) | 生我时的搜索条件，如 `{"time_range":"today 12-m","geo":"US","language":"zh-CN"}`；多数资源为空 |

~~platform_name~~ 已砍（UI 由 slug 映射显示名）；~~capture_pk / parent_pk / comment_count~~ 未采用。

## 四、id 约定

| 类型 | id 形态 | 说明 |
|---|---|---|
| `keyword` | `kw_<hash(词)>` | **suggest 建议词与搜索查询词共用同一规则**——同一个词在 suggest、search、trends 三处建档时命中同一条资源，词谱系因此串联 |
| `keyword_trend` | `gt_<词>_<time_range>_<geo>` | **必须纳入 geo**（旧 id 不含 geo，不同地区会撞 id 被去重） |
| `hot_topic` | 空 | 靠 URL 去重 |
| `tweet` / `article` | tweet rest_id | 二者本同源；类型升级规则：tweet → article 允许 UPDATE 覆盖，反向不覆盖 |
| `post` / `product` / `comment` | 平台原生 id | reddit 帖子 id / PH 产品与评论 id |
| `search_result` | `<hash(url)>` | 现有 `_generate_result_id` 方案 |
| `page` / `page_section` | `pg_<md5(url)[:12]>` / `pg_<base>_<rank>` | 章节挂在 page 的 `output_ids` |

## 五、conditions 约定

谁带着什么条件生出了我，记在**我自己的行上**：

| 场景 | conditions 内容 |
|---|---|
| keyword_trend | `time_range`、`geo` |
| keyword（suggest 产出） | `language`、扩展模式（alphabet/questions/modifiers） |
| keyword（related_search 来源） | 无需（引擎在 platform，查询词在父） |
| search_result / PAA / shopping_result | 无需（查询词在父；rank 是指标，在 analytics） |
| 其余 | 空 |

## 六、写入编排（storage.save_resources）

```
1. 输入建档（若该采集的输入是"内容"）：upsert keyword/page/主推文 → 得父 pk
2. 产出行逐条 upsert（先评论后主体，或先主体后评论均可，关键是拿全 pk）
   - 评论行：resource_type=comment，正常带作者/指标/内容
   - 楼中楼：父评论的 output_ids 追加子评论 pk
3. 父资源关系数组追加子项 pk（已含则跳过）：缺省按子项类型路由（comment→comment_ids，其余→output_ids）；采集方可用 `relation="comment"` 显式声明对话关系（X 回复本体是 tweet，由此挂 comment_ids）
4. 重复抓取：子行 UPDATE（capture_count+1 + 指标快照），父数组不重复追加
```

同批次内保证先拿到子 pk 再更新父数组；失败回滚由现有事务承担。

## 七、各 actor 的输入 / 产出 / 数组维护对照

| actor.action | 输入建档（父） | 产出（子，进父 output_ids） | conditions | 评论 |
|---|---|---|---|---|
| suggest.get_suggestions / expand_keywords | ✅ keyword（种子词） | keyword ×N | language 等 | — |
| suggest.batch_expand | ✅ keyword ×多个 | keyword ×N×M（各指各父） | 同上 | — |
| google_search / bing_search.scroll_and_extract | ✅ keyword（查询词，run 必填参数；入口 URL 由 actor 固定构建） | search_result、keyword（related_search）、people_also_ask、shopping_result | 无需 | — |
| web_page.extract | ✅ page（输入即内容：url 指向的页面建档为 page） | page_section ×N | 无需 | — |
| trends.search_trends / regional_interest | ✅ keyword | keyword_trend ×1（+CSV 落盘） | time_range / geo | — |
| trends.compare_keywords | ✅ keyword ×多个 | keyword_trend ×N | 同上 | — |
| twitter_trending.scroll_and_extract | ❌ 榜单页不建档 | hot_topic ×N | — | — |
| twitter_user.scroll_and_extract / fetch_articles / random_reading / article | ❌ 主页不建档（作者已在行上） | tweet / article | time_range 可记 | — |
| twitter_tweet.visit | ✅ 主推文 tweet | 回复 tweet ×N（extract_replies 时，**回复这次真的入库**） | — | — |
| twitter_article.scroll_and_extract | ❌ | article ×N | — | — |
| reddit_community / reddit_post | ❌ 版块不建档 | post ×N | — | comment ×N（进 comment_ids；树走评论自身 output_ids） |
| product_hunt.extract | ❌ topic 过滤不建档 | product ×N | days_back 等 | comment ×N（同上） |

## 八、伴生表去留

| 表 | 处置 |
|---|---|
| `comments` | **废除**（评论升级为主表 comment 资源） |
| `hashtags` | 保留（真标签索引） |
| `analytics_history` | 保留（7 指标增长快照；comment 资源跳过快照以免噪音） |
| `action_runs` | **完全不动**——纯执行日志（总览页/会话历史继续用），血缘不再依赖它 |

## 九、与当前实现的差异（实施清单）

1. 重建 `resources`：+`output_ids` / `comment_ids` / `conditions`；resource_type 必填枚举；✂️ author_id、platform_name
2. 废除 `comments` 表，评论入主表（reddit / product_hunt / twitter 回复三处 actor 相应改造，**twitter 回复由"仅返回 JSON"变为真正入库**）
3. 全部 actor 落实改名（original→post/product/keyword_trend、""→tweet、trend→hot_topic、web_result→search_result、related_search→keyword、related_product→shopping_result、page_meta→page）
4. suggest / search / trends 三个 actor 增加"输入建档 + output_ids 维护"；tweet actor 增加回复入库
5. keyword_trend 的 id 纳入 geo；关键词 id 统一 `kw_<hash(词)>`
6. UI：typeMeta 查表渲染（每类型的标签/指标子集/徽章）、资源库类型筛选 chips、详情页谱系区块（父反查 + output_ids + comment_ids）
7. 整库重建（备份旧 spider.db），跑一轮 suggest 验证词谱系

## 十、UI 呈现约定

- **typeMeta**（对标 platformMeta）：每类型的显示名、图标、有意义的指标子集（hot_topic 的 reply_count 列显示为"相关推文"；keyword_trend 的 like/view 显示为"峰值/均值热度"）、行卡片分化（keyword 显示词+产出数，search_result 显示 rank）
- **资源库**：类型筛选 chips（platform × type 双维）
- **详情页谱系区块**：父资源（反查一跳）→ 本资源 → 产出的资源（`output_ids`）→ 评论列表（`comment_ids`）；全部可点击跳转
