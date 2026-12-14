# BEGANI - Share the load

BEGANI is a student wellbeing and counselling platform for mental health support.
It combines an AI companion, counsellor discovery and bookings, private chat,
mood tracking, wellbeing exercises, resources, activities, and role-based
administration.

**Live app:** https://begani.vercel.app

**Status:** Presented and approved as a BBIT final-year project. M-Pesa
STK Push payments and manual payouts are in use. Automatic B2C payouts have
been tested in the Safaricom sandbox and need a production Daraja account for
real payouts.

## Tech stack

- **Frontend:** React 19, Vite, React Router, Axios
- **Backend:** Django 6.1, Django REST Framework, Simple JWT
- **Database:** SQLite in local development; PostgreSQL for production
- **Integrations:** Groq (TUA), Mailjet or SMTP email, Google Sign-In,
  Safaricom Daraja M-Pesa, and S3-compatible object storage

## Main features

- Student registration with a `.ac.ke` university email, email verification,
  and password reset. Counsellors and admins are created by admins and are not
  limited to university emails
- TUA AI companion, with conversation retention and encryption
- Mood check-ins, a Journal page, insights, and wellbeing exercises
- School counsellor and private therapist profiles with photos
- Weekly availability for counsellors; past slots cannot be booked
- Booking requests, appointments, urgency escalation, and no-show reports
- Private messaging between students and counsellors, with a free intro
  limit for private therapists and locking while a session request awaits
  confirmation
- Resources, audio, and wellbeing activities
- Therapist dashboards and earnings (completed sessions, plus paid sessions
  that are coming up)
- Admin dashboards for users, resources, activities, payments, no-shows,
  reports, and platform configuration

## Project structure

```text
frontend/       React 19 + Vite application
backend/        Django REST Framework API
backend/config/ Django settings and project URLs
backend/*/      API apps for accounts, bookings, payments, and other features
DEPLOY.md       Production deployment instructions
```

## Prerequisites

- Python 3.12 or newer
- Node.js 20.19 or newer
- npm

## Local setup

### 1. Configure the backend

From the repository root on Windows:

```powershell
cd backend
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py runserver
```

The API runs at `http://127.0.0.1:8000`. Copying `.env.example` provides a
development configuration that uses SQLite and Django's console email backend.

Optional seed data:

```powershell
python manage.py seed_therapists
python manage.py seed_activities
python manage.py seed_articles
python manage.py seed_audio
```

### 2. Configure the frontend

Open a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

The frontend runs at `http://localhost:5173`. In local development it uses
`http://127.0.0.1:8000` as the API URL without requiring `VITE_API_URL`.

To configure a non-default API URL:

```text
VITE_API_URL=http://127.0.0.1:8000
VITE_GOOGLE_CLIENT_ID=<your Google OAuth web client ID>
```

Do not include a trailing slash in `VITE_API_URL`.

## Environment variables

Start from `backend/.env.example`. The main variables are:

| Variable | Purpose |
| --- | --- |
| `DJANGO_SECRET_KEY` | Django signing key |
| `DJANGO_DEBUG` | `True` for local development; `False` in production |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated allowed host names |
| `DATABASE_URL` | PostgreSQL or another Django database URL |
| `CORS_ALLOWED_ORIGINS` | Comma-separated frontend origins |
| `FRONTEND_URL` | Frontend origin used in password reset links |
| `ENCRYPTION_KEY` | Salt for private fields encrypted at rest |
| `GROQ_API_KEY` | Enables TUA AI responses |
| `GOOGLE_CLIENT_ID` | Enables Google Sign-In |
| `MAILJET_API_KEY`, `MAILJET_SECRET_KEY` | Mailjet email delivery |
| `DJANGO_DEFAULT_FROM_EMAIL` | Sender address for application email |
| `AWS_*` | Optional S3-compatible file storage |
| `DARAJA_*` | Safaricom Daraja payments and payouts |
| `CRON_SECRET` | Bearer secret for scheduled job requests |

Keep secrets in environment variables or the deployment platform's secret
store. Do not commit `.env`, and never change `ENCRYPTION_KEY` after private
data has been stored.

## Email

Local development uses Django's console email backend by default. New accounts
receive a six-digit verification code by email. The code is printed in the
backend terminal when it is not being delivered by a real provider.

For Mailjet, configure:

```text
DJANGO_EMAIL_BACKEND=anymail.backends.mailjet.EmailBackend
MAILJET_API_KEY=<Mailjet API key>
MAILJET_SECRET_KEY=<Mailjet secret key>
DJANGO_DEFAULT_FROM_EMAIL=Begani <no-reply@your-verified-domain>
```

Test delivery from the backend directory:

```powershell
python manage.py send_test_email you@example.com
```

## Scheduled jobs

Run all scheduled jobs once:

```powershell
python manage.py run_scheduled_jobs
```

The command is safe to repeat. It handles urgent-request escalation, booking
expiry, unpaid activity holds, retries payouts that were blocked only by missing
B2C setup, and retention cleanup. Use
`--only <job-name>` to run one job, or schedule the command regularly with a
cron service or hosted scheduler.

In production, the repository's GitHub Actions workflow calls the protected
`/api/admin/jobs/run/` endpoint every five minutes. Configure `BACKEND_URL`
and `CRON_SECRET` as repository secrets.

## Demo data

For presentations, seed a development database with students, therapists,
bookings, payments, refunds, no-show reports, activities, and admin reports:

```powershell
python manage.py seed_demo
python manage.py seed_demo --reset
```

Demo accounts use the `@begani.test` domain and the password
`Demo-Pass-2026`. Useful accounts include:

- Admin: `demo.admin@begani.test`
- Student: `demo.student1@begani.test`

The command refuses to run against a production database unless `--force` is
provided.

## Checks

Backend tests:

```powershell
cd backend
python manage.py test
```

Frontend lint and production build:

```powershell
cd frontend
npm run lint
npm run build
```

Use both frontend and backend checks after changes that cross API and UI
boundaries.

## Payments and media

BEGANI uses Safaricom Daraja for M-Pesa STK Push payments and may use Daraja
B2C for therapist payouts. Begani holds no money: students pay the university
Paybill or Till, and admins send refunds and record the M-Pesa code.

Payouts to counsellors can be automatic (Daraja B2C) or manual. In Admin
Payments, **Record manual payout** is available for pending and failed
payouts, and for an automatic payout that has had no result from Safaricom for
15 minutes. Check the transfer with Safaricom first so no one is paid twice.
The admin payouts screen shows a readiness checklist for the B2C settings. Review and configure all `DARAJA_*` variables in
`backend/.env.example`, and expose public HTTPS callback URLs in production.
For B2C, `DARAJA_B2C_RESULT_URL` and `DARAJA_B2C_TIMEOUT_URL` must be https
and contain the exact `DARAJA_CALLBACK_SECRET` in the path, and the security
credential must belong to the same shortcode (no quote marks or spaces). In
the Safaricom sandbox the shortcode and credential rotate, and the only test
phone is `254708374149`. Do not enable live payouts until Safaricom has
enabled B2C for the shortcode and the callback credentials have been verified.
Rotate any secret that has been shared outside the deployment platform.

By default, uploaded media is stored on the local filesystem. For persistent
production uploads, configure an S3-compatible storage bucket. Existing local
files can be copied to the configured bucket with:

```powershell
python manage.py upload_media
```

Students and admins can optionally add a profile photo in Settings. Therapist
photos are required when an admin creates or approves a therapist. Admins can
also upload an optional photo for each activity; uploaded activity photos take
precedence over the built-in activity artwork. Profile and activity photo
uploads are limited to 5 MB.

## Deployment

The current deployment layout uses:

- Django API on Railway
- React/Vite frontend on Vercel
- PostgreSQL on Supabase
- GitHub Actions for scheduled jobs

Follow [DEPLOY.md](DEPLOY.md) for the deployed service names, required
environment variables, callbacks, and final smoke checks.
