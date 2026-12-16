# 变更记录

[English](CHANGELOG.md) · [简体中文](CHANGELOG.zh-CN.md)

记录本项目的显著变更。格式参考 [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)，版本遵循 [语义化版本](https://semver.org/)。

## [Unreleased]

## [1.16.2] - 2026-12-16

### 变更

- DeepSeek Harness 接入引导：README 补充安装 `dsh-dr-panda-mcp`、配置 MCP URL 与 Token、登记排查目标并开始只读排障的步骤；首次安装完成页、Token 创建成功页和「我的」新 Token 弹窗增加插件接入提示。

## [1.16.1] - 2026-12-04

### 修复

- `mysql_query` 不再把 strict 模式本来就会放行的语句标记成 `stats.relaxed_unbounded_shape=true`，也不再追加对应提示——例如 `SELECT 1`，或不带排序/去重/聚合的无 `WHERE` 查询。现在只标记「strict 下会被拒绝」的语句，返回包与复盘数据保持一致。

## [1.16.0] - 2026-12-04

### 新增

- MySQL 新增系统配置 `mysql_relax_unbounded_shape`（默认 `0`）。置为 `1` 后不再拒绝无 `WHERE` 的 `ORDER BY` / `GROUP BY` / `DISTINCT` / 聚合，改由会话级 `max_execution_time`、`sql_select_limit` 与每 target 并发上限兜底。每次切换都写入配置审计（记录操作人），`mysql_query` 用 `stats.relaxed_unbounded_shape` 与 `notes` 标记本次放行。
- `scripts/integration/check_max_execution_time.py`：在真实 MySQL 上证明会话 `max_execution_time` 真的会中断失控 SELECT（退出码 `0` 通过 / `1` 失败 / `2` 跳过）。
- `scripts/audit_metrics.py`：从审计表输出错误码分布、超时率与 P50/P95/P99 耗时。
- ADR 0001（`docs/zh-CN/adr/0001-mysql-shape-guard-relaxation.md`）记录决策、灰度门槛与回滚方式。

### 变更

- `EXPLAIN`（不含 `EXPLAIN ANALYZE`）不再被无界形状规则拦截：它只生成计划，不执行语句。
- `ORDER BY RAND()` 一律拒绝：必然全表扫描 + 全量排序，且没有合法的排查场景。

### 修复

- MySQL 错误码 `3024`（`max_execution_time` 超时）归类为 `UPSTREAM_TIMEOUT`，此前会落到 `UPSTREAM_UNAVAILABLE`。

## [1.15.0] - 2026-12-02

### 新增

- Redis target 新增 `allowed_dbs`（额外允许切换的 DB；留空=仅默认 `db`）。`redis_get` / `redis_scan` 支持可选 `db`，并按 target 授权范围校验。
- Redis 结果与 stats 增加实际 `db`；`redis_get` / `redis_scan` 空结果会说明查的是哪个 DB，以及如何切换。
- `redis_info` 回显当前连接 DB，并提示 `keyspace` 是服务端全局信息，不代表当前连接库。
- Redis 读操作的审计 summary 记录实际 `db`，复盘时能区分 `db0` 与 `db7`。

### 变更

- Redis 目标表单/列表 scope 同时展示默认 DB、可切换 DB 与 key 前缀。
- README（中/英）补充默认 DB / `allowed_dbs` 模型及 keyspace 说明。

### 修复

- 之前 Redis 空结果无法从工具输出或审计判断实际查了哪个 DB，容易被误读为“默认查 DB0”；现在显式回显。
- 不再需要从 `INFO keyspace` 反推当前 DB。

## [1.14.0] - 2026-12-02

### 新增

- 审计请求上下文字段（`client_ip`、`user_agent`、`token_id`、`returned`、`request_id`、`bytes`、`truncated`）与索引（迁移 `0016`），由日志、工具、认证和配置变更共享的同一请求上下文写入。
- 新增 `auth.login`、`auth.logout`、`auth.token_failed`、`target.probe` 审计事件；登录失败记录尝试用户名、来源 IP 与请求号，不记录口令。
- 审计页新增来源 IP、Token、请求号、返回条数、字节数、截断状态、近 90 天范围、高级筛选（请求号 / IP / 工具 / 仅看被拦截）、同请求事件与复制请求号。
- 日志统一脱敏 `accessToken`、Token、口令、密钥、Authorization/Cookie、JSON 凭据与 URL userinfo；`httpx`/`httpcore` 降到 WARNING。
- 可信代理支持 `DR_PANDA_TRUSTED_PROXIES`；只有可信来源的 `X-Forwarded-For` 才会成为 `client_ip`。
- CLS 查询超过 24h 单窗口时自动拆分（默认最多 3 段 / 总跨度 48h），合并去重并返回拆分元数据；分析查询与 context/offset 分页不拆分。
- Nacos v1 大配置改为截断返回 `truncated`/`bytes`/提示，不再报成上游不可用；v3 JSON 返回可操作的提升上限提示。
- 新增系统配置 `target_max_bytes_ceiling` 与 `cls_max_request_minutes`（迁移 `0017`），接入目标表单与 CLS 工具。

### 变更

- 审计详情结果卡改为全宽并折行长错误码；成功工具调用不再把 `-` 显示成错误码。
- `base.max_bytes` 允许目标配置到 10MB，并受系统上限约束；Nacos/CLS 上限改为可配置，不再硬编码。
- 生产环境英文缺翻译回退源文案并只告警一次；`DR_PANDA_I18N_STRICT=1` 保持 CI 严格。

### 修复

- 英文 `/targets` 因 `KeyError: missing English translation: 全部` 返回 500。
- 认证失败不再标成 “已拦截”；只有 guard/scope/token/限流错误使用拦截样式。
- 24.5h 等合法 CLS 查询不再被 24h 窗口硬拒，改为自动拆分；超过总跨度时给可操作错误。
- 超大 Nacos 配置与 CLS 窗口不再表现为泛化的上游失败。

### 迁移

- `0016_audit_context` 增加可空审计上下文字段与索引。
- `0017_query_limits` 写入 `target_max_bytes_ceiling` 与 `cls_max_request_minutes`。

## [1.13.0] - 2026-11-23

### 新增

- 可移植的 DrPanda MCP agent skill：`skills/dr-panda-mcp/SKILL.md`（规范 bundle 在 `.dsh/skills/dr-panda-mcp/`），包含 playbooks、连接器规则、错误恢复、结果处理、安全规则与示例。
- 宿主入口：DeepSeek Harness 的 filesystem skill 自动发现、Cursor 项目规则、给 Codex 等客户端的 `AGENTS.md`。
- `scripts/check_skill.py` 与 `tests/test_skill.py` 在 CI 和 pre-commit 中校验工具名、引用、密钥、README/Cursor 入口与 skill 体积。
- 贡献者工具：`pre-commit`（ruff；改 `README.md` 时自动重生 `README.pypi.md`；改 `alembic/versions/` 时提醒跑 DB setup）。
- CI 在 docs job 发现 PyPI README 过期时上传期望的 `README.pypi.md` artifact。

### 变更

- README、README.zh-CN、docs 索引与 CONTRIBUTING 补充 agent skill 及其校验说明。
- 1.13.0 发布：README 补充 skill bundle、宿主加载与契约；部署示例和 `setup.sh` 默认版本改为 1.13.0；安全支持矩阵更新。
- CONTRIBUTING / PR 模板补充 README.pypi 同步，以及 migration 与 DB setup 检查约定。

## [1.12.0] - 2026-11-10

### 新增

- 目标表单「可用能力」面板：列出 MCP 工具与协议提示；默认勾选；通过 `enabled_tools` 仅可收紧保存。
- 高风险只读开关（`allow_processlist`、`allow_console`）并入同一面板（默认关闭）。
- `systems_status` 返回每个目标的 `capabilities`；目标列表展示已启用工具数。
- `run_tool` 拒绝未启用工具，并附带可行动的 `allowed: …` 提示。

## [1.11.0] - 2026-11-10

### 新增

- `ScopeDenied` / `InvalidArgument` 错误附带 `allowed: …` 与可行动 hint。
- 按类型的默认 `max_bytes`：新建 Nacos / Jenkins 目标默认为 1MB。
- Nacos 列表 HTTP 预算（`list_http_max_bytes`），避免上游 pageItems 带 content 时被结果包络上限单独卡死。
- CLS `from`/`to` 年份边界校验（2000–2100），在外呼前拒绝非法时间。
- Jenkins `jenkins_job` 返回 `last_failed_build` / `last_successful_build`。
- 审计表增加 `tool`、`elapsed_ms`、`error_code`（迁移 `0015`），便于按工具统计调用。

### 变更

- README（中/英）重排：目录、39 工具 / 10 类组件、排障 AI 提示专节。
- 服务说明与 prompt 统一为十类排查组件；补充 Jenkins / Nacos 用法指引。

### 修复

- Nacos 配置/服务列表在上游响应内嵌 content 时，不再轻易因 target `max_bytes` 失败。

## [1.10.0] - 2026-11-10

### 修复

- 管理员目标列表「清除筛选」不再误跳到概览页，留在 `/targets`。

### 变更

- 下拉选项改为可读标签（Nacos 范围/API 版本、Mongo 认证方式）。
- 类型选择卡片展示简短能力说明。
- Nacos 白名单字段仅在「仅白名单」时显示；v3 + 全部给出行内警告。
- Jenkins「允许读取构建日志」移到授权范围区。
- 目标列表授权范围可展开查看明细。
- 探活门闸文案明确：仅改授权范围无需重测。
- 概览空态增加「去登记目标 / 去生成 Token」入口。
- MCP 地址与独立 Token 页支持复制；审计筛选下拉变更即提交。

## [1.9.1] - 2026-11-10

### 修复

- Nacos 连接器门面补齐：`nacos_configs` / `nacos_config` / `nacos_services` / `nacos_instances` 不再运行时 `AttributeError`。
- MySQL 空 `allowed_dbs` 按表单说明回落到「仅 default_db」。
- Nacos 表单校验与连接器遗留默认对齐；`api_version=v3` 时禁止 `data_scope`/`service_scope=all`。
- 目标列表 endpoint/scope 摘要覆盖 Nacos 与 Jenkins；这两类仅改范围时跳过探活。

### 变更

- Jenkins 工具改为走 connector 门面（与其他组件一致）。
- 新增契约测试：tools 的 `connector.*` 调用必须存在于真实 connector。

## [1.9.0] - 2026-11-10

### 新增

- Nacos 新增 `data_scope` / `service_scope`，支持 `all` 或 `selected`。
- 新建 Nacos 目标默认 `all`（仍限定在授权的 namespace/group 内）；已有目标缺少 mode 时保持 `selected`。
- 多 namespace/group 的 Nacos 探活会选择可用范围，不再报 `namespace is required`。
- v1 配置/服务列表支持 all；Nacos 3 的 all 列表限制会明确报错。

## [1.8.0] - 2026-11-09

### 新增

- target 级 `operator_notes`（最多 512 字符），由 `systems_status` 和具体工具结果完整返回。
- 明确为 advisory：不改变授权范围、只读规则或闸门判断。
- 网页字段、长度校验和密钥填写警告；迁移新增 `targets.operator_notes`。

### 验证

- 覆盖 store 创建/读取/更新、长度限制、迁移、`systems_status` 和工具包络。

## [1.7.0] - 2026-11-09

### 新增

- 新增只读 `jenkins` 目标类型，通过 Jenkins REST API 接入。
- 支持 Job、Job 详情、最近构建、构建详情、截断日志、节点和队列。
- 支持 API Token、TLS CA、Job/节点精确 allowlist、可选日志访问和构建/日志大小限制。
- 完成 Jenkins 2.541.3 真实 Docker 验证（Basic Auth、API Token、Job、构建、日志、节点、队列）。

## [1.6.0] - 2026-11-09

### 新增

- 通过 v3 client 适配层支持 Nacos 3.x；v1/v3 端点自动选择，也可用 `api_version` 指定。
- 支持 v3 配置读取、基于 scope 的配置列表、基于 scope 的服务列表和 v3 实例发现。
- 新增 `api_version`（`auto` / `v1` / `v3`）目标选项。
- 新增 Nacos 3.0.2 Docker 验证与 Nacos 2.2.3 回归。

## [1.5.1] - 2026-11-09

### 修复

- Nacos accessToken 缓存不再超过服务端短 TTL；刷新余量不会超过 token 实际寿命。

### 验证

- Nacos 2.2.3 认证：默认用户、自定义用户、namespace/group ACL、错误密码分类。
- Nacos 1.4.2 认证。
- TLS 终止 + Nacos 认证。
- Nacos 3.0.2 的 v3 认证/API 差异；当前 v1 连接器明确不支持 v3。

## [1.5.0] - 2026-11-09

### 新增

- 新增只读 `nacos` 目标类型：通过 Nacos OpenAPI 查询配置元数据/内容、服务列表和实例发现。
- 授权范围：`allowed_namespaces`、`allowed_groups`、`allowed_data_ids`、`allowed_services`；dataId/服务范围为空时拒绝读取。
- 支持 Nacos username/password 登录、accessToken 缓存、TLS CA 和探活。
- `systems_status`、网页表单和 MCP 指令同步暴露 Nacos scope。
- 新增 Docker Nacos 2.2.3 真实联调记录和 E2E 清单项。

## [1.4.0] - 2026-11-08

### 新增

- CLS 表单校验要求 `日志集ID/日志主题ID`（UUID）；友好主题名在保存时拒绝。
- CLS 探活在 `DescribeLogsets` 之后，对每个授权主题做一次 1 分钟窗的 `SearchLog`。
- `cls_search` 支持分析查询（`| SELECT`），返回 `stats.mode` / `stats.next_context`，并新增可选参数 `sort`、`context`、`merge_packages`、`compact`。
- 宽时间窗（desc 且 >2 小时）的 `cls_search` 会在 notes 提示 newest-first，引导 Agent 收窄到故障时刻。
- 工具 annotations 补充 `destructiveHint=false`、`idempotentHint=true`、`openWorldHint=true`。
- 真实上游 E2E 清单：`docs/zh-CN/verify/upstream-e2e-checklist.md`。

### 变更

- MCP `SERVER_INSTRUCTIONS` 与 CLS 工具文档写明 TopicId UUID、窄窗、用 `context` 翻页、以及 analysis 模式。
- `systems_status` notes 提醒 CLS `allowed_topics` 为 UUID 对。
- `INTERNAL` 工具错误（含 `systems_status`）向 Agent 带回脱敏后的短异常信息。

## [1.3.3] - 2026-11-08

### 修复

- CLS `SearchLog` 结果正文改为优先读取 `LogJson`/`RawLog`；此前只读 `Log`/`Content`，导致 `cls_search` 返回空 `content`。

## [1.3.2] - 2026-11-08

### 修复

- CLS 检索结果里的 `Time`/`BTime` 若为毫秒时间戳，先换算成秒再格式化；此前 `datetime.fromtimestamp` 会因年份越界抛 `ValueError`，表现为 `cls_search` 内部错误。

## [1.3.1] - 2026-11-08

### 修复

- CLS `SearchLog` 的 `From`/`To` 改为毫秒时间戳，符合腾讯云 API 契约；此前传秒会被解释为 1970 年，导致检索永远 0 条。
- 更新 CLS fake SDK 与回归断言，校验 13 位毫秒请求值。

## [1.3.0] - 2026-11-08

### 新增

- `systems_status` 的目标行新增非敏感 `scope`，包含该类型授权的 selector：
  - MySQL/Mongo：`allowed_dbs`、`default_db`
  - Elasticsearch：`allowed_indices`
  - Redis：`key_prefix`
  - RabbitMQ：`allowed_vhosts`
  - Kafka/CLS：`allowed_topics`
  - GitLab：`allowed_projects`
- MCP 服务器说明与排查提示词要求使用 `scope` 中的值选择库/索引/主题/vhost/项目/key。

## [1.2.5] - 2026-11-07

### 修复

- CLS 客户端不再向 `ClsClient` 传入 SDK 不支持的 `timeout` 参数，改为通过 `ClientProfile`/`HttpProfile.reqTimeout` 设置，兼容当前腾讯云 SDK。
- CLS 探测/搜索/上下文读取的客户端初始化错误统一包装为上游失败，并保留异常类型与信息。
- CLS 表单增加地域示例提示（`ap-shanghai`）。

## [1.2.4] - 2026-11-07

### 修复

- HTTP 连接器收到 `Content-Encoding: gzip` 响应（典型为 Elasticsearch）时，httpx 已解压一次，重建 `httpx.Response` 时又按原响应头解压第二次，报 `Error -3 while decompressing data: incorrect header check`。
- 重建响应时移除 `content-encoding`、`content-length`、`transfer-encoding`，保留已解码内容和其它响应头。
- 新增 `stream_http` 与 Elasticsearch ping 的 gzip 回归测试。

## [1.2.3] - 2026-11-07

### 修复

- 目标表单的“安装客户端”按钮错误地从外部隐藏表单查找，导致 `doInstall()` 提前返回、没有发请求；现在从主表单查找按钮。

## [1.2.2] - 2026-11-07

### 修复

- `setup.sh service` 在写 unit 前确保把当前 `uv` 复制到 `/usr/local/bin`，包括 `uv` 只在 `/root/.local/bin` 的情况。

## [1.2.1] - 2026-11-07

### 修复

- systemd 沙箱下无法使用一键客户端安装：服务 PATH 中没有 `uv`、没有可写 uv cache，且 `ProtectSystem=strict` 阻止写 `.venv`。
- 新生成的 unit 会把 `uv` 安装到 `/usr/local/bin`，把 `UV_CACHE_DIR` 放到 `data/`，并只放行已有 `.venv`/`uv.lock` 的写入。

## [1.2.0] - 2026-11-07

### 新增

- 新建/编辑目标表单复用列表页的一键客户端安装，覆盖 `mysql`、`mongo`、`redis`、`kafka`、`cls` 所有可选客户端。
- probe 响应增加结构化 `install_extra`；表单显示安装按钮，安装后自动重新测试连接。
- 新增 `POST /targets/install-client` 接口，仅接受目标类型，服务端推导固定 extra，用于未保存表单。
- 安装失败展示业务错误，不再把原始 `uv sync` 命令暴露给页面。

## [1.1.3] - 2026-11-07

### 修复

- 未登录时登录页语言/主题切换被鉴权拦截，跳转成 `/login?next=/language`；登录后浏览器 GET `/language` 返回 405。
- `/language` 和 `/theme` 改为公开的 Cookie-only 路由。
- 登录 `next` 不再接受 POST-only 路由，未登录的非 GET 请求不保留 POST 路径作为登录后落点。

## [1.1.2] - 2026-11-07

### 修复

- MySQL 迁移 0007 的 `batch.alter_column` 因 MySQL 要求提供现有列类型而失败；现在传入 `existing_type` 和 `existing_nullable`。
- 新增真实 MySQL/PostgreSQL 首次安装集成检查：完整 SetupApp 流程、页面、schema 校验和幂等迁移。
- CI 增加 MySQL 8.0 / PostgreSQL 16 service container 任务。

## [1.1.1] - 2026-11-07

### 修复

- MySQL 首次安装迁移在 `0007_environments` 中因 `key` 是 MySQL 保留字而失败；迁移改用 SQLAlchemy 表达式，由方言自动引用标识符。
- 新增 MySQL 方言下的环境查询/插入编译回归测试。

## [1.1.0] - 2026-11-06

### 新增

- 部署脚本 `scripts/setup.sh`：`check`、`install`、`service`、`start`、`status`、`upgrade`。
- source（`git + uv sync`）与 PyPI（`uv tool install`）两种安装方式。
- 专用 `drpanda` 用户的 systemd 服务、沙箱配置与健康检查启动。
- Python 自动选择（优先系统 >=3.11，fallback 到共享 `/opt/uv-python`）、生产 `--no-dev`、可选 PyPI/Python 镜像。
- 安装前后检查解释器可访问性、服务用户执行权限和 systemd unit 合法性。

### 变更

- 仓库从 `DrPanda` 重命名为 `dr-panda-mcp`，与包名/CLI 对齐。
- 文档默认英文在 `docs/`，中文在 `docs/zh-CN/`。

### 修复

- systemd unit 的路径指令不再使用引号。
- 服务启动失败不再被误报为安装成功。

## [1.0.0] - 2026-11-06

### 新增

- 面向 MySQL、MongoDB、Elasticsearch、Redis、GitLab、RabbitMQ、Kafka、CLS 的只读 MCP 服务。
- 配置台：目标登记、连接测试、加密密钥、环境与 MCP Token 管理。
- 首次安装向导、登录 Session、CSRF、登录失败锁定与 MCP Bearer Token。
- 审计日志：结果/失败详情、筛选与保留期清理。
- 系统配置：新建目标默认值、并发、审计维护、Session/Token 限制、备份保留。
- 自动加载 `./.env`，严格校验权限与格式，真实环境变量优先。
- 界面、MCP、CLI 与文档默认英文；中文文档在 `docs/zh-CN/`。
- GitHub 开源文档：双语 README、贡献/安全/行为准则、Issue/PR 模板与 CI。

### 安全

- 绝对只读闸门 + 危险/高开销规则 + 目标范围限制。
- 目标密钥加密保存，MCP Token 只存哈希；日志与审计不出现凭证。
- 可配置 Cookie Secure 策略与可选 `/mcp` Host 白名单。

### 说明

- Kafka、CLS、GitLab 工具已实现并有单测，但未用真实上游做端到端验收。
- 反向代理后的 HTTPS/TLS 部署仍需按环境自行验收。
