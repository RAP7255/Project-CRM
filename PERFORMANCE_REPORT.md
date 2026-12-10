# Clarity AI CRM — Performance Report

**Date:** 05 December 2026
**Environment:** Local development — FastAPI/uvicorn on `127.0.0.1:8000`, Next.js dev server on `localhost:3000`, PostgreSQL 18 on localhost
**Dataset at test time:** 13 users, 2 teams, fewer than 20 leads, about 10 opportunities, fewer than 25 activities, a handful of archived reports and 1 chat conversation
**Method:** Timed API calls from the 160-check harness (108 calls carry durations), browser Navigation Timing for 9 routes, database health probes
**Load profile:** Sequential, single virtual user; **no concurrency or soak testing**

> **Caveat:** Loopback networking and a tiny dataset make these numbers a functional baseline, not a production capacity estimate. Next.js development mode also compiles routes on demand.

---

## 1. Headline results

| Metric | Value |
| --- | --- |
| API calls measured | 108 |
| Minimum | 8.4 ms |
| Median | **41.3 ms** |
| p95 | **85.7 ms** |
| Maximum | **183.7 ms** |
| Calls over the 2,000 ms budget | **0** |
| Backend health (DB ping) | 1.16 ms |
| Admin system health (DB latency) | 3.65 ms |
| Frontend route load (max of 9) | 372 ms |

All functional endpoints comfortably met the 2,000 ms acceptance threshold. No timeout, retry or 5xx was observed.

---

## 2. Named performance checks

The harness records ten explicit performance checks:

| Operation | Result | Time |
| --- | --- | ---: |
| Login (`POST /auth/login`) | 200 | **146.4 ms** |
| Manager dashboard summary | 200 | 43.7 ms |
| Team cockpit | 200 | 56.1 ms |
| Lead list | 200 | 40.5 ms |
| Pipeline list | 200 | 28.8 ms |
| Report generation | 201 | 85.7 ms |
| Deal-risk list | 200 | 32.5 ms |
| Chat conversation list | 200 | 22.7 ms |
| Admin user list | 200 | 43.1 ms |
| Global search | 200 (1 hit) | 59.9 ms |

---

## 3. Slowest operations

| Rank | Operation | Time | Commentary |
| ---: | --- | ---: | --- |
| 1 | Manager overdue/stalled notification scan | 183.7 ms | Scans activities/deals and creates notifications; candidate for batching/caching. |
| 2 | Monthly team report generation | 153.8 ms | Aggregates team metrics and recommendations in Python. |
| 3 | Weekly report generation | 149.2 ms | Same pipeline; acceptable at current volume. |
| 4 | Login | 146.4 ms | Dominated by intentional scrypt hashing (n=16384); expected and desirable. |
| 5 | Manager personal performance | 138.0 ms | Multiple aggregates; cacheable. |
| 6 | Superadmin user/security aggregate | 96.9 ms | Admin-only, low frequency. |
| 7 | Report generation (timed check) | 85.7 ms | Consistent with ranks 2–3. |
| 8 | Global search | 59.9 ms | Multi-entity search; fine at current scale. |
| 9 | Cockpit | 56.1 ms | Nine metric groups + forecast + workload. |
| 10 | Dashboard summary | 43.7 ms | Simple counts/sums over scoped tables. |

Only the notification scan exceeds 150 ms; it is a background-style manager action and still an order of magnitude below budget.

---

## 4. Frontend navigation timing

Measured with `performance.getEntriesByType('navigation')` after a full navigation to each route (Next.js dev server):

| Route | TTFB (ms) | DOMContentLoaded (ms) | Load (ms) |
| --- | ---: | ---: | ---: |
| `/dashboard` | 103 | 168 | 329 |
| `/today` | 84 | 159 | 244 |
| `/` (Leads) | 108 | 188 | 300 |
| `/pipeline` | 142 | 198 | 372 |
| `/activities` | 53 | 109 | 232 |
| `/reports` | 126 | 193 | 287 |
| `/my-performance` | 140 | 190 | 279 |
| `/contacts` | 103 | 137 | 205 |
| `/chat` | 137 | 187 | 271 |

**Range:** TTFB 53–142 ms, DOMContentLoaded 109–198 ms, load 205–372 ms. No route showed a blank screen or a >1 s stall in this environment.

Production caveat: dev-mode route compilation can inflate first visits; a production build with CDN/HTTP-2 should be equal or faster, but was not measured.

---

## 5. Database and backend health

| Check | Result |
| --- | --- |
| `GET /health` | 200, `db=true`, 1.16 ms |
| Admin `GET /admin/system/health` | Database connected, latency **3.65 ms**, uptime reported |
| Query pattern | SQLAlchemy ORM; scoped queries by owner/team |
| Dataset size | Small (hundreds of rows); no index pressure observed |
| Report generation | In-request, synchronous (85–154 ms) |
| Notification scan | In-request (184 ms) |

No slow-query log, query plan capture or lock analysis was performed.

---

## 6. Scalability risks to validate

These are **not current failures**; they are the areas most likely to degrade at scale:

1. **Synchronous report generation** — monthly/team reports aggregate in Python per request. At thousands of deals, move to a background job with cached results.
2. **Notification scan** — full scan of due/overdue/stalled items; optimise with indexed range queries and incremental checkpoints.
3. **Aggregate-heavy dashboards** — dashboard, cockpit and performance run multiple sums/counts. Consider 30–60 s caching or materialized summaries.
4. **Missing composite indexes** — verify indexes on `(owner_id, created_at)`, `(owner_id, stage)`, `(owner_id, due_at)`, `(owner_id, is_completed)` and report/lead filters at volume.
5. **List endpoints** — leads default to `limit=25` with offset; activities/reports should be paginated/virtualised for large books.
6. **WebSocket chat** — not load-tested; multi-instance deployment needs sticky sessions or a pub/sub fan-out.
7. **CSV export** — client-side export of loaded rows is fine now; large exports should stream server-side with row caps.
8. **Login cost** — scrypt is intentionally expensive (~146 ms). Keep it, but rate-limit and monitor CPU under burst login.

---

## 7. What was not tested

| Area | Status |
| --- | --- |
| Concurrent users (10/50/100/250) | Not tested |
| Sustained soak (1–8 hours) | Not tested |
| Large datasets (10k–1M records) | Not tested |
| Production build + CDN + TLS | Not tested |
| Browser memory/heap and leaks | Not tested |
| Mobile network latency / throttling | Not tested |
| WebSocket throughput and reconnect | Not tested |
| Database query plans and lock contention | Not tested |

Results must not be read as a capacity certification.

---

## 8. Recommendations

**Immediate (low effort)**
1. Add response compression and static asset caching in production.
2. Add indexes for the scoped list/report queries listed above; verify with `EXPLAIN ANALYZE` at 100k rows.
3. Cache dashboard/cockpit aggregates for 30–60 s per user/team.
4. Log requests slower than 300 ms with route, user role and query count.

**Short term**
5. Introduce OpenTelemetry/APM (API latency, DB time, error rate, WebSocket connections).
6. Add k6/Locust scenarios: login burst, dashboard polling, lead list, report generation, chat send.
7. Move report generation and notification scans to a worker queue with progress/status.
8. Paginate and virtualise activities, reports and admin audit tables.

**Before enterprise scale**
9. Define SLOs: API p95 < 300 ms, report p95 < 2 s, page LCP < 2.5 s, error rate < 0.1%.
10. Load-test WebSockets at target concurrency and plan horizontal scaling (sticky sessions/pub-sub).
11. Add a read replica or materialized views for analytics if reporting load grows.

---

## 9. Evidence

- `FEATURE_TEST_RESULTS.xlsx` — Performance sheet (10 PASS) and category/module totals.
- `PERFORMANCE_REPORT.md` (this report) — median, p95, and slowest-endpoint tables.
- `docs/crm-test-report.md` — dated functional run.
- Browser Navigation Timing captured during the UI pass (9 routes).

> Raw QA JSON/log outputs and the timing scripts were removed after the audit; the measurements above are the retained record.
