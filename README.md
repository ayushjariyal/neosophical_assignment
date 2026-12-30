# Events Platform

Backend for an events app with two roles. Facilitators create events and seekers search and enroll in them.

Built with Django 5.2, Django REST Framework, simplejwt and PostgreSQL.

## Live API

Base URL: https://neosophical-events-api.onrender.com/docs

It runs on a free plan and sleeps when idle, so the first request can take about a minute. Open https://neosophical-events-api.onrender.com/docs to try it in the browser. OTP emails may land in spam.

The scheduled emails run in the Docker setup below, not on the live API, because cron jobs are not part of the free plan.

## Run with Docker

```
cp .env.example .env
docker compose up --build
```

Set your own `SECRET_KEY` in `.env` first. The API runs on http://localhost:8000 and migrations run automatically.

Emails are printed in the console by default, so the signup OTP is visible with:

```
docker compose logs web
```

## Run without Docker for the app

Needs Python 3.12 and a PostgreSQL database. `docker compose up -d db` starts only the database.

```
python -m venv .venv
.venv\Scripts\activate          # Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py runserver
```

The scheduled emails are sent by this command, which should run every minute (docker compose does it in the `scheduler` service):

```
python manage.py send_scheduled_emails
```

## Tests

The database must be running.

```
python manage.py test
```

## Environment variables

| Name | Use |
|---|---|
| `SECRET_KEY` | Required. Signs the JWT tokens |
| `DEBUG` | `True` only for local work |
| `ALLOWED_HOSTS` | Allowed host names, separated by commas |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | PostgreSQL connection |
| `EMAIL_BACKEND` | Console by default. Use the SMTP backend for real emails |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` | SMTP details |
| `DEFAULT_FROM_EMAIL` | Sender address |

## API

### Swagger

Open `/docs` in the browser, for example http://localhost:8000/docs.

1. Run signup, verify-email and login with "Try it out".
2. Copy the `access` token from the login response.
3. Click **Authorize**, paste the token and use the other endpoints.

The token shows who is logged in, so paste the other one to switch between facilitator and seeker.

### Postman

Import `postman_collection.json` in Postman. Login saves the tokens for the other requests. The collection uses the live API, so change its `base_url` variable to `http://localhost:8000` for a local run. Set the two email variables to addresses you can open.

### Endpoints

| Method | Path | Who |
|---|---|---|
| POST | `/auth/signup` | Anyone |
| POST | `/auth/verify-email` | Anyone |
| POST | `/auth/resend-otp` | Anyone |
| POST | `/auth/login` | Anyone |
| POST | `/auth/refresh` | Anyone |
| GET | `/events` | Logged in |
| POST | `/events` | Facilitator |
| GET | `/events/<id>` | Logged in |
| PUT, PATCH, DELETE | `/events/<id>` | Creator of the event |
| GET | `/events/mine` | Facilitator |
| POST | `/events/<id>/enroll` | Seeker |
| POST | `/events/<id>/cancel` | Seeker |
| GET | `/enrollments/upcoming` | Seeker |
| GET | `/enrollments/past` | Seeker |

Search params for `GET /events`: `location`, `language`, `starts_after`, `starts_before`, `q`, `ordering` (`starts_at` or `-starts_at`), `page`, `page_size`.

Errors look like this (with `DEBUG=True`, unknown urls show the Django debug page instead):

```json
{ "detail": "This event is full.", "code": "event_full" }
```

## Design decisions

- **Profile model:** the default User model has no role or verified flag, so they are kept in a separate `Profile`.
- **Email as username:** `User.email` is not unique in Django but `username` is. The lowercase email is saved in both, so the database itself stops duplicate accounts.
- **OTP:** only the hash is stored. An OTP expires in 5 minutes and allows 5 wrong attempts. A new one can be requested once per minute.
- **Tokens:** access tokens last 15 minutes and refresh tokens 7 days. A refresh token works once and is then blacklisted.
- **Capacity:** the event row is locked while enrolling, so two seekers cannot take the last seat together. An empty capacity means unlimited seats.
- **Enrollments:** canceling keeps the row and changes its status. The unique rule covers only active rows, so the seeker can enroll again.
- **Upcoming enrollments** include events which are running now. Past means the event has ended.
- **Moved events:** if the start time changes, seekers get a new reminder.

## Tradeoffs

- **Command instead of Celery:** the scheduled emails need only one small job, so a command run every minute avoids Redis and a worker. Only one scheduler should run, otherwise an email can be sent twice.
- **OTP email is sent during the signup request:** this is simple and a failed email also cancels the signup, but signup is as slow as the mail server.
- **Exact match for location and language:** upper and lower case are ignored and the index can be used, but "Delhi" does not match "New Delhi".
- **Text search with `q`** uses a simple contains check. It is fine for a small table. A big one would need PostgreSQL full text search.
- **First error only:** the error format has one message, so validation returns the first problem and not all of them.
- **No rate limit on login:** a public deployment should add one, for example with DRF throttling.
