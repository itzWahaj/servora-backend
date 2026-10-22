#!/bin/bash
echo "=== local nginx :8003 ==="
curl -sSI http://127.0.0.1:8003/api/restaurant/ | head -15
echo "=== local daphne :8004 ==="
curl -sSI http://127.0.0.1:8004/api/restaurant/ | head -15
echo "=== with Host vercel ==="
curl -sSI -H 'Host: restaurant-frontend-admin-seven.vercel.app' http://127.0.0.1:8003/api/restaurant/ | head -15
echo "=== without trailing slash ==="
curl -sSI http://127.0.0.1:8003/api/restaurant | head -15
echo "=== SECURE env ==="
grep SECURE /var/www/foodies_lounge_backend/.env || true
