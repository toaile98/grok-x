# grok-x

Hệ thống AI autonomous cho tài khoản X (Twitter), xây dựng greenfield trong repo này theo blueprint **Grok Autonomous X Account AI Technology Blueprint v1.0**.

> **Phase 2 (research→draft):** Research + Content Creator wiring, API `research_items` / `content_drafts`, versioning, duplicate checks, persist `agent_runs`. **Chưa** kết nối X, **chưa** publish thật, `AUTO_PUBLISH_ENABLED=false` mặc định.

## Stack

| Layer | Technology |
|---|---|
| API | Python 3.12 + FastAPI |
| Orchestration | LangGraph (skeleton) |
| DB | PostgreSQL |
| Queue/cache | Redis |
| Workers | Celery stub |
| Deploy | Docker Compose |

Repo độc lập — không kế thừa `grok-bingx` hay `crypto-signal-agent`.

## Cấu trúc

```text
backend/
  main.py, config.py
  agents/          # Research + Content wired; others stubs
  orchestrator/    # LangGraph skeleton + research→draft helper
  integrations/    # grok_client (live calls opt-in, default off)
  models/          # SQLAlchemy entities
  services/        # research, content, duplicates, agent_runs, pipeline
  schemas/         # Pydantic request/response models
  api/             # health, research, content, pipeline
  workers/         # Celery stub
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
| `AUTO_PUBLISH_ENABLED` | `false` | Tắt publish tự động |
| `KILL_SWITCH` | `false` | Khi `true`, chặn mọi job publish mới |
| `AFFILIATE_ENABLED` | `false` | Monetization tắt |

Không commit file `.env` hay secret thật. Dùng `.env.example` làm template.

## Chạy bằng Docker Compose

```bash
cp .env.example .env
# Chỉ chỉnh DATABASE_URL/REDIS_URL nếu cần; không cần X/xAI keys cho scaffold

docker compose -f deployment/docker-compose.yml up --build
```

Services:

- `api` — FastAPI trên http://localhost:8000 (`GET /health`, research/content APIs)
- `worker` — Celery stub (scheduler/publish ở phase sau)
- `postgres` — PostgreSQL 16
- `redis` — Redis 7

Migrate DB (sau khi postgres sẵn sàng):

```bash
docker compose -f deployment/docker-compose.yml exec api \
  alembic -c /app/alembic.ini upgrade head
```

### API Phase 2 (local)

| Method | Path | Mục đích |
|---|---|---|
| `POST` | `/api/research/run` | Chạy Research Agent + lưu `research_items` |
| `GET` | `/api/research/items` | Liệt kê research |
| `POST` | `/api/pipeline/research-to-draft` | Pipeline research→draft + `agent_runs` |
| `GET` | `/api/content/drafts` | Liệt kê drafts |
| `POST` | `/api/content/drafts/{content_key}/versions` | Tạo version mới |
| `POST` | `/api/content/duplicates/check` | Kiểm tra trùng nội dung |
| `GET` | `/api/agent-runs` | Lịch sử chạy agent |

## Chạy local (không Docker)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

# Cần Postgres + Redis local khớp DATABASE_URL / REDIS_URL
export PYTHONPATH=.
uvicorn backend.main:app --reload --port 8000
```

## Tests

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export PYTHONPATH=.
pytest -q
```

Tests kiểm tra: flag an toàn, `/health`, Research/Content agents có sources + English draft, versioning, duplicate hash, persist `agent_runs`.

## Roadmap ngắn

1. **Phase 1:** scaffold + agent framework skeleton  
2. **Phase 2 (hiện tại):** research → draft pipeline  
3. **Phase 3:** quality gates + X OAuth (controlled)  
4. **Phase 4+:** scheduler, dashboard, monetization, production gates  

Autonomous publishing chỉ bật khi người dùng **Explicit enable** sau khi E2E gates đạt.

## License / ownership

Private project scaffolding for `toaile98/grok-x`.
