# Production readiness (Phase 7 / blueprint §14)

Offline pipeline is complete. **Do not enable autonomous publishing** until the blockers below are cleared and a human Explicitly sets `AUTO_PUBLISH_ENABLED=true`.

## Quick commands

```bash
export PYTHONPATH=.
pytest -q                          # full offline suite (CI)
curl -s localhost:8000/api/production/readiness | jq .
curl -s localhost:8000/api/production/blockers | jq .
```

Defaults that must stay false in CI / local unless Explicitly enabled:

| Flag | Default |
|---|---|
| `AUTO_PUBLISH_ENABLED` | `false` |
| `KILL_SWITCH` | `false` (set `true` to halt) |
| `AFFILIATE_ENABLED` | `false` |
| `XAI_LIVE_CALLS` | `false` |

## Offline gates covered by pytest

| Gate / acceptance row | Offline result |
|---|---|
| Research Agent sources/evidence | pass |
| Content Agent original English | pass |
| Quality rejects unsupported/unsafe | pass |
| Publisher only approved + flagged | pass |
| Duplicate handling on retry | pass |
| API failure / credentials_missing | pass (safe refuse) |
| Expired token → refresh or stop | pass (fail-closed without refresh creds) |
| Budget exceeded stops AI work | pass |
| Affiliate disclosure required | pass |
| Invalid URL blocked | pass |
| Kill Switch stops publish | pass |
| Queue recovers after restart | pass (DB-backed) |
| Analytics actual vs estimated | pass |
| Audit logs traceable | pass |
| Quality cannot be bypassed | pass |
| Secrets not exposed in API | pass |

## Remaining blockers (need human / credentials)

1. **`X_ACCESS_TOKEN`** — Official X user-context token to verify access and allow live publish.
2. **`X_CLIENT_ID` / `X_CLIENT_SECRET` / `X_REFRESH_TOKEN`** — OAuth refresh / revocation against live X.
3. **`XAI_API_KEY`** (+ optional `XAI_LIVE_CALLS=true`) — only if live Grok completions are desired; stubs work without this.
4. **Monetization eligibility** — `MONETIZATION_ELIGIBILITY_STATUS` / `X_MONETIZATION_ELIGIBILITY` remain `unverified` for VN until confirmed.
5. **Explicit enable** — set `AUTO_PUBLISH_ENABLED=true` only after the above and a controlled dry-run.
6. **Ops backups** — configure Postgres (and Redis) backup/restore on the host.

## Explicit enable checklist

1. `pytest -q` green locally / CI.
2. `GET /api/production/readiness` → `offline_pipeline_complete=true`.
3. Inject X (and optional xAI) secrets into server-side `.env` — never commit.
4. Controlled `dry_run` publish path succeeds conceptually; live path only with flags on.
5. Practice Kill Switch (`POST /api/publishing/kill-switch`) — queue pauses, rows retained.
6. Human sets `AUTO_PUBLISH_ENABLED=true` deliberately.

Until step 6, the system must refuse autonomous publishing.
