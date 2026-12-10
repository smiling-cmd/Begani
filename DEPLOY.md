# Deploying Begani (free tiers)

Order: backend (Render) → frontend (Vercel) → connect them → scheduler (GitHub) → Safaricom callback.

## 1. Backend on Render
1. Render → New → **Web Service** → connect `smiling-cmd/Begani`. (Or New → Blueprint, which reads `render.yaml`.)
   - Root directory `backend`, runtime Python, **Instance type: Free**.
   - Build: `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate`
   - Start: `gunicorn config.wsgi --bind 0.0.0.0:$PORT --workers 2 --timeout 60`
   - If Render asks for a card even on Free, use https://koyeb.com or https://railway.app with the same commands, or deploy from the Blueprint.
2. Environment variables (copy from your local `.env`; **use new secrets**, the old ones were in screenshots):
   `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY` (long random), `ENCRYPTION_KEY` (long random, never change it later),
   `DATABASE_URL` (Supabase Session pooler), `DJANGO_ALLOWED_HOSTS=<your-api>.onrender.com`,
   `AWS_*` (Supabase storage), `BREVO_API_KEY`, `DJANGO_DEFAULT_FROM_EMAIL` (a sender verified in Brevo),
   `GROQ_API_KEY`, `GOOGLE_CLIENT_ID`, `CRON_SECRET` (long random), `PLATFORM_COMMISSION_PERCENT`,
   and the `DARAJA_*` values below. Add `FRONTEND_URL` and `CORS_ALLOWED_ORIGINS` after step 2.
3. Open `https://<your-api>.onrender.com/api/auth/me/`: a 401 JSON reply means it is alive.
4. Create the admin: Render has no shell on Free, so run locally against the same database:
   `$env:DATABASE_URL="..."; python manage.py createsuperuser` (role must be admin; use `python manage.py shell` to set `role="admin"` if needed).

## 2. Frontend on Vercel
- Import the repo, root directory `frontend`, framework Vite.
- Env: `VITE_API_URL=https://<your-api>.onrender.com` (no trailing slash), `VITE_GOOGLE_CLIENT_ID` if you use Google sign-in.
- Deploy, then go back to Render and set `FRONTEND_URL=https://<app>.vercel.app` and `CORS_ALLOWED_ORIGINS=https://<app>.vercel.app`, then redeploy the backend.
- In Google Cloud Console add the Vercel URL to the OAuth client's authorised origins.

## 3. Scheduler (GitHub Actions, free)
Repo → Settings → Secrets and variables → Actions → add `BACKEND_URL` (the Render URL) and `CRON_SECRET` (same as Render).
The workflow `.github/workflows/scheduled-jobs.yml` then runs every 5 minutes and keeps the server awake.

## 4. M-Pesa (Daraja)
Set on Render: `DARAJA_ENV`, `DARAJA_CONSUMER_KEY`, `DARAJA_CONSUMER_SECRET`, `DARAJA_SHORTCODE`, `DARAJA_PASSKEY`,
`DARAJA_TRANSACTION_TYPE=CustomerBuyGoodsOnline`, `DARAJA_PARTY_B=<till>`,
`DARAJA_CALLBACK_SECRET=<long random>` and
`DARAJA_CALLBACK_URL=https://<your-api>.onrender.com/api/payments/daraja/callback/<same secret>/`.

## 5. Check before the demo
- Sign up a student, receive the email code.
- Book → therapist confirms → pay with the till → "Payment received" → therapist notified.
- Cancel a paid session → refund appears in Admin → Payments → mark sent with a code.
- Free Render sleeps after 15 min idle; the scheduler keeps it warm, but open the site once before presenting.
