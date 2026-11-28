# CardFlow — full-stack credit management

Secure credit-card vault, live ledger, bill payments, and analytics.

- **Frontend:** existing CardFlow UI (HTML/CSS/JS)
- **API:** FastAPI (Python)
- **Database:** PostgreSQL 16
- **Realtime:** WebSocket `/api/v1/ws/live`
- **Deploy:** Docker Compose (single command)

## What the API does

| Area | Endpoints |
| --- | --- |
| Auth | `POST /api/v1/auth/register` `login` `refresh` `logout` `GET /auth/me` |
| Profile | `PATCH /api/v1/users/me` `POST /users/me/password` |
| Cards | `GET/POST /api/v1/cards` freeze, update, close |
| Ledger | `GET/POST /api/v1/transactions` |
| Bills | `POST /api/v1/payments` `GET /payments/{id}` |
| Command center | `GET /api/v1/dashboard/summary` `analytics` |
| Alerts | `GET /api/v1/notifications` |
| Live | `WS /api/v1/ws/live` |
| Ops | `GET /api/v1/health` `ready` |

Sessions use **HttpOnly cookies**. Card numbers are **Fernet-encrypted**; **CVV is never stored**. Passwords are **bcrypt**. Payments get an **HMAC-signed receipt**. Failed logins lock the account after 5 tries.

This is a production-shaped vault and bill-pay ledger. It is **not** a card network or PCI merchant acquirer. Do not put live customer PANs on the public internet without a PCI DSS program.

## Run locally (Docker)

1. Copy environment and generate secrets:

```bash
copy .env.example .env
cd backend
python scripts/generate_keys.py
```

Paste the printed values into `.env`. Set `POSTGRES_PASSWORD` to the generated password and keep `DATABASE_URL` pointing at service `db` (Compose overrides `DATABASE_URL` automatically).

2. Start the stack:

```bash
docker compose up --build
```

3. Open [http://localhost:8000](http://localhost:8000)

   - Register with a 10+ character mixed password
   - Add a test card: `4111111111111111`, expiry a future `MM/YY`, any 3-digit CVV
   - Log charges and pay the bill — receipt is stored in PostgreSQL

API docs (disabled when `ENVIRONMENT=production`): [http://localhost:8000/api/docs](http://localhost:8000/api/docs)

## Production notes

- Set `ENVIRONMENT=production`, `COOKIE_SECURE=true`, `CORS_ORIGINS` to your HTTPS origin.
- Put TLS in front (see `nginx/nginx.conf`) or a cloud load balancer.
- Rotate `SECRET_KEY`, `CARD_ENCRYPTION_KEY`, and `RECEIPT_HMAC_SECRET`; losing `CARD_ENCRYPTION_KEY` makes stored PANs unreadable.
- Back up the `pgdata` volume.
- Never log or email full card numbers.

## Tests

```bash
cd backend
pip install -r requirements.txt
pytest -q
```
