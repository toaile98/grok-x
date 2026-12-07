# grok-x

Hệ thống AI autonomous cho tài khoản X (Twitter), xây dựng greenfield trong repo này theo blueprint **Grok Autonomous X Account AI Technology Blueprint v1.0**.

> **Phase 1 (scaffold):** framework backend + Docker Compose + schema lõi. **Chưa** kết nối X, **chưa** publish thật, `AUTO_PUBLISH_ENABLED=false` mặc định.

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
  agents/          # 5 agent stubs
  orchestrator/    # LangGraph skeleton
  integrations/    # grok_client stub (no live calls)
  models/          # SQLAlchemy entities
  api/             # health (+ future routes)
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

- `api` — FastAPI trên http://localhost:8000 (`GET /health`)
- `worker` — Celery stub (chưa chạy pipeline thật)
- `postgres` — PostgreSQL 16
- `redis` — Redis 7

Migrate DB (sau khi postgres sẵn sàng):

```bash
docker compose -f deployment/docker-compose.yml exec api \
  alembic -c /app/alembic.ini upgrade head
```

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

Tests Phase 1 kiểm tra: import app, flag mặc định an toàn, endpoint `/health`.

## Roadmap ngắn

1. **Phase 1 (hiện tại):** scaffold + agent framework skeleton  
2. **Phase 2:** research → draft pipeline  
3. **Phase 3:** quality gates + X OAuth (controlled)  
4. **Phase 4+:** scheduler, dashboard, monetization, production gates  

Autonomous publishing chỉ bật khi người dùng **Explicit enable** sau khi E2E gates đạt.

## License / ownership

Private project scaffolding for `toaile98/grok-x`.
