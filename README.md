# INSURETECH AI
### AI-Powered Vehicle Insurance & Warranty Claim Damage Assessment Platform
AI-powered claim intake: upload a damage photo → Gemini Vision identifies
damaged parts + severity → cost is estimated from a predefined pricing table
→ a confidence score and Approve/Review/Reject recommendation are generated
→ duplicate-image and metadata fraud checks run automatically → everything
is stored as claim history in MySQL.

## Features

- Secure Login Page
- AI Vehicle Damage Detection using Gemini
- Automated Repair Cost Estimation
- Fraud Detection using Image Hashing
- AI Decision Recommendation (Approve / Review / Reject)
- Claim History Dashboard
- Downloadable PDF Claim Report
- MySQL Database Integration


## Stack
Flask · MySQL · vanilla HTML/CSS/JS · Gemini Vision (`google-generativeai`)

## 1. Local setup

```bash
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# edit .env: set DB_PASSWORD, GEMINI_API_KEY, FLASK_SECRET_KEY

mysql -u root -p < database/schema.sql

python app.py        # dev server on http://localhost:5001
```

Get a Gemini API key from https://aistudio.google.com/app/apikey and put it
in `.env` as `GEMINI_API_KEY`.

## 2. One-command deployment (Docker)

```bash
export GEMINI_API_KEY=your-key
export DB_PASSWORD=your-db-password
export FLASK_SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")

docker compose up --build
```

This starts MySQL (auto-seeded from `database/schema.sql`) and the Flask app
behind gunicorn on port 5000.

### Deploying to a PaaS (Render / Railway / Fly.io)
1. Push this repo to GitHub.
2. Create a managed MySQL instance (Railway/Render both offer one-click MySQL) and run `database/schema.sql` against it.
3. Create a web service from the repo — it will build the `Dockerfile` automatically.
4. Set environment variables from `.env.example` in the platform's dashboard (`DB_HOST` etc. point at the managed MySQL instance, `GEMINI_API_KEY` from AI Studio).
5. Deploy. The `gunicorn` entrypoint in the `Dockerfile` is production-ready.

## 3. API reference

| Method | Endpoint                  | Description |
|--------|----------------------------|--------------|
| POST   | `/api/claims/upload`       | multipart form: `policy_number`, `claimant_name`, `vehicle_reg_number`, `image` → runs full AI + fraud + decision pipeline |
| GET    | `/api/claims`              | claim history, optional `?decision=APPROVE\|REVIEW\|REJECT&limit=50` |
| GET    | `/api/claims/<claim_uid>`  | full claim detail incl. damaged parts + fraud flags |
| GET    | `/api/pricing`             | predefined part/severity pricing table |
| GET    | `/api/health`              | liveness check |

## 4. Security measures implemented
- Whitelisted file extensions **and** magic-byte signature check (rejects renamed non-image files).
- Server-generated UUID filenames — the client's filename is never trusted or used on disk.
- `MAX_CONTENT_LENGTH` enforced (413 on oversized uploads).
- All SQL uses parameterized queries via `mysql-connector-python` (no string-built SQL anywhere).
- Regex whitelist validation on all text form fields.
- Rate limiting (`Flask-Limiter`) — 20 uploads/hour/IP by default.
- Secrets loaded from environment variables only, never hardcoded (`.env` is gitignored).
- CORS restricted to the `/api/*` path.

## 5. Testing

```bash
pytest tests/ -v
```

Tests mock the DB layer and the Gemini call so they run without live
MySQL/API credentials — good for CI. Add a live integration test against a
disposable MySQL container before production rollout.

## 6. Design notes / trade-offs (why this is "simplest that satisfies the problem")
- **Pricing**: a flat lookup table, not a cost-prediction model — trivially editable by an admin via SQL, fully explainable.
- **Fraud detection**: perceptual hashing (`imagehash`) + EXIF inspection — both are deterministic, fast, and need no training data or GPU.
- **Decision engine**: transparent rule thresholds (`services/decision_service.py`) rather than a black-box classifier — important for insurance auditability.
- **Damage detection**: delegated entirely to Gemini Vision via a strict JSON-only prompt — no custom CV model to train or maintain.

## 7. Next steps beyond MVP
- Auth (JWT/session) for adjusters + role-based access to the dashboard.
- Async processing (Celery/RQ) so uploads don't block on the Gemini call.
- Human-in-the-loop override UI for REVIEW-flagged claims.
- S3/GCS for image storage instead of local disk in multi-instance deployments.
