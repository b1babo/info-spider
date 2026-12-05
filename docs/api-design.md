# Info-Spider API 设计：Actor × Session

> 2026-11-30 · 设计稿，未实施。替代原「任务/任务模板」模型，不考虑兼容性。

## 概念模型（只有 3 个名词）

| 概念 | 是什么 | 来源 |
|---|---|---|
| **Actor** | 内置能力包，注册一组 action（封装好的 Playwright 页面操作 / API 调用）。一个 actor 绑定一类平台场景 | `actors/` 目录自动发现 |
| **Profile** | 连接配置：远程浏览器 CDP 端口，或 API 密钥/代理 | `config.yaml` |
| **Session** | actor 的一次运行实例 = actor + profile + 初始化参数。拿到 `session_id` 后逐个调用 action，最后 close | 运行时创建， ephemeral |

**没有 task、没有任务模板、没有调度。** 定时采集是将来加的一个薄调度器（cron 表），到点循环调用同一组 API——它只是 API 的客户端，不进入核心概念。

## 端点设计

### 发现（只读）

```
GET /actors
    → [{ name, description, mode: "browser"|"api",
         actions: [{ name, description, params_schema }] }]

GET /actors/{actor}
    → 单个能力详情

GET /profiles
    → [{ name, mode, target, health: "online"|"offline"|"unchecked",
         checked_at: 最近探测时间（ISO，unchecked 时 null）, busy: bool, busy_by }]
    # run 时对 browser profile 自动预检 CDP（不通 → 503，不占占用锁）

GET /sessions
    → 当前活跃 session 列表

GET /sessions/{sid}
    → session 详情（含已执行的 action 历史）
```

### 生命周期

```
POST /actors/{actor}/run                    # 实例化：run 即 create
    body: { "profile": "twitter",
            "url": "https://x.com/elonmusk",     # 按 actor 需要传入
            ...init_params }                     # 其余初始化参数透传给 actor 的 init
    → 201 { "session_id": "sess_7f3a9c2e", "actor": "...", "profile": "...", "status": "running" }

POST /sessions/{sid}/actions/{action}       # 执行一个 action
    body: { "params": { "scroll_times": 20, "max": 100, "time_range": 48 } }
    → 200 { action 自己的返回 Dict，至少含 status }

POST /sessions/{sid}/close                  # 收尾：保存元信息 + 释放浏览器上下文
    → 200 { "status": "closed", "resources_total": 42 }

DELETE /sessions/{sid}                      # （可选）强制丢弃，不保证保存
```

### 数据读取（给 Web UI / 导出）

```
GET /resources?platform=&actor=&resource_type=&q=&author=&first_seen/created各after·before=&min_likes=&min_views=&min_captures=&has_comments=&has_outputs=&session=&sort=&limit=&offset=
GET /resources/{rid}          # 含 analytics_history 增长历史
GET /stats                    # 总览 KPI
GET /actions-log?session=     # action 执行历史（原 task_runs → action_runs 表）
```

## 关键规则

1. **create / status / close 从公开 API 消失**。`run` 就是 create（初始化参数随 run 传入），`GET /sessions/{sid}` 就是 status，`close` 端点就是 close。actor 内部仍实现 init/cleanup，但对外只暴露业务 action。以 twitter_user_actor 为例，对外只剩：
   `fetch_tweets` / `scroll_and_extract` / `fetch_articles` / `intercept_response`
2. **模式匹配校验**：browser actor 只能配 browser profile，api actor 只能配 api profile，不匹配 → `400`。
3. **profile 并发上限**：同一 profile 默认最多 3 个并发 session（tab 相互隔离、登录态/代理共享；`max_sessions` 每 profile 可覆盖，设 1 = 互斥）。满载再 run → `409` + 提示占用者列表。
4. **错误语义**：
   - 未知 actor / action → `404`
   - session 不存在 → `404`；已 close → `410 Gone`
   - profile 缺失/不匹配 → `400`；被占用 → `409`
   - 参数校验失败 → `422`
   - **action 执行了但抓取失败** → `200` + `{"status": "error", "error": "..."}`（业务错误不占 5xx）
5. **数据即存即落库**：每个 extract 类 action 的产出直接 UPSERT 进 SQLite（dedup 全局按资源 key），session 中途崩溃不丢数据；close 只做收尾，不再依赖「内存攒到 close 才保存」。
6. **session 是指针不是配置**：不持久化。服务器重启 → 全部 session 失效，数据无损。`session_id` 形如 `sess_7f3a9c2e`。
7. **profile 可省略的便利项**：若该 actor 模式下只有一个可用 profile，run 可不传 profile 由服务端自动选择（可选实现）。

## Session 对象

```json
{
  "session_id": "sess_7f3a9c2e",
  "actor": "twitter_user_actor",
  "profile": "twitter",
  "url": "https://x.com/elonmusk",
  "status": "running",
  "created_at": "2026-11-30T15:02:00Z",
  "actions_done": ["fetch_tweets"]
}
```

## 示例流（curl）

```bash
# 0. 看有哪些能力、每个 action 要什么参数
curl http://127.0.0.1:7666/actors

# 1. 实例化：能力 + 连接 + 目标（语义参数；入口 URL 由 actor 固定构建）
curl -X POST http://127.0.0.1:7666/actors/twitter_user_actor/run \
  -H 'Content-Type: application/json' \
  -d '{"profile": "twitter", "params": {"username": "elonmusk"}}'
# → {"session_id": "sess_7f3a9c2e", ...}
# 通用页面抽取才传 url：POST /actors/web_page_actor/run -d '{"url": "https://example.com/a"}'

# 2. 调 action（可反复调多个）
curl -X POST http://127.0.0.1:7666/sessions/sess_7f3a9c2e/actions/fetch_tweets -d '{}'
curl -X POST http://127.0.0.1:7666/sessions/sess_7f3a9c2e/actions/scroll_and_extract \
  -H 'Content-Type: application/json' \
  -d '{"params": {"scroll_times": 20, "max": 100, "time_range": 48}}'

# 3. 收尾
curl -X POST http://127.0.0.1:7666/sessions/sess_7f3a9c2e/close
```

## CLI 对应

```bash
python main.py --actors                  # 能力清单
python main.py --profiles                # 连接清单
python main.py --sessions                # 活跃会话

python main.py --run twitter_user_actor --profile twitter --params '{"username": "elonmusk"}'
# → sess_7f3a9c2e

python main.py --session sess_7f3a9c2e --action scroll_and_extract \
  --action-params '{"scroll_times": 20, "max": 100}'

python main.py --session sess_7f3a9c2e --close
```

## config.yaml 瘦身

- `tasks:` 整段删除
- `actors:` 整段删除（`actors/` 目录自动发现注册，类名即能力名）
- 只剩 `profiles` + server 设置（端口、数据目录）

## 设计取舍说明

- **同步执行**：action 请求-响应式，长任务（scroll_and_extract 数分钟）保持连接。将来如需异步：`?async=1` → 返回执行 id + 轮询 `GET /sessions/{sid}`，本期不做。
- **调度不在本期**：需要定时 = 外部薄调度器按 cron 调上面三个端点，核心 API 不感知。
- **Web UI 的映射**（待 API 确认后改原型）：能力页成为主入口（actor 详情 → 「运行」按钮 → 填 profile/url → 得 session）；会话页展示活跃 session 卡片（sess_id 可复制 + 复制 curl）；「任务」「调度」两页删除。
