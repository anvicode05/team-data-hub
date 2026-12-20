# Safety note

## Keeping secrets out of the repository
- All secrets (DB password, API keys, Google OAuth client secret, session secret, demo code) live in `.env` locally, which is git-ignored, and in **Google Secret Manager** in the cloud. They're injected as environment variables at runtime; they are never in the repo or the Docker image (`.dockerignore` excludes `.env`).
- `infra/gcp_setup.sh` pipes values from `.env` straight into Secret Manager. It never prints them, and the DB password is generated randomly and never shown.
- **gitleaks** scans the full git history on every push and fails the build if it finds a secret.
- GitHub Actions deploys with **Workload Identity Federation**: GitHub gets a short-lived token per run, restricted to this repository. No service-account key exists to leak.
- API keys are sent to providers but **never stored**: collectors keep them in `secret_params`, which go into the request only, not into `raw.api_responses`. httpx's own logging is turned down because it logs full URLs. Evaluation case 9 checks this.
- Incident during development: I pasted a Finnhub key into my terminal and an AI chat. I treated it as leaked, regenerated the key, and moved the new one only into `.env`.

## Validating inputs
- Everything a user types passes an **allow-list** in `app/validation.py`: stock symbols `^[A-Z][A-Z0-9.\-]{0,9}$`, FX pairs `^[A-Z]{3}/[A-Z]{3}$`, emails, names (length and whitespace), roles (`manager` or `member` only).
- **SQL injection:** every query uses parameters (`%s`); no SQL is built from strings.
- **The database enforces rules too:** `CHECK` (roles, lower-case emails, non-negative prices), `UNIQUE`, and foreign keys. A bug in Python still can't store invalid data.

## Handling untrusted data (from APIs)
- Provider responses are stored as-is in `raw.api_responses` (JSONB) and are **only ever parsed, never executed or rendered directly**.
- Parsers check the shape and types and reject bad rows with a recorded `process_error`: missing fields, a zero price for an unknown symbol, non-positive FX rates, news without a title or with a non-http(s) URL (e.g. `javascript:`).
- All page output goes through Jinja2 **auto-escaping**, so a news headline containing `<script>` is shown as text. Chart data is embedded with `tojson`. External links use `rel="noopener noreferrer nofollow"`.
- Requests to providers have a 15 s timeout; failures are stored, never crash the run.

## Access control
- **Sign-in:** Google OpenID Connect; only *verified* emails that already exist in `users` (invite-only). The demo login is limited to the seeded `*.example.com` accounts, needs an access code compared in constant time, and can be switched off with `ENABLE_DEMO_LOGIN=false`.
- **Sessions:** a signed cookie holding only `user_id` (`SESSION_SECRET`); `Secure`, `HttpOnly` and `SameSite=Lax` (CSRF protection); expires after 8 hours; cleared on login (prevents session fixation).
- **Authorization:** every route calls a permission function from `app/permissions.py` before touching data. Roles are re-read from the database on every request, so removing someone takes effect immediately.
- **IDOR protection:** deletes include the team in the `WHERE` clause (`id = %s AND team_id = %s`), so an id from another team does nothing.
- **Least privilege in the cloud:** separate service accounts for the runtime (Cloud SQL client and secret accessor only), the scheduler (run invoker only) and deployment. The container runs as a non-root user.

## Known gaps
See `docs/evaluation.md` cases 12–16. The demo access code is a shared secret, and there's no rate limiting on sign-in or forms yet.
