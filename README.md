# BEGANI — Share the load.

A student wellbeing and counselling web app: an AI companion (TUA), booking and chat with counsellors and
therapists, mood check-ins and journalling, wellbeing activities, resources, and an admin portal.

- **Frontend:** React 19 + Vite + React Router (`frontend/`)
- **Backend:** Django REST Framework + JWT (`backend/`)
- **Roles:** student, therapist (school counsellor or private), admin

## Run it locally

Backend (Python 3.12+):

```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # then fill in the values
python manage.py migrate
python manage.py seed_audio                            # optional: sample wellbeing audio
python manage.py runserver                             # http://127.0.0.1:8000
```

Frontend (Node 20+):

```bash
cd frontend
npm install
npm run dev                                            # http://localhost:5173
```

## Checks

```bash
cd backend && python manage.py test                    # backend tests
cd frontend && npm run lint && npm run build           # lint and production build
```

## Sign-up email codes

New students get a 6-digit code by email (valid 10 minutes, 5 tries). While developing, the code is printed in the backend terminal. For real emails set these before starting the backend:

```
DJANGO_EMAIL_HOST=smtp.gmail.com
DJANGO_EMAIL_PORT=587
DJANGO_EMAIL_USE_TLS=True
DJANGO_EMAIL_HOST_USER=you@gmail.com
DJANGO_EMAIL_HOST_PASSWORD=<app password>
DJANGO_DEFAULT_FROM_EMAIL=Begani <you@gmail.com>
DJANGO_EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
```

With a Gmail address, use an App Password (Google Account, Security, 2-Step Verification, App passwords), not your normal password.

## Scheduled jobs

One command does all the timed work (urgent requests moving to the next counsellor after 15 minutes, expiring unanswered booking requests, unpaid activity holds, payouts, and the retention purges). It is safe to run repeatedly:

```
python manage.py run_scheduled_jobs
```

Run it every minute from cron (`* * * * * cd /path/backend && python manage.py run_scheduled_jobs`) or any scheduler on your host. Use `--only payouts` to run a single job.

## Notes

- Private chats, journals, TUA conversations and counsellor reports are encrypted at rest; set `ENCRYPTION_KEY`
  in production (see `backend/.env.example`).
- Payments use M-Pesa STK Push through Safaricom Daraja; set the `DARAJA_*` variables (see `backend/.env.example`) and a public HTTPS callback URL in production. Refunds and counsellor payouts are sent by university admins by M-Pesa and recorded on the admin Payments page.
- Run `python manage.py purge_tua_conversations` on a daily schedule to clear expired TUA chats.

## Demo data

For presentations, fill a development database with demo students, bookings, payments, refunds, no-show reports and activity sign-ups so the admin reports show real numbers:

```
python manage.py seed_demo            # add the data (skips if already there)
python manage.py seed_demo --reset    # remove it and add it again
```

Demo accounts use `@begani.test` addresses and the password `Demo-Pass-2026` (admin: `demo.admin@begani.test`, student: `demo.student1@begani.test`). It only runs with `DEBUG` on, or with `--force`.
