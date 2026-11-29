# 研途 · Research Harness

面向科研入门者的文献调研工作台：输入一个研究方向或问题，智能体检索 arXiv、OpenAlex 与 Google Scholar、梳理方法脉络，输出按入门、基础、进阶、前沿四阶段排序的文献阅读路线和下一步动作。

- 前端：Vue 3 + Vite + TypeScript
- 后端：FastAPI + LangGraph
- 模型：DeepSeek（OpenAI 兼容接口）
- 交互：SSE 流式输出、检索轨迹、来源卡片、多轮短期记忆、按 token 预算滚动压缩的上下文、按遗忘曲线衰减的长期记忆、可编辑的记忆主题图谱（2D / 3D）、刷新恢复会话
- 彩蛋：群星闪耀学报 —— 用注册登录、投稿、同行评审、文献收录的正经流程，发表一本正经的不正经论文（MySQL 持久化）

当前仓库是**本地可运行脚手架**，尚未发布到 Qoder Sites。未配置模型 Key 时自动进入演示模式，界面上的示例内容会明确标注。

身份验证使用 Supabase Auth 邮箱一次性验证码。会话、消息、长期记忆、LangGraph 检查点、论文清单和滚动摘要保存在 Supabase PostgreSQL，并按已验证的用户 ID 隔离。

## 目录

```text
backend/
  app/
    main.py              FastAPI 入口、SSE 协议、会话接口
    config.py            环境配置
    auth.py              Supabase JWT 验证与网关凭据校验
    db.py                PostgreSQL 用户事务、RLS claims、LangGraph saver 生命周期
    repositories/        用户隔离的会话、记忆和上下文仓储
    migrations/          用户数据表、外键和 RLS 策略
    store.py             会话元数据 + 界面消息投影（进程内）
    memory.py            长期记忆遗忘曲线、检索、主题图谱算法与自动抽取提示词
    memory_ops.py        长期记忆服务层：快照组装、相似合并/墓碑、主题与关系、整理主题
    stars/
      store.py           群星闪耀：MySQL 建表/种子、账号钱包、论文/评审/收录/沙龙数据层
      api.py             群星闪耀：注册登录、投稿、期刊目录、评审、沙龙与会员接口
      salon.py           值班编辑提示词、单论文串行锁、真实/演示流式回复
    demo.py              未配置 Key 时的演示流
    agent/
      graph.py           LangGraph: prepare_context -> assistant <-> ToolNode
      compact.py         上下文管理：论文清单、工具结果归档、滚动摘要
      tools.py           arXiv / Google Scholar 检索工具
      prompts.py         研究向导系统提示词
  scripts/
    mysql_dev.py         项目内 MySQL 启停脚本（127.0.0.1:3307）
  requirements.txt
  Dockerfile
  .env.example
frontend/
  .env.example
  src/
    App.vue              工作台、会话状态、流式消费、视图切换
    components/
      AuthGate.vue       邮箱密码登录界面
      ...               侧栏、会话、Markdown、轨迹、来源、输入框、学报/沙龙/会员中心
    lib/api.ts           HTTP + SSE 客户端
    lib/starsApi.ts      群星闪耀 HTTP/SSE 客户端与登录态
functions/
  app/index.ts           Qoder Sites Edge Function 部署入口
  app/proxy.ts           白名单校验、Supabase bearer 与网关凭据转发
```

## 快速开始

前置：Python 3.11+、Node.js 20+。

启动后端（Windows）：

```bat
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

macOS / Linux：

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

启动前端：

```bash
cd frontend
npm install
npm run dev
```

打开 http://127.0.0.1:5173 。后端健康检查在 http://127.0.0.1:8000/api/health ，接口文档在 http://127.0.0.1:8000/docs 。

> 依赖说明：Python 3.9 可用的 LangGraph 最高为 0.4.x，因此 `requirements.txt` 固定了 `langgraph-prebuilt==0.2.3`。更新的 prebuilt 版本要求 LangGraph 1.x，与 3.9 不兼容。

## 接入 DeepSeek

```bat
cd backend
copy .env.example .env
```

编辑 `backend/.env`：

```ini
DEEPSEEK_API_KEY=sk-你的Key
DEEPSEEK_BASE_URL=https://api.deepseek.com/v1
DEEPSEEK_MODEL=deepseek-chat
```

重启后端。访问 `/api/health`，当 `demo_mode` 为 `false` 时表示已切换到真实模型。Key 只在后端使用，不会进入前端产物。

模型调用链：LangGraph `assistant` 节点 → DeepSeek → 需要时调用 `search_arxiv` / `search_scholar` → 继续生成。前端只消费后端转发的 SSE。

## 接入 Google Scholar（可选）

谷歌学术没有官方 API，直接爬取会触发验证码并封 IP，因此走 [Serper.dev](https://serper.dev) 的 Google Scholar 接口（注册送 2,500 次免费查询，无需信用卡）。

1. 在 serper.dev 注册并复制 API Key；
2. 编辑 `backend/.env`，填入：

```ini
SERPER_API_KEY=你的Key
```

3. 重启后端。`/api/health` 的 `search` 字段变为 `arXiv + Google Scholar` 时表示已启用。

启用后智能体多一个 `search_scholar` 工具：适合期刊/会议论文、综述和按引用量判断影响力；arXiv 工具继续负责最新预印本。每次调用消耗 1 次 Serper 查询额度，最多返回 8 条结果。未配置 Key 时该工具不会暴露给模型，其余功能不受影响。

## 长期记忆（遗忘曲线）

登录后，侧栏「长期记忆」卡片打开管理面板。记忆存放在 Supabase `public.memories` 表，并由 RLS 与显式 `user_id` 条件双重隔离。旧版本地 `backend/data/memories.json` 没有可信的账户归属，不会自动导入。

面板有三个视图，共用同一份数据：

- **列表**：增、删、查、复习、置顶、编辑；活跃与淡忘分组。
- **图谱（2D）**：记忆节点 + 主题节点 + 三类关系；支持搜索、按类别/淡忘筛选、缩放平移、拖拽节点、点节点打开右侧编辑表单、连线模式（属于 / 相关 / 替代）、新建主题、合并重复条目。节点位置会记在浏览器 `localStorage`，可一键重置布局。
- **3D 漫游**：同一份图谱的只读三维巡览（Canvas 2D 自绘，无 WebGL 依赖）；拖拽旋转、滚轮缩放、点击节点仍会打开 2D 编辑表单。默认视角固定、不自动旋转，尊重 `prefers-reduced-motion`；手机端建议使用列表/2D。

图谱的数据结构（`memory_topics` / `memory_links` 表）：

- **主题节点**：稳定的研究方向、工具或资源（如“联邦学习隐私保护”“PyTorch”），自动抽取或手动创建；重命名会把旧名保留为别名，合并主题会把源主题名写成目标主题的别名，后续抽取优先复用别名。
- **关系**：`属于`（记忆→主题）、`相关`（主题↔主题，无向）、`替代`（新记忆→旧记忆）。被替代的旧记忆不再进入情景注入，但仍然保留在图中可查。
- **抽取**：复用每轮对话后原本就有的那一次 LLM 调用，在同一次 JSON 输出里同时给出记忆、主题、替代关系和主题关联，不增加调用次数；提示词会把已有主题与近期记忆 id 一并发给模型，便于复用与更新。
- **整理主题**：面板里的「整理主题」会用模型给还没有主题的存量记忆批量补主题（每批 30 条，最多 240 条），并建立主题间强关联；未配置 Key 时按钮禁用，仍可手动建主题和连线。

写入、衰减与注入：

- **写入**：每轮真实对话结束后，后台让 DeepSeek 抽取 0-3 条关于用户的稳定信息；按科研辅导场景分类：知识基础、学习偏好、方向兴趣、方向目标、阅读/复现进展、工具事实。目标和进展必须绑定具体方向，泛化目标（了解全景/找问题）由界面画像承担，不重复记录；相似记忆自动合并，也可在面板里手动添加。
- **编辑保护**：手工编辑过的条目会记录 `edited_at`，自动抽取的相似合并不再覆盖它的正文和类别；删除会写入墓碑（相似度 ≥ 0.8 的自动抽取会被拒绝），手动重新添加同一内容会撤销墓碑。
- **置顶**：置顶的记忆每轮都注入、不参与淘汰，也不会被 90 天进展过期规则挡掉；在面板里可随时取消。
- **衰减**：每条记忆有稳定度 S（天），强度 `R = e^(−t/S)`，t 为距上次回想的天数。初始 S = `(3 + 3 × 重要度) × 类别系数`：背景/偏好 1.5，兴趣 1.2，目标/事实 1.0，进展 0.6；进展类无论 S 多高，90 天未更新即视为淡忘。
- **强化**：记忆被当前问题命中、或面板里点「复习」，`S ← S × (1 + 1.5 × (1 − R)) + 0.5`，即越接近遗忘时复习，间隔拉得越长（间隔重复）。
- **淡忘**：`R < 10%` 视为淡忘，不再注入回答；面板可恢复（强度回到 100%）或删除。数据库不自动删除记忆，淡忘条目保留在图中可查。
- **注入（三层）**：置顶层（用户标记的记忆）每轮常驻；稳定画像层（知识基础/学习偏好）每轮常驻，按类别取最强条目拼成 ≤120 字摘要；情景层（兴趣/目标/进展/事实）同时走两条通道——字面重合检索 + 主题图谱检索（命中主题后沿「相关」扩 1 跳，取该主题下的记忆），合计最多 5 条、≤600 字。置顶与画像常驻不会因展示而强化，只有情景命中才触发强化。
- 演示模式没有 LLM，自动抽取与「整理主题」不可用，记忆注入也不运行；面板仍可手动添加、编辑、连线、复习和删除。

## 群星闪耀学报（MySQL）

侧栏「群星闪耀」进入一本内部学报：注册学者账号 → 投稿 → 同行评审 → 收录文献。论文以正经期刊格式呈现（栏目、稿件编号、摘要、关键词、参考文献、评审结论与评分），内容是否正经由作者自行负责。

- **注册 / 登录**：scrypt 密码哈希 + 服务端会话令牌（30 天有效），令牌随请求头 `X-Stars-Token` 发送，存在浏览器 `localStorage`
- **投稿**：Markdown 正文；栏目、摘要、关键词是必填的“格式审查”；标题、作者署名与单位自动取自学者档案
- **同行评审**：审稿结论（建议录用 / 小修后录用 / 大修后重审 / 建议拒稿 / 看不明白）+ 1–5 分严谨性评分；一位审稿人对一篇论文只能评审一次，作者不能自评
- **收录**：收藏进入「我的文献库」；期刊目录支持标题/摘要/关键词检索、栏目筛选、最新/最热排序
- **学术沙龙**：论文详情页的公开讨论区，访客可查看；桌面端以文章右侧常驻栏展示，滚读正文时保持可见，窄屏回落为正文下方。「值班编辑」由 AI 扮演，只接收当前论文与该沙龙最近 24 条消息作为上下文，不接入长期记忆、工具或其他论文，回答按标准的科研评审语气展开
- **头像**：按昵称确定性生成印章式头像；会员带星标，AI 值班编辑使用「编」章
- **会员与计费**：首次模拟充值即成为会员；每次向值班编辑发言扣 ¥0.02（可用 `STARS_SALON_PRICE_CENTS` 调整），余额不足不能发言。充值档位 ¥1 / ¥5 / ¥20，**仅为站内模拟余额，不接入真实支付**
- **并发控制**：钱包使用 MySQL 条件更新原子扣减，防并发超支；同一论文的 AI 回复按论文串行（进程内 `asyncio.Lock`），避免多人同时发言时上下文互相踩踏；生成失败或客户端断流自动退款并写入钱包流水
- **数据**：MySQL 持久化（`stars_users` / `stars_sessions` / `stars_papers` / `stars_reviews` / `stars_favorites` / `stars_salon_messages` / `stars_wallet_ledger`），首次启动自动建表、灌入 6 篇样例论文与一条示例沙龙讨论

### 启动项目内 MySQL（Windows，免管理员）

仓库自带一个开发用的 MySQL 管理脚本，数据在 `backend/data/mysql`，默认监听 `127.0.0.1:3307`，不影响系统已有的 3306 实例：

```bat
cd backend
.venv\Scripts\python scripts\mysql_dev.py start
```

首次使用需创建库与账号（密码与 `backend/.env` 的 `MYSQL_PASSWORD` 一致）：

```sql
CREATE DATABASE IF NOT EXISTS yantu_stars CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'yantu'@'127.0.0.1' IDENTIFIED BY '你的密码';
GRANT ALL PRIVILEGES ON yantu_stars.* TO 'yantu'@'127.0.0.1';
FLUSH PRIVILEGES;
```

`backend/.env` 对应配置：

```ini
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3307
MYSQL_USER=yantu
MYSQL_PASSWORD=你的密码
MYSQL_DATABASE=yantu_stars
MYSQL_SSL=false
```

已有 MySQL 服务时，直接改上述连接参数指向现有实例即可；远端库可设 `MYSQL_SSL=true` 启用 TLS。MySQL 未启动时研究台照常工作，「群星闪耀」接口会返回 503 并提示启动数据库。

> 开发实例由 `--initialize-insecure` 初始化，root 为空密码且只监听 `127.0.0.1`；不要把这个端口暴露到局域网。

停止实例：

```bat
.venv\Scripts\python scripts\mysql_dev.py stop
```

## 架构

```text
Vue 工作台 + Supabase Auth
  │  Supabase access token
  ▼
Qoder Edge Function
  │  Authorization: Supabase bearer
  │  x-harness-gateway-token: Edge shared secret
  ▼
FastAPI ──▶ Supabase PostgreSQL (RLS + user_id 条件)
  │              ├─ threads / messages / memories
  │              ├─ paper_catalog / context_summaries
  │              └─ LangGraph Postgres checkpointer
  └─ LangGraph: prepare_context -> assistant <-> ToolNode -> prepare_context
```

- **身份与隔离**：FastAPI 从签名验证通过的 JWT `sub` 获取用户 ID。数据库事务设置 Supabase JWT claims 和 `authenticated` role，所有仓储查询同时显式限定 `user_id`。
- **会话持久化**：threads、messages、memories、论文目录、工具运行记录、滚动摘要和 LangGraph checkpoint 均存入 PostgreSQL。checkpoint 使用 `checkpoint_ns=user:<user_id>`。
- **记忆与上下文**：LangGraph `prepare_context` 按 token 预算压缩历史；摘要与论文目录另存于用户隔离的上下文表。长期记忆仍按遗忘曲线检索和强化。
- **界面恢复**：刷新后从 `/api/threads` 和 `/api/threads/{id}` 恢复数据库会话。浏览器只在 `localStorage` 记住当前 thread ID。

### 上下文管理

窗口是不可能无限增长的工作台，所以上下文按用途分三层管理，超出预算时压缩而不是报错。

- **论文清单 `paper_catalog`**：每条工具结果中的论文按 URL 去重后由代码写入结构化清单（标题、链接、年份、出处、引用量）。清单跨轮持久，引用论文时标题和链接只能取自这里，避免压缩后编造链接，也避免重复推荐。每轮注入最近 `CONTEXT_CATALOG_LIMIT` 篇。
- **工具结果归档**：最后一条用户消息之前的历史工具结果，从下一轮开始替换为一行占位符（工具名、关键词、命中数），完整原文不再进入上下文；当轮和第 0 级裁剪时保持原样，便于模型综合本轮检索。归档按消息 id 原地替换，`tool_call_id` 配对不变。
- **滚动摘要**：进入新一轮用户消息时估算总 token（system + 纪要 + 清单 + 历史），超过 `CONTEXT_TOKEN_BUDGET` 就把倒数第 `CONTEXT_KEEP_TURNS` 轮之前的消息交给非流式模型压缩成纪要（进展 / 已确定 / 待办），再用 `RemoveMessage` 删除原文。摘要失败时降级为少删一轮，不影响回答。摘要调用带 `context-compaction` 标签，SSE 层按标签过滤，不会混入回答。
- **缓存与顺序**：工具循环内不归档、不压缩，保持前缀稳定以命中 DeepSeek 的自动 KV 缓存；静态 system、纪要、清单分为三条 `SystemMessage`，静态前缀在前，压缩时只改后面的动态部分。

### SSE 事件

| event | 载荷 | 说明 |
| --- | --- | --- |
| `meta` | `thread_id`, `title`, `demo` | 会话建立或复用 |
| `token` | `text` | 增量文本 |
| `tool_start` | `id`, `name`, `input.query` | 工具开始 |
| `tool_end` | `id`, `name`, `ok`, `summary`, `count` | 工具结束 |
| `sources` | `items[]` | 文献来源，字段见下 |
| `done` | `thread_id` | 本轮完成 |
| `error` | `message` | 本轮失败或中断 |

来源字段：`title`, `authors`, `year`, `url`, `category`, `summary`。工具返回其他结构时仍会显示检索轨迹，但不会生成来源卡片。

### 接口

- `GET /api/health`：运行模式、模型名、检索器
- `GET /api/threads`：会话列表
- `GET /api/threads/{thread_id}`：会话消息（含轨迹与来源）
- `POST /api/chat/stream`：`{ "message": "...", "thread_id": "可选" }`
- `GET /api/memories`：长期记忆快照（items + topics + links + stats）
- `POST /api/memories`：`{ "text": "...", "kind"?, "importance"? }` 手动添加记忆
- `PATCH /api/memories/{id}`：`{ "text"?, "kind"?, "importance"?, "pinned"? }` 编辑记忆
- `POST /api/memories/{id}/merge`：`{ "target_id": "..." }` 把该条合并到目标条目
- `POST /api/memories/{id}/review`：复习一条记忆（强化稳定度）
- `DELETE /api/memories/{id}`：删除一条记忆（写入墓碑）
- `POST /api/memories/{id}/topics`：`{ "name": "..." }` 给记忆挂主题（不存在则创建）
- `POST /api/memories/links`：`{ "source", "target", "type": "about|related|supersedes" }` 建立关系
- `DELETE /api/memories/links/{id}`：删除一条关系
- `POST /api/memories/topics`：创建主题
- `PATCH /api/memories/topics/{id}`：重命名主题（旧名转别名）
- `DELETE /api/memories/topics/{id}`：删除主题及其关系
- `POST /api/memories/topics/{id}/merge`：合并主题
- `POST /api/memories/graph/rebuild`：用模型给未标注的记忆补主题（可选 `?force=true` 重标全部，最多 240 条）

群星闪耀（`/api/stars`，独立鉴权，使用 `X-Stars-Token` 而不是 `HARNESS_SHARED_TOKEN`）：

- `POST /api/stars/register` / `/login` / `/logout`，`GET /me`
- `GET /api/stars/overview`：期刊统计、栏目与审稿结论枚举
- `GET /api/stars/papers`：`q`（检索）、`field`（栏目）、`sort=latest|hot`、`scope=all|favorites|mine`
- `POST /api/stars/papers`：投稿
- `GET /api/stars/papers/{id}`：论文详情（阅读数 +1）
- `POST /api/stars/papers/{id}/reviews`：同行评审（重复评审 409，自评 403）
- `POST /api/stars/papers/{id}/favorite`：收录 / 取消收录
- `GET /api/stars/papers/{id}/discussion`：公开沙龙记录与当前价目
- `POST /api/stars/papers/{id}/discussion/stream`：会员发言，SSE 返回 `meta` / `status` / `token` / `done` / `error`
- `GET /api/stars/membership`、`POST /api/stars/recharge`：会员状态、余额与模拟充值（¥1 / ¥5 / ¥20）

## 配置项

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | 空 | 为空时进入演示模式 |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI 兼容地址 |
| `DEEPSEEK_MODEL` | `deepseek-chat` | 模型名 |
| `DEEPSEEK_TEMPERATURE` | `0.3` | 采样温度 |
| `ARXIV_ENDPOINT` | `https://export.arxiv.org/api/query` | 文献检索端点 |
| `SERPER_API_KEY` | 空 | 为空时智能体只有 arXiv 工具；填入后启用 Google Scholar 检索 |
| `CORS_ORIGINS` | 本地 5173 | 逗号分隔；使用 Edge Function 代理时浏览器不跨域 |
| `CONTEXT_TOKEN_BUDGET` | `28000` | 上下文预算（估算 token），超限触发滚动摘要 |
| `CONTEXT_KEEP_TURNS` | `2` | 压缩时保留最近几轮原文 |
| `CONTEXT_CATALOG_LIMIT` | `40` | 每轮注入论文清单的最大条数 |
| `HARNESS_SHARED_TOKEN` | 空 | Edge 到 FastAPI 的共享凭据，放在 `x-harness-gateway-token` |
| `SUPABASE_URL` | 空 | Supabase 项目 URL |
| `SUPABASE_JWT_ISSUER` | 空 | `https://<project-ref>.supabase.co/auth/v1` |
| `SUPABASE_JWT_AUDIENCE` | `authenticated` | access token audience |
| `SUPABASE_JWKS_URL` | 空 | Supabase Auth JWKS endpoint |
| `SUPABASE_DB_URL` | 空 | 后端 PostgreSQL session pooler URL，使用 `postgresql+asyncpg://` scheme |
| `MYSQL_HOST` | `127.0.0.1` | 群星闪耀数据库地址 |
| `MYSQL_PORT` | `3307` | 群星闪耀数据库端口 |
| `MYSQL_USER` | `yantu` | 群星闪耀数据库账号 |
| `MYSQL_PASSWORD` | 空 | 群星闪耀数据库密码 |
| `MYSQL_DATABASE` | `yantu_stars` | 群星闪耀数据库名 |
| `MYSQL_SSL` | `false` | 连接数据库时是否启用 TLS |
| `STARS_SESSION_DAYS` | `30` | 学者登录令牌有效期（天） |
| `STARS_SALON_PRICE_CENTS` | `2` | 学术沙龙每次 AI 发言扣除的站内余额（分） |

Supabase URL 和 publishable anon key 是前端公开配置，不要把 `service_role` key 放入浏览器变量。数据库密码、DeepSeek key 和 `HARNESS_SHARED_TOKEN` 只放在后端或 Edge secret。开发环境的 `.env`、`env1.env` 和 `.env.local` 都已加入 Git 忽略。

本地使用 Vite 代理直连 FastAPI 时，后端 `HARNESS_SHARED_TOKEN` 留空；走 Edge Function 时，后端与 Edge 两侧设置相同的共享值。

## 扩展

- **换检索源**：在 `backend/app/agent/tools.py` 新增 `@tool`，按 arXiv 工具的结构返回 JSON 字符串；然后在 `graph.py` 的 `tools` 列表中加入它。
- **改阅读路线结构**：编辑 `backend/app/agent/prompts.py`。
- **持久化边界**：仓储接口位于 `backend/app/repositories/`；用户表结构和 RLS 位于 `backend/migrations/0001_user_data.sql` 与 `0002_memory_graph.sql`。LangGraph 使用 `AsyncPostgresSaver` 的官方 schema setup。

## 配置 Supabase

1. 在 Supabase 创建项目并启用 Authentication 的 Email provider。
2. 要让用户输入数字验证码，在 Authentication → Email Templates 的登录验证码模板中使用 `{{ .Token }}`，并确认 Email OTP 已启用。按项目计划配置 SMTP 与邮件发送额度。
3. 在 SQL Editor 依次执行 `backend/migrations/0001_user_data.sql` 与 `backend/migrations/0002_memory_graph.sql`，创建用户数据表、记忆主题/关系/墓碑表、复合外键与 `auth.uid()` RLS policies。
4. 从 Database → Connect 复制 session pooler 连接信息。后端连接串使用 `postgresql+asyncpg://` scheme，并对密码中的保留字符做 URL 编码。
5. 前端只使用 Project URL 和 publishable anon key。不要使用 `service_role` key。

FastAPI 启动时会调用 LangGraph `AsyncPostgresSaver.setup()` 初始化其官方 checkpoint schema。旧版本地 `backend/data/memories.json` 没有可信的账户归属，不会自动导入。

本地运行时，将 `backend/.env.example` 复制为 `backend/.env`，将 `frontend/.env.example` 复制为 `frontend/.env.local`，再填入各自的配置。

## 部署到 Qoder Sites

Qoder Sites 托管静态前端和 TypeScript/Deno Edge Function，FastAPI 运行在独立服务器。

```text
浏览器（Supabase Auth）→ Qoder Sites + Edge Function → FastAPI/LangGraph → Supabase PostgreSQL
```

### 1. 部署 FastAPI 后端

用 `backend/Dockerfile` 部署到 Railway、Fly.io、Render 或自有服务器。配置 `backend/.env.example` 中的后端变量，至少包括：

```ini
DEEPSEEK_API_KEY=...
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_JWT_ISSUER=https://<project-ref>.supabase.co/auth/v1
SUPABASE_JWKS_URL=https://<project-ref>.supabase.co/auth/v1/.well-known/jwks.json
SUPABASE_JWT_AUDIENCE=authenticated
SUPABASE_DB_URL=postgresql+asyncpg://postgres.<project-ref>:<URL-encoded-password>@<pooler-host>:5432/postgres
HARNESS_SHARED_TOKEN=<long-random-secret>
```

后端需要公网 HTTPS、至少 5 分钟的流式连接时长。反向代理须关闭响应缓冲，Nginx 可设置 `proxy_buffering off;`。

### 2. 配置 Edge Function

Function 白名单代理健康检查、会话、聊天和记忆接口。它将浏览器的 Supabase bearer token 放在 `Authorization`，并把 Edge 共享凭据单独放在 `x-harness-gateway-token`。

在 Qoder Sites 为 Function 配置两个 Secret：

- `HARNESS_BACKEND_URL`：FastAPI origin，例如 `https://harness-api.example.com`，不要带 `/api`。
- `HARNESS_SHARED_TOKEN`：与 FastAPI 环境变量完全一致。

### 3. 构建并发布前端

在 Qoder Sites 的构建环境配置公开变量：

```ini
VITE_SUPABASE_URL=https://<project-ref>.supabase.co
VITE_SUPABASE_ANON_KEY=<publishable-anon-key>
VITE_API_BASE=/functions/v1/app
```

这些值会写入浏览器构建产物。数据库密码、DeepSeek API key 和 `HARNESS_SHARED_TOKEN` 只能留在服务端或 Edge Secrets。

构建命令为 `cd frontend && npm run build`。发布时设置静态目录 `frontend/dist` 和 Function 目录 `functions/app`。在已发布站点验证邮箱验证码登录、会话恢复与 SSE 流式聊天。

Function 上游超时设为 5 分钟，实际可用时长还受 Qoder 平台限制。

### 部署注意

- 公开站点意味着任何人都能调用这个代理并消耗你的模型额度。建议把站点设为受控访问，或再加应用级限流/登录。
- 不使用代理、让前端直连 FastAPI 也可行：`VITE_API_BASE=https://api.example.com`，并把站点域名加入 `CORS_ORIGINS`。这样更简单，但后端 API 对公网开放。
- 群星闪耀依赖 MySQL 与个人登录态，当前 Edge Function 白名单未包含 `/api/stars`；若要随站点发布，需要扩展代理路径并保证后端可访问 MySQL。
- 沙龙的按论文串行锁是进程内的：单进程 uvicorn 已满足本机使用；多 worker 或多实例部署需替换为 Redis / MySQL `GET_LOCK` 等分布式锁。站内余额是演示计费，未接入真实支付与对账。

## 历史验证记录（2026-11-20）

| 项目 | 结果 |
| --- | --- |
| 演示模式 UI（桌面 1440×1000 / 移动 390×844） | 通过：流式渲染、轨迹、表格、来源卡片、侧栏抽屉、无横向溢出 |
| 会话切换与刷新恢复 | 通过：两轮消息、来源、检索轨迹均可恢复 |
| 真实分支（OpenAI 兼容 mock，非 DeepSeek） | 通过：22 个 token 事件、工具调用、2 个来源、两轮上下文（模型侧消息数 6 → 8）、刷新后轨迹恢复 |
| Google Scholar 工具（mock Serper + mock DeepSeek 全链路） | 通过：24 项单元检查；`search_scholar` 工具调用、2 张来源卡片（出处/年份回填）、会话持久化；浏览器 UI 验证通过（顶栏检索源、轨迹标签、来源卡片）；真实 Serper 接口待 Key |
| 长期记忆（遗忘曲线 + 持久化） | 通过：单元检查（相似合并、相关检索、30 天衰减 R=0.08 判定淡忘、复习复活、重载持久化）；API 增删查复习；浏览器面板添加/复习/删除、活跃与淡忘分组、侧栏计数同步；后端重启后记忆保留 |
| 长期记忆两层注入 | 通过：画像层仅含知识基础/学习偏好且常驻（≤120 字）、情景层含兴趣/目标/进展/事实并仅注入方向相关问题（≤5 条 / ≤600 字）、会话主题参与检索（追问不丢方向）、无关情景不注入、类别衰减系数与进展 90 天过期生效 |
| 长期记忆自动抽取（DeepSeek） | 未验证：抽取逻辑已接入，等待 API Key 实测 |
| 记忆主题图谱（2026-11-25） | 通过：数据层 8 项离线检查（主题通道、相关主题 1 跳、替代过滤、置顶注入、抽取 topics/supersedes/topic_links、墓碑防重加、批量重建、JSON 容错）；API 增删改查/合并/连线/主题重命名 422 校验；浏览器实测 6 条记忆 / 5 主题 / 10 连线：2D 布局与筛选、点节点编辑、改文本与置顶、主题重命名保留别名、连线建立、3D 绘制与旋转、3D 点击打开编辑器；前端类型检查/构建通过 |
| 记忆编辑器移植到 Supabase（2026-11-29） | 待验证：需在 Supabase 执行 `0002_memory_graph.sql` 并连库实测；离线后端测试、前端类型检查与构建通过 |
| 上下文管理（归档 + 滚动摘要，2026-11-23） | 通过：59 项离线检查（38 项模块单测：估算/去重/归档/切点/降级/纪要渲染；21 项图级集成：工具循环→清单→归档→压缩→纪要注入、裁剪后工具调用配对完整）；真实 DeepSeek 长对话待 Key |
| DeepSeek 官方接口 | 未验证：等待你提供 API Key |
| Qoder Sites Edge 代理 | 未验证：未部署；本机未安装 Deno，未执行 `deno check` |
| 群星闪耀（2026-11-25） | 通过：MySQL 自动建表/种子；注册→登录→投稿→评审→收录→检索/筛选/排序；重复评审 409、作者自评 403、未登录访问个人库 401；浏览器实测视图切换、评审与收录、刷新后登录态保留；类型检查与生产构建通过 |
| 学术沙龙与会员计费（2026-11-25） | 通过：非会员发言 403；充值入会、余额展示、SSE 流式回复与按次扣费；客户端断流自动退款；低余额 8 并发恰好成功 2 次、余额归零；两会员同论文 4 并发全部回复且各扣 4 分；浏览器实测头像、沙龙、会员中心、充值、非会员门禁；类型检查与生产构建通过 |
| 论文详情双栏（2026-11-26） | 通过：1440 宽度下正文与右侧常驻沙龙双栏、沙龙内部滚动并自动跟随最新消息、登录态输入框可见；900 宽度回落为正文下方全宽沙龙；类型检查与生产构建通过 |
| 前端类型检查 / 生产构建 | 通过 |

真实分支的 mock 只验证了“LangGraph + ChatOpenAI 兼容协议 + 工具 + SSE + 前端”的链路，不证明 DeepSeek 账号、额度和网络可用性。

## 身份与持久化验证记录（2026-11-27）

| 项目 | 结果 |
| --- | --- |
| Supabase 用户表迁移与 RLS | 通过：六张业务表启用 RLS；两名临时用户实测互相不可见，测试账号已清理 |
| 会话/消息/记忆 repositories | 通过：owner 可读写，另一用户读不到；临时测试用户已清理 |
| 摘要与论文目录恢复 | 通过：新 repository 实例能从 Supabase 读回保存状态，测试用户已清理 |
| LangGraph checkpoint schema | 通过：应用当前安装包提供的官方 migrations 到版本 9；本机 Windows 策略阻止 psycopg 二进制扩展加载，因此 saver 运行时启动仍需在 Linux 部署环境确认 |
| 后端测试 | 通过：21 项；有 1 条 LangChain pending-deprecation warning |
| 前端 OTP、API token、登出清理 | 通过：9 项 Vitest，TypeScript typecheck 和 Vite production build 通过 |
| Supabase 邮件 OTP 实际收件 | 待验证：需要在 Supabase 配置邮件模板/SMTP 后，用真实邮箱完成一次登录 |
| Edge Function 测试 | 待验证：已添加 Deno tests，但本机没有 Deno runtime |
