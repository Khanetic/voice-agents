# VoiceAgents

Multi-tenant AI customer-care voice agents: answers questions, books, looks up orders and jobs, opens tickets, hands over to humans.
Launch templates: general front desk, salon & spa, home services, e-commerce support, restaurant. More industries later (guide §1.2).
Stack: Next.js · FastAPI · Supabase · Claude on Amazon Bedrock · ElevenLabs · Terraform (AWS eu-central-1).

Full build guide: `docs/AI_Voice_Agents_Build_and_Deployment_Guide.pdf`.

## Local dev ports
| Service | Port |
|---|---|
| FastAPI (docs at `/docs`) | 8010 |
| Next.js | 3010 |
| Supabase API / DB / Studio / Mail | 54321 / 54322 / 54323 / 54324 |

## Quick start
```bash
# 1. Database: local Postgres + Auth in Docker, migrations applied
supabase start && supabase db reset

# 2. Backend env: copy the template, then paste SECRET_KEY from `supabase status`
cd backend
cp .env.example .env                # set SUPABASE_SERVICE_ROLE_KEY=sb_secret_...
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -r requirements-dev.txt

# 3. Run the API (DATABASE_BACKEND=memory runs without Supabase, data lost on restart)
uvicorn app.main:app --reload --port 8010
```

## Tests
```bash
cd backend && source .venv/bin/activate
ruff check . && pytest -q -m "not integration"   # fast, no network
pytest -q -m integration                          # repository contract vs local Supabase
pytest -q                                         # everything (Supabase tests skip if it is down)
pytest -q --cov=app/services --cov=app/tools      # coverage of the brain (target >= 90%)
```

## Try it with curl
```bash
eval "$(supabase status -o env)"     # sets API_URL, PUBLISHABLE_KEY, SECRET_KEY
SB=$API_URL PUB=$PUBLISHABLE_KEY SECRET=$SECRET_KEY
# create a confirmed user (or use Studio > Authentication), then log in
curl -s $SB/auth/v1/admin/users -H "apikey: $SECRET" -H "Authorization: Bearer $SECRET" \
  -H 'Content-Type: application/json' \
  -d '{"email":"owner@example.test","password":"dev-password-123","email_confirm":true}'
TOKEN=$(curl -s "$SB/auth/v1/token?grant_type=password" -H "apikey: $PUB" \
  -H 'Content-Type: application/json' \
  -d '{"email":"owner@example.test","password":"dev-password-123"}' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
curl -s localhost:8010/agents -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"name":"Front desk","industry":"salon","business_name":"Cut & Co"}'
```

Specs (source of truth for the build): [`specs/README.md`](specs/README.md).
