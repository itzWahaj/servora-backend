# Restaurant Ordering Platform — Backend

## Quick Start

### 1. Create virtual environment
```bash
python -m venv venv
venv\Scripts\activate  # Windows
# source venv/bin/activate  # Mac/Linux
```

### 2. Install dependencies
```bash
pip install -r requirements/development.txt
```

### 3. Set up environment
```bash
copy .env.example .env
# Edit .env with your database, Redis, and API credentials
```

### 4. Set up PostgreSQL
```sql
CREATE DATABASE foodies_lounge_db;
-- Enable pg_trgm extension for fuzzy search (also created by migrations)
CREATE EXTENSION IF NOT EXISTS pg_trgm;
```

### 5. Run migrations + seed menu
```bash
python manage.py makemigrations
python manage.py migrate
python manage.py seed_menu
```

### 6. Create superuser
```bash
python manage.py createsuperuser
```

### 7. Run development server
```bash
# HTTP + WebSocket (via Daphne)
python manage.py runserver

# In a separate terminal — Celery worker
celery -A config worker -l info

# In a separate terminal — Celery beat (scheduled tasks)
celery -A config beat -l info
```

## API Endpoints

| Endpoint | Methods | Description |
|---|---|---|
| `/api/auth/users/` | POST | Register new user |
| `/api/auth/jwt/create/` | POST | Login (get JWT tokens) |
| `/api/auth/jwt/refresh/` | POST | Refresh access token |
| `/api/accounts/addresses/` | CRUD | Manage delivery addresses |
| `/api/accounts/profile/me/` | GET, PATCH | View/update profile |
| `/api/restaurant/` | CRUD | Restaurant management |
| `/api/menu/categories/` | CRUD | Menu categories |
| `/api/menu/categories/catalog/` | GET, PUT | Flat catalog (admin + mobile) |
| `/api/menu/categories/full_menu/` | GET | Full menu with items |
| `/api/menu/items/` | CRUD | Menu items |
| `/api/menu/items/search/?q=` | GET | Fuzzy search menu items |
| `/api/orders/` | CRUD | Orders |
| `/api/orders/active/` | GET | Active orders |
| `/api/orders/{id}/update_status/` | PATCH | Update order status |
| `/api/payments/initiate/` | POST | Start payment |
| `/api/payments/verify/` | POST | Verify payment |

## WebSocket Endpoints

| Endpoint | Description |
|---|---|
| `ws://host/ws/orders/admin/{restaurant_id}/?token=JWT` | Admin order feed |
| `ws://host/ws/orders/customer/?token=JWT` | Customer order updates |
