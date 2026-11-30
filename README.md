# NewsHub

NewsHub is a metadata-only news aggregator. It stores article titles, short
summaries, publication dates, attribution, and links to the original publishers.
Feeds are not enabled until their terms and permissions have been reviewed.

## Local development

Use Python 3.12, then install and run:

```shell
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m flask --app wsgi run
```

Copy `.env.example` to `.env` if you need to override local defaults. Local
development uses SQLite and in-memory cache/rate-limit storage. To run tests:

```shell
python -m pytest --cov=app --cov-report=term-missing
python -m ruff check .
python -m ruff format --check .
```

## Required production environment

Set these variables in the hosting provider's secret/environment settings; do
not commit production values:

| Variable | Purpose |
| --- | --- |
| `APP_ENV` | Must be `production`. |
| `SECRET_KEY` | Long, randomly generated Flask session secret. |
| `DATABASE_URL` | PostgreSQL connection URL; SQLite is rejected in production. |
| `REDIS_URL` | Redis URL used by Flask-Caching and Flask-Limiter. |
| `SITE_URL` | Public canonical URL, including `https://`. |
| `CRON_SECRET` | Random bearer secret, at least 16 characters. |
| `CONTACT_EMAIL` | Public contact address. |
| `ADMIN_USERNAME` | Admin login name. |
| `ADMIN_PASSWORD_HASH` | Werkzeug password hash, never a plaintext password. |
| `AGGREGATOR_USER_AGENT` | Identifiable fetcher name that includes the contact email. |
| `AGGREGATOR_CONTACT_EMAIL` | Contact used by the aggregator fetcher. |

Generate a secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
Create an admin password hash interactively with:

```shell
python -c "from getpass import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass()))"
```

`RATELIMIT_STORAGE_URI` is set from `REDIS_URL` in production. Do not enable a
feed until you have verified its robots rules, terms, and republication rights.
Detik remains disabled by default; enabling it also requires
`DETIK_PERMISSION_VERIFIED=true`. NewsAPI is disabled in production unless its
production terms have been approved and `NEWS_API_PRODUCTION_ALLOWED=true` is
explicitly set.

Production rate limits are 300 requests per minute by default, 5 login attempts
per minute, 5 public takedown submissions per hour, and 30 requests per minute
for each cron endpoint. Production enables `ProxyFix` for one trusted
`X-Forwarded-For` and `X-Forwarded-Proto` hop. Ensure the app is reachable only
through that trusted proxy, and change the hop counts if your provider's proxy
chain differs.

## Deploy to Vercel

1. Import the repository and use the repository root as the project root.
2. Set the required production variables above in Vercel's **Production**
   environment. Use managed PostgreSQL and Redis URLs reachable from serverless
   functions; use a provider's pooled PostgreSQL URL when available.
3. Deploy a preview first. Static files are served from `public/`; the app
   entry point is `wsgi.py`.
4. Apply database migrations from a controlled CI/deployment environment with
   `python -m flask --app wsgi db upgrade` before promoting the deployment.
5. In production, verify `/health`, the main pages, `/static/assets/css/style.css`,
   `/favicon.ico`, and both cron endpoints. Vercel Cron runs only on production
   deployments and sends `Authorization: Bearer $CRON_SECRET` when that secret
   is configured. The feed job is scheduled every 15 minutes; the cleanup job
   runs daily at 04:13 UTC.

`vercel.json` requests a 30-second function duration. Confirm that the
project's Vercel plan allows that duration and the 15-minute cron frequency;
these plan limits and an actual deployment have not been verified here.

## Deploy to Railway

1. Provision PostgreSQL and Redis, then add a web service from this repository.
2. Set the required production variables and link `DATABASE_URL` and `REDIS_URL`
   to the provisioned services.
3. Configure the service to run the migration command before deployment and use
   the start command from `railway.toml`. Set `/health` as its health-check path.
4. For scheduled work, configure a Railway cron service or external scheduler to
   GET `/api/cron/fetch-feeds` and `/api/cron/cleanup` with
   `Authorization: Bearer $CRON_SECRET`. Keep cron credentials in the scheduler's
   secret store.

Railway has deprecated Config as Code for newly created services. `railway.toml`
is included for existing/legacy services that still support it; for a new
service, enter the equivalent build, pre-deploy migration, start, and health
check settings in Railway's dashboard. Railway's service behavior and an
actual deployment have not been verified here.

## Post-deploy checklist

- Confirm `/health` returns HTTP 200 and `{"status":"ok","database":"ok"}`.
- Verify the static stylesheet, screenshot, and favicon load with HTTP 200.
- Verify both cron routes reject a missing/incorrect bearer secret and accept a
  valid secret. Keep all feeds disabled until they have been reviewed.
- Confirm HTTPS redirects/canonical URLs and the secure session cookie.
- Check provider logs for startup, migration, database, Redis, and cron errors.
- Do not assume a passing CI run proves cloud networking, provider limits,
  scheduled invocation, or production credentials are correct.
