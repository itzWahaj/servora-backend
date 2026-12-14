# Foodie's Lounge — Backend

Multi-tenant Django REST + Channels API that powers The Foodie's Lounge (and other Servora white-label restaurants). Each tenant is isolated by `X-Restaurant-Id`: menu, orders, payments (COD / JazzCash / EasyPaisa), vouchers, waiter POS, and kitchen feeds all scope to that restaurant. JWT auth, Celery workers, and Postgres/Redis sit behind a single `/api/` surface that the Next.js admin and Expo guest app call through a thin proxy.

Operators get live order WebSockets, PRA-aware cash vs digital tax, chunked Android APK uploads, and platform-admin provisioning. Day-to-day work happens in the admin ops hub; this repo is the source of truth for money, menu, and kitchen state.

![Ops dashboard](docs/ops-screenshot.jpg)

![Architecture](docs/architecture.jpg)

```text
┌─────────────┐   ┌──────────────┐
│ Guest app   │   │ Admin (Next) │
│ (Expo)      │   │ /api/proxy   │
└──────┬──────┘   └──────┬───────┘
       │  JWT + X-Restaurant-Id  │
       └───────────┬─────────────┘
                   ▼
        ┌─────────────────────┐
        │ Django REST + WS    │
        │ Orders · Payments   │
        │ Menu · Vouchers     │
        └──────────┬──────────┘
                   ▼
        ┌──────┐ ┌──────┐ ┌───────┐
        │Postgres│ │Redis │ │Media │
        └──────┘ └──────┘ └───────┘
```

## Quick start

```bash
python -m venv venv
venv\Scripts\activate          # Windows
pip install -r requirements/development.txt
copy .env.example .env         # set DB_* / PUBLIC_BASE_URL
python manage.py migrate
python manage.py seed_menu
python manage.py runserver     # + celery -A config worker -l info
```

## Tests

```bash
pytest
# or: pytest tests/orders tests/payments -q
```

Uses Postgres (`TEST_DB_NAME`, default `test_foodies_lounge`) because menu search migrations need `pg_trgm`.

## Key API surfaces

| Area | Prefix |
|---|---|
| Auth / me | `/api/auth/`, `/api/accounts/` |
| Restaurant + vouchers | `/api/restaurant/` |
| Menu | `/api/menu/` |
| Orders + waiter | `/api/orders/` |
| Payments | `/api/payments/` |
| Platform admin | `/api/platform/` |
| Live orders WS | `ws://…/ws/orders/admin/{id}/` |
