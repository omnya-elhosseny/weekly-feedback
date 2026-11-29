# Weekly Team Feedback Tool

Django application for a single team to collect Start / Stop / Continue feedback and run manually controlled retrospectives. The MVP uses a web process and PostgreSQL; it does not require a worker or recurring scheduler.

## Requirements

- Python 3.12 or newer
- Docker Compose for the local PostgreSQL service

Install Python dependencies and create a local environment file from the placeholder example:

```sh
python3 -m pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` for local use. Keep real credentials out of Git. Process environment variables override values loaded from `.env`.

| Variable | Example/default | Purpose |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Placeholder in `.env.example` | Django signing key. Use a unique, protected value outside local development. |
| `DJANGO_DEBUG` | `true` in `.env.example` | Set to `false` in a deployment. |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,testserver` | Comma-separated allowed hostnames. Set the deployed hostname. |
| `DB_ENGINE` | `django.db.backends.postgresql` in `.env.example` | PostgreSQL backend; use `django.db.backends.sqlite3` only for a local lightweight setup. |
| `DB_NAME` | `weekly_feedback` | Database name for PostgreSQL; SQLite database file path when using SQLite. |
| `DB_USER` | `weekly_feedback` | PostgreSQL username. |
| `DB_PASSWORD` | Local placeholder | PostgreSQL password. Replace it before starting the local database. |
| `DB_HOST` | `localhost` | Database host as seen by Django. |
| `DB_PORT` | `5433` | Host port mapped to PostgreSQL's container port `5432`. |
| `CELERY_BROKER_URL` | `redis://localhost:6379/0` | Redis broker URL shared by the web, worker, and scheduler processes. Keep any broker credentials in protected environment configuration. |
| `EMAIL_BACKEND` | Django console backend | Use `django.core.mail.backends.smtp.EmailBackend` for email delivery. |
| `EMAIL_HOST`, `EMAIL_PORT` | `localhost`, `25` | SMTP server host and port. |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Empty | SMTP credentials; keep them in protected environment settings. |
| `EMAIL_USE_TLS` | `false` | Set to `true` when required by the SMTP provider. |
| `DEFAULT_FROM_EMAIL` | `webmaster@localhost` | Sender address for onboarding invitations. |
| `TEAM_INVITATION_TTL_SECONDS` | `259200` | Invitation token lifetime in seconds (72 hours). |

## Run locally with PostgreSQL

Start PostgreSQL and wait for the health check:

```sh
docker compose up -d db
docker compose ps
```

Apply database migrations and start Django:

```sh
python3 manage.py migrate
python3 manage.py runserver
```

Open <http://127.0.0.1:8000/setup/> to create the team and its first administrator. Setup is disabled after the team exists. The administrator can then sign in at `/login/`.

Run the Django test suite with:

```sh
python3 manage.py test
```

Stop PostgreSQL while preserving its data with `docker compose down`. The command `docker compose down -v` deletes the local database volume and its data.

For a lightweight local run without Docker, set `DB_ENGINE=django.db.backends.sqlite3` and `DB_NAME` to a local SQLite file in `.env`.

## Deployment notes

Set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false`, `DJANGO_ALLOWED_HOSTS`, and the PostgreSQL connection variables in the deployment environment or a secret store. Do not commit production credentials or `.env` files. Ensure the PostgreSQL database is available before running migrations.

Apply migrations during release:

```sh
python3 manage.py migrate
```

Collect static assets during the build or release:

```sh
python3 manage.py collectstatic --noinput
```

Collected files are written to `STATIC_ROOT` (`staticfiles/`). Configure the production web server or static asset host to serve that directory under `STATIC_URL` (`/static/`). The Django development server is for local development; run the WSGI application with the production application server and place it behind the deployment's web server or proxy.

## Release checklist

- [ ] Configure a unique `DJANGO_SECRET_KEY` in protected environment settings.
- [ ] Set `DJANGO_DEBUG=false` and configure `DJANGO_ALLOWED_HOSTS` for the deployed hostname.
- [ ] Configure PostgreSQL credentials and verify database connectivity.
- [ ] Install the project requirements and run `python3 manage.py test`.
- [ ] Run `python3 manage.py migrate`.
- [ ] Run `python3 manage.py collectstatic --noinput` and verify static file serving.
- [ ] Start the Django WSGI application behind the production web server or proxy.
- [ ] Complete initial team and administrator setup if this is a new installation.

The MVP runs without a background worker or scheduler. Recurring cycles and worker deployment belong to the post-MVP backlog.

## Post-MVP worker and scheduler

The optional Redis broker can be started with Docker Compose:

```sh
docker compose up -d redis
```

Set the same `CELERY_BROKER_URL` in each process environment. For local development, run the processes in separate terminals:

```sh
python3 manage.py runserver
celery -A config worker --loglevel=INFO
celery -A config beat --loglevel=INFO
```

In deployment, run the Django WSGI web process, Celery worker, and Celery Beat as separate process roles. Each role needs the same application release, database settings, Django secret, and broker configuration. The worker can be restarted independently of the web process; the broker must be available for queued work. Beat sends due periodic work to the broker, while the worker executes it. Keep these services stopped or unconfigured where automated recurring cycle behavior is not enabled. Use an authenticated, network-restricted broker in production.

Beat checks for due cycle actions every five minutes. The jobs use the saved team-local schedule and persisted cycle week/state, so a delayed run catches up and a retry or worker restart does not duplicate a transition. Scheduled jobs operate on schedule-generated cycles. Without an optional team schedule, or for manually started MVP cycles, no scheduled transitions run.
