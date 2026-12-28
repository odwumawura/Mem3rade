# DEPLOY.md — free-tier deployment (while developing)

> Goal: run the paper experiment 24/7 without paying. Phase 1 works TODAY
> with only GitHub. Phase 2 adds a remote dashboard when needed.

## Phase 1 (active): GitHub Actions as the cron + cloud runner

**Architecture:** GitHub Actions scheduled workflow runs `python bot.py
--once` every 15 minutes (one full cycle: exits → discovery → safety →
entries). The SQLite DB persists between runs via `actions/cache`
(restore → run → save-back). Telegram alerts and LLM/Helius work because
keys come from **repo secrets**.

**Setup (one time, ~3 minutes):**
1. Put your PAT + repo name on the dashboard 🔑 keys page.
2. `python scripts/git_push.py` — pushes the code and **sanitizes** the
   token from git config afterwards.
3. Add repo secrets (github.com → repo → Settings → Secrets and variables →
   Actions → New repository secret), one per line below — the SAME values
   as in your `.env`:
   - `DEEPSEEK_API_KEY` · `TELEGRAM_BOT_TOKEN` · `TELEGRAM_CHAT_ID` ·
     `HELIUS_API_KEY` (plus optional `DEEPSEEK_BASE_URL`, `DEEPSEEK_MODEL`)
4. Repo → Actions → "paper-scan" → **Enable workflow** (scheduled workflows
   need one manual enable) → "Run workflow" to test.

**What to expect:**
- Cadence is ~15 min with GitHub's scheduling delays (±10 min). Exits run
  on the same cadence — slower than the local 30 s loop, so TP/trail fills
  lag. Acceptable for paper validation.
- Telegram alerts arrive per BUY/SELL exactly like locally (no test spam).
- The dashboard preview stays your window into the run; the cloud copy is
  headless. Run-2 DB (local) and cloud DB are SEPARATE experiments — don't
  compare them directly.
- Repo visibility: **private recommended** (trading logic). Private free
  tier = 2,000 Actions-minutes/month; ~40 s/run at */15 ≈ 1.4k — fits. If
  you make it public, minutes are effectively free but the code is visible.

**Kill switch still governs:** the cloud run obeys the same DB-persisted
risk state (kill switch, daily cap, cooldowns) — if the local DB said
"halted", the cloud starts fresh from its own cache; the two DBs are
independent. If you want ONE shared state, that's Phase 2.

## Phase 2 (later, still free): remote dashboard + near-real-time cadence

For 1-minute cadence and a browsable dashboard without your local machine:
1. **Turso** (free libSQL, 5 GB) replaces the local SQLite file → DB lives
   in the cloud; `src/db.py` gets a libsql client swap (SQL is compatible).
2. **Vercel serverless endpoint** `/api/cron-run` runs one cycle per
   invocation (a cycle takes 3–10 s — fits free-tier function limits).
3. **External cron** (cron-job.org, free, 1-min granularity) hits that
   endpoint — Vercel's own Hobby cron only runs daily.
4. **Dashboard on Vercel** reads the same Turso DB (read-only view + the
   existing /setup page guarded by a token secret).

## What we deliberately did NOT do
- Deploy live trading to any shared/free infra (keys in someone else's
  runtime = no). Live stays local-only behind the double guard.
- Put secrets in the repo, Actions logs, or workflow files — secrets only
  ever travel as repo secrets / `.env`.

## Operations cheat-sheet
| Task | Command |
|---|---|
| Push + sanitize | `python scripts/git_push.py --message "..."` |
| Verify token scope | `python scripts/check_keys.py` (GITHUB row) |
| Manual cloud scan | Repo → Actions → paper-scan → Run workflow |
| Cloud logs | Repo → Actions → paper-scan → latest run → "Run one scan cycle" |
| Reset cloud experiment | delete the `paper-db-v1-` caches (Actions → Management → Caches) |
