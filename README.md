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
+
+## Architecture and code map
+
+### System overview
+
+This is a single-team Django application. The browser communicates with Django through server-rendered HTML pages and form submissions. Django handles authentication, validation, authorization, business rules, and persistence through its ORM. PostgreSQL is the configured default database; SQLite can be selected for lightweight local use. Optional recurring cycle work runs through Celery Beat, a Redis broker, and Celery workers. Invitation email is sent through Django's email backend.
+
+```mermaid
+flowchart LR
+    Browser[Member or administrator browser] --> URLs[config.urls]
+    URLs --> Views[Django views]
+    Views --> Forms[Forms and validation]
+    Views --> Services[Business services and queries]
+    Forms --> Views
+    Services --> ORM[Django ORM and models]
+    Views --> Templates[Server-rendered templates]
+    ORM --> DB[(PostgreSQL or configured database)]
+    Beat[Celery Beat] --> Redis[(Redis broker)]
+    Redis --> Worker[Celery worker]
+    Worker --> Scheduler[Cycle scheduler]
+    Scheduler --> ORM
+    Views --> Email[Django email backend]
+```
+
+The main web routes are declared in [`config/urls.py`](config/urls.py). Database, middleware, template, email, and Celery settings are in [`config/settings.py`](config/settings.py). The architecture described here follows the implementation in the repository; the optional schedule and invitation code is present even though the MVP can run without a worker.
+
+### Main modules and responsibilities
+
+| Module | Responsibility and key code |
+| --- | --- |
+| `config/` | Project configuration and integration setup. `settings.py` configures Django apps, middleware, database, templates, email, and periodic Celery jobs. `urls.py` maps HTTP paths to views. `celery.py` constructs the Celery application and discovers tasks. [`manage.py`](manage.py) is the command-line entry point and [`config/wsgi.py`](config/wsgi.py) exposes the WSGI application. |
+| `teams/` | Single-team setup, membership administration, invitation flow, and optional schedule settings. Key functions: `teams.views.setup`, `member_management`, `remove_member`, `schedule_settings`, `invitation_management`, and `accept_invitation`; forms in `teams/forms.py`; authorization decorators in `teams/decorators.py`; models in `teams/models.py`. |
+| `cycles/` | Cycle data and lifecycle. `cycles.services.start_cycle`, `open_retrospective`, and `close_cycle` implement administrator actions. `cycles.scheduler.start_due_cycles`, `open_due_retrospectives`, and `close_due_cycles` implement scheduled transitions. `cycles.tasks` exposes those functions as Celery tasks, while `cycles.views` serves controls and administrator history. |
+| `feedback/` | Feedback validation, persistence, privacy, and board rendering. `feedback.views.submit`, `board`, `edit`, and `remove` handle HTTP requests. `feedback.services` implements transactional submission/edit/delete operations. `feedback.queries` scopes personal feedback and decides whether a shared board is visible. |
+| `pages/` | Public home page and authenticated workspace dashboard, through `pages.views.home` and `dashboard`. |
+| `health/` | Basic health endpoint: `health.views.health_check` returns plain-text `OK`. |
+| `templates/`, app `templates/`, `static/` | Django HTML templates render view contexts; `templates/base.html` is the shared layout and `static/css/site.css` contains the stylesheet. There is no separate frontend application in the repository. |
+
+### How modules communicate
+
+For web requests, `config/urls.py` dispatches to a view. Views use decorators to enforce login and membership requirements, forms to validate input, and ORM queries or service functions to read or change data. Services use models and Django transactions for rules that need consistent enforcement across requests. Views then pass data to Django templates with `render`, or redirect after successful form actions.
+
+For example, `feedback.views.submit` validates `FeedbackSubmissionForm`, calls `feedback.services.submit_feedback`, and renders or redirects. The service checks membership and cycle state, then writes a `Feedback` row through the ORM. The board path calls `feedback.queries.can_view_shared_board` before loading all entries for display. Relevant code: `feedback/views.py`, `feedback/forms.py`, `feedback/services.py`, and `feedback/queries.py`.
+
+For scheduled work, Celery Beat publishes the configured task names to Redis. `cycles.tasks` calls functions in `cycles.scheduler`, which query `TeamSchedule` and `Cycle` and persist due state transitions. Invitation views call Django's `send_mail`; the configured email backend controls whether mail is written to the console or sent through SMTP.
+
+### User interaction to database flows
+
+**Feedback submission:** An active member submits the form at `/feedback/submit/`. `feedback.views.submit` selects an active cycle for that member's team and checks for the member's existing entry. On a valid POST, `feedback.services.submit_feedback` rechecks active membership, locks the cycle row, permits only `open` or `retrospective` cycles, checks for duplicates, and creates the entry inside a transaction. The database uniqueness constraint on `(cycle, author)` is an additional duplicate guard. The view reports success or validation/business-rule errors and redirects or renders the form.
+
+**Shared retrospective board:** `feedback.views.board` selects a retrospective cycle belonging to the requester's team. `feedback.queries.can_view_shared_board` requires active membership, matching team, retrospective state, and the requester's own submission for that cycle. Only then does the view load all feedback entries and render non-empty Start, Stop, and Continue categories.
+
+**Manual cycle actions:** An administrator posts an action to `/team/cycle/`. `cycles.views.cycle_controls` dispatches to the corresponding function in `cycles.services`. The service checks administrator membership, locks cycle rows for transitions, validates the current state, and saves the new state and timestamp.
+
+**Invitation acceptance:** An administrator enters an email in `teams.views.invitation_management`. The view generates a random token, stores only its SHA-256 digest and expiry, and emails a URL containing the token. `teams.views.accept_invitation` rechecks and locks the invitation, validates the account details, creates or reactivates a user and membership, and records acceptance inside a transaction. The invitation form's password validation is in `teams/forms.py`.
+
+**Scheduled lifecycle:** The three tasks configured in `config/settings.py` run every five minutes when Celery Beat and a worker are running. `cycles.scheduler` computes due times in each team's IANA timezone and transitions schedule-generated cycles. These functions use database transactions and row locks when changing cycle state.
+
+### Database schema and relationships
+
+The project uses Django's configured user model plus the following application models:
+
+| Model | Fields and relationships |
+| --- | --- |
+| `Team` | Name and creation timestamp. Its fixed primary key and database check constraint restrict the installation to team ID 1. Defined in `teams/models.py`. |
+| `Membership` | Foreign key to `Team`; one-to-one link to a user; role (`admin` or `member`); active flag; creation timestamp. A conditional unique constraint permits at most one active administrator. Defined in `teams/models.py`. |
+| `TeamSchedule` | One-to-one link to `Team`; cycle start, retrospective open, and close local times; timezone; update timestamp. Defined in `teams/models.py`. |
+| `Invitation` | Foreign key to `Team`; email; unique token digest; foreign key to inviting user; creation, expiry, and optional acceptance timestamps. Defined in `teams/models.py`. |
+| `Cycle` | Foreign key to `Team`; state; start, retrospective-open, and close timestamps; optional scheduled week. Constraints validate state/timestamp consistency, allow at most one active cycle per team, and prevent duplicate scheduled cycles per team and week. Defined in `cycles/models.py`. |
+| `Feedback` | Foreign keys to `Cycle` and author user; Start, Stop, and Continue text; creation and update timestamps. Unique on `(cycle, author)`. Defined in `feedback/models.py`. |
+
+The resulting relationships are: a team has many memberships, cycles, and invitations; it may have one schedule; a cycle has many feedback entries; a user has at most one membership and may author many feedback entries. Foreign-key deletion policies protect cycle/user records referenced by feedback or membership; schedules and invitations cascade when a team is deleted. Django's built-in authentication tables also store user and session data.
+
+### Business rules and access boundaries
+
+- **One team per installation:** `Team`'s primary key/check constraint and `teams.views.setup` prevent a second team from being created.
+- **Member/admin permissions:** `active_team_member_required` in `teams/decorators.py` requires an authenticated active member. `active_admin_required` additionally requires the admin role. The views scope requested cycles and team data to the requester's team.
+- **Cycle transitions:** Supported states are `open`, `retrospective`, and `closed`. Service functions permit opening a retrospective only from `open`, and closing from either active state. Database constraints enforce allowed state/timestamp combinations and one active cycle per team.
+- **Feedback privacy:** Before retrospective state, personal queries return only the requester's own entries. The shared board requires a submitted entry by that requester. Closed-cycle history is served by administrator-only views in `cycles/views.py`.
+- **Feedback ownership and editing window:** Feedback edit/delete queries are limited to the author and team. The service functions recheck ownership, membership, and cycle state; edits and deletions are available only while the cycle is open or in retrospective.
+- **One submission per cycle:** Both service checks and the unique database constraint enforce one feedback record per author per cycle.
+- **Schedule input and time handling:** `TeamScheduleForm` validates IANA timezone names and requires strictly increasing start, retrospective, and close times. `cycles.scheduler._resolve_local_time` resolves ambiguous daylight-saving times using the first fold and shifts nonexistent local times forward.
+- **Invitation security/lifetime:** Invitation URLs use random tokens, but the database stores a digest. Expired, accepted, or invalid tokens are rejected; the expiry duration is configurable with `TEAM_INVITATION_TTL_SECONDS`.
+
+### Dependencies and integrations
+
+- **Django 6.1** provides the web framework, ORM, authentication, forms, templates, and email API. **python-dotenv** loads an optional `.env` file. **psycopg** provides PostgreSQL connectivity. Versions are listed in `requirements.txt`.
+- **PostgreSQL** is the configured default database; database backend and connection details come from environment variables in `config/settings.py`. SQLite can be selected for local use.
+- **Celery and Redis** provide optional periodic task dispatch. `docker-compose.yml` defines local PostgreSQL and Redis services.
+- **Email backend:** Django's console backend is the default. SMTP can be selected with `EMAIL_BACKEND` and related environment variables; invitation delivery uses `django.core.mail.send_mail` in `teams/views.py`.
+- No external application API or separate frontend framework is present in the source tree.
+
+### Critical entry points
+
+- `manage.py` — Django management command entry point.
+- `config/wsgi.py` — WSGI application entry point; `config/urls.py` — HTTP route table.
+- `config/celery.py` — Celery application entry point; `cycles/tasks.py` — periodic task functions.
+- `teams.views.setup` — initial team and administrator creation, available only before a team exists.
+- `health.views.health_check` — `/health/` endpoint.
+
+The architecture review above describes implemented source behavior and configuration. It does not assume a particular production hosting topology beyond the WSGI, database, and optional worker processes documented here.