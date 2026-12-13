# CLAUDE.md — VoiceAgents

Multi-tenant AI customer-care voice agent SaaS. Monorepo. Build is **spec-driven**: `specs/` is the source of truth.

## Before any work
1. Read `specs/README.md` (status board + workflow).
2. Read `specs/00-constitution.md` (rules that always apply).
3. Read the phase file for the task (`specs/phases/phase-N-*.md`) and the contracts it links
   (`specs/01-architecture.md`, `specs/02-data-model.md`, `specs/03-api-contract.md`).
4. `docs/` holds the original guide (git-ignored, reference only). When guide and spec disagree, **spec wins**.

## How to build a task
- Work one task ID at a time (e.g. `T1.5`). Do only what its **Scope** says.
- Write tests first from the task's **Acceptance** list, then code until they pass.
- Done = every acceptance item has a passing test (or a written manual check), plus
  `cd backend && ruff check . && pytest -q` green.
- Tick the box in the phase file and the status board in `specs/README.md`.
- At the end of a phase: stop, summarise, wait for the user's review.
- If a spec is wrong or unclear: stop and propose a spec edit first. Do not silently diverge.

## Local dev
| Service | Port |
|---|---|
| FastAPI | 8010 |
| Next.js | 3010 |
| Supabase API / DB / Studio / Mail | 54321 / 54322 / 54323 / 54324 |

```bash
supabase start && supabase db reset          # local DB, re-runs migrations
cd backend && source .venv/bin/activate
uvicorn app.main:app --reload --port 8010
ruff check . && pytest -q
```

## Tooling gotchas
- Python 3.12 venv made with `uv`; install with `uv pip install ...` (no pip in venv).
- `uv` is a snap: it cannot write to shell redirects → `uv pip freeze | cat > requirements.txt`.
- Pin `boto3>=1.35` and `python-dateutil<3` (resolver otherwise picks boto3 0.0.3).
- Local LLM is `qwen3.5:latest` in Ollama; disable thinking for speed.
- Local Supabase keys are new format (`sb_secret_...`): send in `apikey` header.

## Git
- Conventional Commits (`feat(api): ...`, `fix(db): ...`). One task ≈ one commit.
- No `Co-Authored-By` or any AI attribution trailer in commits or PRs.
- Never commit `.env`, `COSTS.md`, `docs/`.
