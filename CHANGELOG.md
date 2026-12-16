# Changelog

[English](CHANGELOG.md) · [简体中文](CHANGELOG.zh-CN.md)

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.16.2] - 2026-12-16

### Changed

- DeepSeek Harness onboarding: README now walks through installing `dsh-dr-panda-mcp`, configuring the MCP URL and token, registering targets, and starting read-only troubleshooting. The setup completion page, token-created page, and new-token dialog now remind users how to connect the plugin.

## [1.16.1] - 2026-12-04

### Fixed

- `mysql_query` no longer reports `stats.relaxed_unbounded_shape=true`, nor adds the matching note, for statements the strict guard would have allowed anyway — for example `SELECT 1` or a no-`WHERE` `SELECT` without sort/group/dedup/aggregate. Only statements the strict rule would have rejected are marked, so the envelope and audit-based reviews stay accurate.

## [1.16.0] - 2026-12-04

### Added

- MySQL: new system setting `mysql_relax_unbounded_shape` (default `0`). Set it to `1` to stop rejecting `ORDER BY` / `GROUP BY` / `DISTINCT` / aggregates without `WHERE`; the session `max_execution_time`, `sql_select_limit` and the per-target concurrency limit become the guard rails. Every switch change is recorded in the settings audit trail, and `mysql_query` marks a relaxed call with `stats.relaxed_unbounded_shape` plus a note.
- `scripts/integration/check_max_execution_time.py` proves on a real MySQL that the session `max_execution_time` interrupts a runaway `SELECT` (exit `0` pass / `1` fail / `2` skip).
- `scripts/audit_metrics.py` prints error-code distribution, timeout rate and P50/P95/P99 latency from the audit table.
- ADR 0001 (`docs/zh-CN/adr/0001-mysql-shape-guard-relaxation.md`) records the decision, rollout gates and rollback.

### Changed

- `EXPLAIN` (not `EXPLAIN ANALYZE`) is no longer blocked by the unbounded-shape rules: it only builds a plan and never executes the statement.
- `ORDER BY RAND()` is always rejected: it forces a full scan and a full sort, and has no legitimate troubleshooting use.

### Fixed

- MySQL error `3024` (`max_execution_time` exceeded) is classified as `UPSTREAM_TIMEOUT` instead of `UPSTREAM_UNAVAILABLE`.

## [1.15.0] - 2026-12-02

### Added

- Redis targets gain `allowed_dbs` (additional switchable DBs; empty means the default `db` only). `redis_get` and `redis_scan` accept an optional `db`, validated against the target's authorized DBs.
- Redis results and stats now include the resolved `db`; empty `redis_get` / `redis_scan` results explain which DB was checked and how to switch.
- `redis_info` reports the current connection DB and notes that its `keyspace` output is server-wide, not the selected DB.
- Audit summaries for Redis reads include the resolved `db`, so post-incident reviews can distinguish `db0` from `db7`.

### Changed

- Redis target form/list scope shows the default DB and switchable DBs alongside the key prefix.
- README (EN/ZH) documents the default DB / `allowed_dbs` model and the keyspace caveat.

### Fixed

- Redis empty results could be misread as "the tool queried DB0" because neither the result nor the audit recorded the selected DB. The current DB is now explicit.
- Redis analysis no longer has to infer the DB from `INFO keyspace`.

## [1.14.0] - 2026-12-02

### Added

- Audit request-context columns (`client_ip`, `user_agent`, `token_id`, `returned`, `request_id`, `bytes`, `truncated`) and indexes (migration `0016`), populated from one request context shared by logs, tools, auth and config changes.
- `auth.login`, `auth.logout`, `auth.token_failed` and `target.probe` audit events; failed logins record the attempted username, source IP and request id without the password.
- Audit page: source IP, token, request id, returned rows, bytes, truncation, 90-day range, advanced filters (request id / IP / tool / blocked-only), same-request events and copy-request-id.
- Log redaction for `accessToken`, tokens, passwords, secrets, Authorization/Cookie headers, JSON credentials and URL userinfo; `httpx`/`httpcore` reduced to WARNING.
- Trusted-proxy support via `DR_PANDA_TRUSTED_PROXIES`; only trusted `X-Forwarded-For` values become `client_ip`.
- CLS search auto-splits ranges wider than one 24h window (up to 3 windows / 48h by default) and returns merged, deduplicated rows with split metadata; analysis queries and context/offset paging are not split.
- Nacos v1 config reads truncate oversized content with `truncated`/`bytes`/notes instead of failing as upstream-unavailable; v3 JSON gives an actionable limit error.
- Settings `target_max_bytes_ceiling` and `cls_max_request_minutes` (migration `0017`), wired into the target form and CLS tool.

### Changed

- Audit page result card is full-width and wraps long error codes; successful tool calls no longer show a dash as an error code.
- `base.max_bytes` now permits target limits up to 10MB, bounded by the system ceiling; Nacos/CLS limits are configurable instead of hard-coded.
- Missing English translations fall back to the source text in production and log once; `DR_PANDA_I18N_STRICT=1` keeps CI strict.

### Fixed

- English `/targets` raised `KeyError: missing English translation: 全部` and returned 500.
- Auth failures are no longer labeled "blocked"; only guard/scope/token/rate-limit errors use the blocked style.
- CLS 24h rejection for legitimate 24.5h searches is replaced with automatic splitting and an actionable error when the range is too wide.
- Oversized Nacos configs and CLS windows no longer surface as generic upstream failures.

### Migrations

- `0016_audit_context` adds nullable audit context/result columns and indexes.
- `0017_query_limits` seeds `target_max_bytes_ceiling` and `cls_max_request_minutes`.

## [1.13.0] - 2026-11-23

### Added

- Portable DrPanda MCP agent skill at `skills/dr-panda-mcp/SKILL.md` (canonical bundle under `.dsh/skills/dr-panda-mcp/`) with playbooks, connector rules, error recovery, result handling, security rules and examples.
- Host entry points: DeepSeek Harness filesystem skill discovery, a Cursor project rule, and `AGENTS.md` for Codex and other clients.
- `scripts/check_skill.py` and `tests/test_skill.py` validate tool names, references, secrets, README/Cursor links and skill size in CI and pre-commit.
- Contributor tooling: `pre-commit` (ruff + auto-regenerate `README.pypi.md` when `README.md` changes; reminder when `alembic/versions/` changes).
- CI uploads an expected `README.pypi.md` artifact when the docs job detects a stale PyPI README.

### Changed

- README, README.zh-CN, docs index and CONTRIBUTING document the agent skill and its validation.
- Release 1.13.0: README describes the skill bundle, host loading and contract; deployment examples and the `setup.sh` default use 1.13.0; the security support matrix is current.
- CONTRIBUTING / PR template document README.pypi sync and migration + DB setup check expectations.

## [1.12.0] - 2026-11-10

### Added

- Target form **Available capabilities** panel: list MCP tools with protocol hints; default-checked; saveable narrow-only via `enabled_tools`.
- Risk opt-ins (`allow_processlist`, `allow_console`) live in the same panel (default off).
- `systems_status` returns per-target `capabilities`; target list shows enabled/total tools.
- `run_tool` rejects disabled tools with actionable `allowed: …` guidance.

## [1.11.0] - 2026-11-10

### Added

- Actionable `ScopeDenied` / `InvalidArgument` messages with `allowed: …` and recovery hints.
- Per-type default `max_bytes`: new Nacos and Jenkins targets default to 1MB.
- Nacos list HTTP budget via `list_http_max_bytes` so config/service listing is not capped by the smaller result envelope alone.
- CLS `from`/`to` year bounds (2000–2100) before the upstream call.
- Jenkins `jenkins_job` returns `last_failed_build` and `last_successful_build`.
- Audit columns `tool`, `elapsed_ms`, `error_code` (migration `0015`) for queryable call analytics.

### Changed

- README (EN/ZH) rewritten for faster scanning: contents table, 39 tools / 10 components, and an AI troubleshooting tips section.
- Server copy and prompts refer to ten investigation components; Jenkins/Nacos guidance updated.

### Fixed

- Nacos config/service list calls that previously failed at the target `max_bytes` when upstream pages embedded full content.

## [1.10.0] - 2026-11-10

### Fixed

- Admin target list "clear filters" now stays on `/targets` instead of jumping to overview.

### Changed

- Select options show localized labels (Nacos scope/API version, Mongo auth mode).
- Type picker cards show the short capability note.
- Nacos whitelist fields hide unless scope mode is "selected"; v3 + all shows an inline warning.
- Jenkins "allow console logs" moved into the authorization scope section.
- Target list scope column expands to show detailed allowlists.
- Probe gate copy clarifies that scope-only edits do not need a retest.
- Overview empty state adds CTAs to register targets / create a token.
- MCP endpoint and standalone token page gain copy buttons; audit filter selects auto-submit.

## [1.9.1] - 2026-11-10

### Fixed

- Nacos connector facade: `nacos_configs` / `nacos_config` / `nacos_services` / `nacos_instances` no longer raise `AttributeError` at runtime.
- MySQL empty `allowed_dbs` now means "default_db only", matching the web form help text.
- Nacos form validation aligns legacy missing scope modes with connector defaults; `api_version=v3` rejects `data_scope`/`service_scope=all`.
- Target list endpoint/scope summaries now cover Nacos and Jenkins; scope-only edits skip probe for those types.

### Changed

- Jenkins tools now call connector facades (`connector.jobs(...)` etc.), matching the other connectors.
- Added a contract test so tools `connector.*` calls must exist on real connectors.

## [1.9.0] - 2026-11-10

### Added

- Nacos `data_scope` and `service_scope` modes: `all` or `selected`.
- New Nacos targets default to `all` within authorized namespaces/groups; legacy targets without a mode remain `selected`.
- Multi-namespace/group Nacos probes now select an authorized scope instead of failing with "namespace is required".
- v1 config/service listing supports all-scope mode; Nacos 3 all-scope listing reports its OpenAPI limitation explicitly.

## [1.8.0] - 2026-11-09

### Added

- Per-target `operator_notes` (up to 512 characters), exposed in full by `systems_status` and target-specific tool results.
- Advisory-only semantics: notes never change authorization scope, read-only rules, or guard decisions.
- Web form field with length validation and secret-handling warning; migration adds `targets.operator_notes`.

### Verified

- Store create/get/update, bounded length validation, migration, `systems_status`, and tool envelope coverage.

## [1.7.0] - 2026-11-09

### Added

- New read-only `jenkins` target type using the Jenkins REST API.
- Tools for jobs, job details, recent builds, build details, bounded console logs, nodes and queue.
- API token authentication, TLS CA, exact job/node allowlists, optional console access and bounded build/log sizes.
- Real Jenkins 2.541.3 Docker verification (Basic auth, API token, job, build, console, node, queue).

## [1.6.0] - 2026-11-09

### Added

- Nacos 3.x support through a v3 client adapter; v1 and v3 endpoints are selected automatically or via `api_version`.
- v3 config reads, scope-derived config listing, scope-derived service listing and v3 instance discovery.
- `api_version` (`auto` / `v1` / `v3`) target option.
- Nacos 3.0.2 Docker verification and Nacos 2.2.3 regression coverage.

## [1.5.1] - 2026-11-09

### Fixed

- Nacos accessToken caching no longer exceeds short server TTLs; the refresh margin is capped below the issued token lifetime.

### Verified

- Nacos 2.2.3 auth: default and custom users, namespace/group ACL, wrong-password classification.
- Nacos 1.4.2 auth.
- TLS termination + Nacos auth.
- Nacos 3.0.2 v3 auth/API differences; v3 is documented as unsupported by the current v1 connector.

## [1.5.0] - 2026-11-09

### Added

- New read-only `nacos` target type: config metadata/content, service list and instance discovery through Nacos OpenAPI.
- Scope is expressed as `allowed_namespaces`, `allowed_groups`, `allowed_data_ids` and `allowed_services`; empty data/service scopes deny access.
- Nacos username/password login, accessToken caching, TLS CA and health probe support.
- `systems_status`, the web form and MCP instructions expose the Nacos scope.
- Real Docker Nacos 2.2.3 integration verification and E2E checklist entries.

## [1.4.0] - 2026-11-08

### Added

- CLS form validation requires `logsetId/topicId` UUIDs; friendly topic names are rejected at save time.
- CLS probe now runs a one-minute `SearchLog` against each authorized topic after `DescribeLogsets`.
- `cls_search` supports analysis queries (`| SELECT`), returns `stats.mode` / `stats.next_context`, and accepts optional `sort`, `context`, `merge_packages`, and `compact`.
- Wide-window `cls_search` (desc, >2h) adds a newest-first note so agents shrink the window around an incident time.
- Tool annotations now include `destructiveHint=false`, `idempotentHint=true`, and `openWorldHint=true`.
- Upstream E2E checklist: `docs/zh-CN/verify/upstream-e2e-checklist.md`.

### Changed

- MCP `SERVER_INSTRUCTIONS` and CLS tool docs spell out TopicId UUIDs, narrow windows, paging via `context`, and analysis mode.
- `systems_status` notes remind that CLS `allowed_topics` are UUID pairs.
- `INTERNAL` tool errors (including `systems_status`) now include a short redacted exception message for agents.

## [1.3.3] - 2026-11-08

### Fixed

- CLS `SearchLog` result content now prefers `LogJson`/`RawLog`. Reading only `Log`/`Content` left `cls_search` rows with empty `content`.

## [1.3.2] - 2026-11-08

### Fixed

- CLS search result `Time`/`BTime` values in milliseconds are converted to seconds before formatting. Previously `datetime.fromtimestamp` overflowed and `cls_search` failed with an internal `ValueError`.

## [1.3.1] - 2026-11-08

### Fixed

- CLS `SearchLog` now sends `From`/`To` as Unix timestamps in milliseconds, matching the Tencent Cloud API contract. The previous seconds values were interpreted as 1970 and returned zero logs.
- Updated the fake CLS SDK and regression assertion for the 13-digit millisecond request values.

## [1.3.0] - 2026-11-08

### Added

- `systems_status` target rows now include a non-secret `scope` object with authorized selectors:
  - MySQL/Mongo: `allowed_dbs`, `default_db`
  - Elasticsearch: `allowed_indices`
  - Redis: `key_prefix`
  - RabbitMQ: `allowed_vhosts`
  - Kafka/CLS: `allowed_topics`
  - GitLab: `allowed_projects`
- MCP instructions and the investigation prompt now require using scope values when choosing database/index/topic/vhost/project/key arguments.

## [1.2.5] - 2026-11-07

### Fixed

- CLS client construction no longer passes the unsupported `timeout` keyword to `ClsClient`; it configures `HttpProfile.reqTimeout` through `ClientProfile`, compatible with the current Tencent Cloud SDK.
- CLS probe/search/context initialization errors are wrapped as upstream failures with the exception type and message.
- Added the Tencent region example hint (`ap-shanghai`) to the CLS form.

## [1.2.4] - 2026-11-07

### Fixed

- HTTP connector responses with `Content-Encoding: gzip` (notably Elasticsearch) were decompressed by httpx and then decompressed again when the sanitized `httpx.Response` was rebuilt, producing `Error -3 while decompressing data: incorrect header check`.
- The sanitized response now drops `content-encoding`, `content-length`, and `transfer-encoding`, while preserving decoded content and other headers.
- Added gzip regression coverage for `stream_http` and Elasticsearch ping.

## [1.2.3] - 2026-11-07

### Fixed

- The target form's Install client button was bound to the external hidden install form's button lookup, so `doInstall()` returned early and no request was sent. The button is now looked up from the main form.

## [1.2.2] - 2026-11-07

### Fixed

- `setup.sh service` now ensures the current `uv` binary is copied to `/usr/local/bin` before writing the unit, including when `uv` is only under `/root/.local/bin`.

## [1.2.1] - 2026-11-07

### Fixed

- One-click client installation could not run from the hardened systemd service: the service did not have `uv` on PATH, had no writable uv cache, and `ProtectSystem=strict` blocked `.venv` updates.
- The generated unit now copies `uv` to `/usr/local/bin`, sets `UV_CACHE_DIR` under `data/`, and allows writes to the existing `.venv`/`uv.lock` only.

## [1.2.0] - 2026-11-07

### Added

- New/edit target forms now offer the same one-click client installation as the target list, for every optional target client (`mysql`, `mongo`, `redis`, `kafka`, `cls`).
- Probe responses expose a structured `install_extra`; the form shows an install action, installs the fixed extra, and automatically retries the connection.
- New `POST /targets/install-client` endpoint for unsaved target forms; it accepts only a target type and derives the fixed extra server-side.
- Install failures are surfaced without exposing the raw `uv sync` command.

## [1.1.3] - 2026-11-07

### Fixed

- Login page language/theme switches were blocked by authentication when logged out, redirecting to `/login?next=/language`; after login the browser then issued `GET /language` and received 405.
- `/language` and `/theme` are now public cookie-only routes.
- Login `next` no longer accepts POST-only routes, and unauthenticated non-GET requests do not preserve their POST path as the post-login landing page.

## [1.1.2] - 2026-11-07

### Fixed

- MySQL migration 0007 failed at `batch.alter_column` because MySQL requires the existing column type for `CHANGE/MODIFY COLUMN`. The migration now passes `existing_type` and `existing_nullable`.
- Added a real MySQL/PostgreSQL first-install integration check that runs the full SetupApp flow, pages, schema checks and an idempotent re-migration.
- Added a CI job with MySQL 8.0 and PostgreSQL 16 service containers.

## [1.1.1] - 2026-11-07

### Fixed

- MySQL first-install migration failed because `key` is a reserved word in migration `0007_environments`. The migration now uses SQLAlchemy expressions, so identifiers are quoted per dialect.
- Added regression tests that compile the environment lookup/insert for the MySQL dialect.

## [1.1.0] - 2026-11-06

### Added

- Deployment helper `scripts/setup.sh` with `check`, `install`, `service`, `start`, `status` and `upgrade`.
- Source (`git + uv sync`) and PyPI (`uv tool install`) installation methods.
- systemd unit for a dedicated `drpanda` user, with sandboxing and health-checked startup.
- Automatic Python selection (system Python >=3.11 first; shared `/opt/uv-python` fallback), `--no-dev` production installs, and optional PyPI/python mirrors.
- Preflight and post-install checks for interpreter accessibility, service-user execution and systemd unit validity.

### Changed

- Repository renamed from `DrPanda` to `dr-panda-mcp` for consistency with the package and CLI.
- Documentation defaults to English under `docs/`; Chinese docs live under `docs/zh-CN/`.

### Fixed

- systemd unit path directives no longer use quotes.
- Service startup failures are reported instead of being treated as success.

## [1.0.0] - 2026-11-06

### Added

- Read-only MCP service for MySQL, MongoDB, Elasticsearch, Redis, GitLab, RabbitMQ, Kafka and CLS.
- Web console for target registration, connection tests, encrypted secrets, environments and MCP tokens.
- First-run setup wizard, login sessions, CSRF protection, login lockout and MCP bearer tokens.
- Audit log with outcome/failure details, filters and retention cleanup.
- System settings for target defaults, concurrency, audit maintenance, session/token limits and backup retention.
- Automatic loading of `./.env`, strict permission/format validation and environment-variable precedence.
- English is the default language for the web UI, MCP, CLI and documentation; Chinese docs live under `docs/zh-CN/`.
- GitHub open-source documentation: bilingual README, contribution/security/conduct policies, issue/PR templates and CI.

### Security

- Absolute read-only guards plus dangerous/high-cost operation rules; target scope limits.
- Encrypted target secrets and hashed MCP tokens; no credentials in logs or audit.
- Configurable Cookie Secure policy and optional MCP host allowlist.

### Notes

- Kafka, CLS and GitLab tools are implemented and unit-tested but not end-to-end verified against real upstreams.
- Reverse-proxy HTTPS/TLS deployment still requires environment-specific validation.
