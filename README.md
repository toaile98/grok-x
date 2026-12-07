# grok-x

Hệ thống AI autonomous cho tài khoản X (Twitter), xây dựng greenfield trong repo này theo blueprint **Grok Autonomous X Account AI Technology Blueprint v1.0**.

> **Phase 5 (dashboard + analytics):** FastAPI-served minimal dashboard + APIs for Overview / Agents / Drafts / Queue / Settings. Analytics tách **actual** vs **estimated** — không claim monetization giả. **`AUTO_PUBLISH_ENABLED=false` mặc định**.

## Stack

| Layer | Technology |
|---|---|
| API | Python 3.12 + FastAPI |
| Dashboard | Static UI served by FastAPI (`frontend/`) |
| Orchestration | LangGraph (skeleton) |
| DB | PostgreSQL |
| Queue/cache | Redis |
| Workers | Celery worker + beat |
| Deploy | Docker Compose |

Repo độc lập — không kế thừa `grok-bingx` hay `crypto-signal-agent`.

## Cấu trúc

```text
backend/
  main.py, config.py
  agents/          # Research, Content, Quality wired; Publisher flag-gated
  orchestrator/    # LangGraph skeleton + research→draft helper
  integrations/    # grok_client + x_client (credentials from env only)
  models/          # SQLAlchemy entities
  services/        # research, content, quality, publishing, queue, scheduler, safety, dashboard, analytics
  schemas/         # Pydantic request/response models
  api/             # health, research, content, pipeline, quality, publishing, dashboard, agents, analytics
  workers/         # Celery app, tasks (queue process + scheduler tick)
frontend/          # Minimal dashboard (Overview, Agents, Drafts, Queue, Settings)
database/
  migrations/      # Alembic
deployment/
  Dockerfile
  docker-compose.yml
tests/
```

## Feature flags an toàn

| Flag | Default | Ý nghĩa |
|---|---|---|
| `AUTO_PUBLISH_ENABLED` | `false` | Tắt publish (API + worker jobs) |
| `KILL_SWITCH` | `false` | Khi `true`, chặn mọi job publish mới; queue content được giữ |
| `AFFILIATE_ENABLED` | `false` | Monetization tắt |

Runtime Kill Switch: `POST /api/publishing/kill-switch` ghi `system_settings` (không xóa hàng đợi). Env `KILL_SWITCH=true` vẫn fail-closed.

Không commit file `.env` hay secret thật. Dùng `.env.example` làm template.

### X credentials (optional — offline OK)

| Env | Mục đích |
|---|---|
| `X_ACCESS_TOKEN` | User-context bearer token for Official X API |
| `X_CLIENT_ID` / `X_CLIENT_SECRET` | OAuth app credentials (refresh later) |
| `X_REFRESH_TOKEN` | Token refresh (not auto-wired yet) |
| `X_ACCOUNT_ID` | Optional account id |
| `X_API_BASE_URL` | Default `https://api.x.com/2` |

Without `X_ACCESS_TOKEN`, queue jobs refuse with `credentials_missing` (no network call). Live publish also requires flags on + approved draft + passed quality check.

## Chạy bằng Docker Compose

```bash
cp .env.example .env
# Chỉ chỉnh DATABASE_URL/REDIS_URL nếu cần; không cần X/xAI keys cho scaffold

docker compose -f deployment/docker-compose.yml up --build
```

Services:

- `api` — FastAPI + dashboard trên http://localhost:8000 (UI `/`, API `/api/...`)
- `worker` — Celery worker (process queue items)
- `beat` — Celery beat (scheduler tick mỗi phút UTC)
- `postgres` — PostgreSQL 16
- `redis` — Redis 7

Migrate DB (sau khi postgres sẵn sàng):

```bash
docker compose -f deployment/docker-compose.yml exec api \
  alembic -c /app/alembic.ini upgrade head
```

### API Phase 5 (local)

| Method | Path | Mục đích |
|---|---|---|
| `GET` | `/` | Minimal dashboard UI |
| `GET` | `/api/dashboard/overview` | Counts + safety snapshot |
| `GET` | `/api/dashboard/settings` | Flags, limits, credential status |
| `GET` | `/api/agents` | Agent registry (seeds defaults) |
| `GET` | `/api/agents/runs` | Recent agent runs |
| `GET` | `/api/analytics/summary` | Actual vs estimated metrics |
| `GET` | `/api/analytics/posts` | Published posts (actual) |
| `GET` | `/api/analytics/metrics` | Post metrics + authorized flag |
| `GET` | `/api/analytics/revenue` | Revenue rows (`actual_only` filter) |
| `POST` | `/api/research/run` | Chạy Research Agent + lưu `research_items` |
| `GET` | `/api/research/items` | Liệt kê research |
| `POST` | `/api/pipeline/research-to-draft` | Pipeline research→draft + `agent_runs` |
| `GET` | `/api/content/drafts` | Liệt kê drafts |
| `POST` | `/api/content/drafts/{content_key}/versions` | Tạo version mới |
| `POST` | `/api/content/duplicates/check` | Kiểm tra trùng nội dung |
| `POST` | `/api/quality/drafts/{draft_id}/run` | Deterministic quality gates + persist |
| `GET` | `/api/quality/checks` | Liệt kê quality_checks |
| `POST` | `/api/publishing/test` | Controlled test-publish (flag-gated) |
| `POST` | `/api/publishing/queue` | Enqueue approved draft (idempotent key) |
| `GET` | `/api/publishing/queue` | List publishing_queue |
| `POST` | `/api/publishing/queue/{id}/process` | Process one job (same gates as worker) |
| `POST` | `/api/publishing/scheduler/tick` | Manual scheduler tick |
| `GET` | `/api/publishing/safety` | Flag / kill-switch / credentials snapshot |
| `POST` | `/api/publishing/kill-switch` | Persist Kill Switch (retain queue) |
| `GET` | `/api/publishing/audit-logs` | Audit quality/publish/queue/scheduler |

### Analytics rules

- **Actual:** `published_posts`, `post_metrics` with authorized sources (`x_api`, …), `revenue_records` where `is_actual=true`.
- **Estimated:** intentionally `available=false` in Phase 5 — no invented engagement or monetization.
- Stub/demo metric sources are **excluded** from actual engagement totals.

## Chạy local (không Docker)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

# Cần Postgres + Redis local khớp DATABASE_URL / REDIS_URL
export PYTHONPATH=.
uvicorn backend.main:app --reload --port 8000

# Worker + beat (terminals riêng)
celery -A backend.workers.celery_app.celery_app worker --loglevel=INFO
celery -A backend.workers.celery_app.celery_app beat --loglevel=INFO
```

Open http://localhost:8000 for the dashboard.

## Tests

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export PYTHONPATH=.
pytest -q
```

Tests kiểm tra: flag an toàn, quality gates, publish refusals, queue idempotency, scheduler tick skip when flags off, Kill Switch pause (no delete), credentials_missing on job path, dashboard APIs, actual-vs-estimated analytics separation.

## Roadmap ngắn

1. **Phase 1:** scaffold + agent framework skeleton  
2. **Phase 2:** research → draft pipeline  
3. **Phase 3:** quality gates + X client (controlled)  
4. **Phase 4:** scheduler, queue, idempotency, Kill Switch  
5. **Phase 5 (hiện tại):** dashboard + authorized metrics (actual vs estimated)  
6. **Phase 6+:** monetization modules (offline/stubbed until eligibility known), production gates  

Autonomous publishing chỉ bật khi người dùng **Explicit enable** sau khi E2E gates đạt.

## License / ownership

Private project scaffolding for `toaile98/grok-x`.
