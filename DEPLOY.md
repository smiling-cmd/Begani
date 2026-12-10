# Deploying Begani

Current deployment: backend on Railway, frontend on Vercel, PostgreSQL on Supabase.

## 1. Backend on Railway

The `begani-api` service is deployed from the `backend` directory.

- Build command: `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate`
- Start command: `gunicorn config.wsgi --bind 0.0.0.0:$PORT --workers 2 --timeout 60`
- Healthcheck path: `/admin/login/` (returns 200; `/api/auth/me/` correctly returns 401 when unauthenticated).
- Set variables on the backend service:
  - `DJANGO_DEBUG=0`
  - `DJANGO_SECRET_KEY` and `ENCRYPTION_KEY` (keep both secret; do not change the encryption key after storing encrypted data)
  - `DATABASE_URL` (Supabase Connect → Session pooler → URI; URL-encode special characters in the password)
  - `DJANGO_ALLOWED_HOSTS=begani-api-production-9693f5f5.up.railway.app,healthcheck.railway.app`
  - `DJANGO_EMAIL_BACKEND=anymail.backends.mailjet.EmailBackend`
  - `MAILJET_API_KEY` and `MAILJET_SECRET_KEY` (enter both as Railway secrets)
  - `DJANGO_DEFAULT_FROM_EMAIL` (sender address verified in Mailjet)
  - `GROQ_API_KEY`, `GOOGLE_CLIENT_ID`, `CRON_SECRET`, `PLATFORM_COMMISSION_PERCENT`, and required `DARAJA_*` settings
  - `AWS_*` if using remote object storage for uploaded files
- Verify the service at `https://begani-api-production-9693f5f5.up.railway.app/api/auth/me/`. An unauthenticated 401 response is expected and confirms the API is reachable.
- Create the initial admin using Railway's service shell: `python manage.py createsuperuser`. The custom user manager defaults the role to admin.

## 2. Frontend on Vercel

- Import the repository with `frontend` as the root directory and Vite as the framework.
- Set `VITE_API_URL=https://begani-api-production-9693f5f5.up.railway.app` (no trailing slash) and `VITE_GOOGLE_CLIENT_ID` if using Google sign-in.
- Deploy the frontend. Then set `FRONTEND_URL` and `CORS_ALLOWED_ORIGINS` on the Railway backend service to the deployed Vercel origin, for example `https://<app>.vercel.app`.
- Add the Vercel origin to the Google OAuth client's authorized origins if using Google sign-in.

## 3. Scheduled jobs

In GitHub repository **Settings → Secrets and variables → Actions**, set:

- `BACKEND_URL`: Railway backend URL, without a trailing slash.
- `CRON_SECRET`: same secret configured on Railway.

The scheduled workflow calls the backend every five minutes to run expiry, escalation, payout, and retention jobs.

## 4. M-Pesa (Daraja)

Set the required `DARAJA_*` values on the Railway backend service. The callback URL must use the live Railway domain and the same callback secret configured in the callback path:

`https://begani-api-production-9693f5f5.up.railway.app/api/payments/daraja/callback/<same secret>/`

Keep B2C result and timeout URLs on the same public HTTPS backend. Do not enable live payouts until Safaricom has enabled B2C for the shortcode and the credentials/callbacks have been verified.

## 5. Final checks

- Sign up a student and confirm delivery of the verification email.
- Test email with `python manage.py send_test_email <your email>` from the backend service environment.
- Book a session, confirm it as the therapist, and test the payment flow in the intended Daraja environment.
- Confirm payment and payout evidence in the therapist and admin dashboards.
- Check Railway logs after deployment and keep provider credentials only in environment variables.

`render.yaml` is retained only for an optional Render deployment; it is not used by the current Railway service.
