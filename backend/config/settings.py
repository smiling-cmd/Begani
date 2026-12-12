import os
import warnings
from datetime import timedelta
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

load_dotenv()


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: tuple[str, ...] = ()) -> list[str]:
    value = os.environ.get(name)
    if not value:
        return list(default)
    return [item.strip() for item in value.split(",") if item.strip()]


# Build paths inside the project.
BASE_DIR = Path(__file__).resolve().parent.parent


# Salt for encrypted private fields. The key is derived from DJANGO_SECRET_KEY and this value.
# Keep it private, back it up separately from the database, and never change it after data is stored.
SALT_KEY = os.environ.get("ENCRYPTION_KEY", "")


# SECURITY WARNING: do not run with debug enabled in production.
DEBUG = env_bool("DJANGO_DEBUG", False)

if not DEBUG and not SALT_KEY:
    warnings.warn(
        "ENCRYPTION_KEY is not set. Private text is still encrypted, "
        "but set it before real data is stored."
    )

# SECURITY WARNING: keep the production secret key secret.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "django-insecure-fallback-key-for-dev-only"
    else:
        raise ImproperlyConfigured(
            "Set DJANGO_SECRET_KEY (and DJANGO_DEBUG=0) before running the server."
        )

ALLOWED_HOSTS = env_list(
    "DJANGO_ALLOWED_HOSTS", ("localhost", "127.0.0.1", "testserver")
)


# Application definition

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "wellbeing",
    "tua",
    "counsellors",
    "messaging",
    "bookings",
    "payments",
    "activities",
    "notifications",
    "resources",
    "administration",
    "rest_framework",
    "corsheaders",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# Database
# https://docs.djangoproject.com/en/6.1/ref/settings/#databases

DATABASES = {
    "default": dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=600,
        conn_health_checks=True,
    )
}


# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = "en-us"

TIME_ZONE = os.environ.get("DJANGO_TIME_ZONE", "UTC")

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# Uploaded files (covers, audio, student photos, counsellor documents).
# Without AWS_STORAGE_BUCKET_NAME they are saved on the server's disk, which free hosts erase on every deploy.
# With it they go to any S3-compatible bucket (Cloudflare R2, Supabase Storage, AWS S3, Backblaze B2).
# The bucket stays private: the API hands out links that expire (AWS_QUERYSTRING_EXPIRE seconds).
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
if os.environ.get("AWS_STORAGE_BUCKET_NAME"):
    STORAGES["default"] = {"BACKEND": "storages.backends.s3.S3Storage"}
    AWS_STORAGE_BUCKET_NAME = os.environ["AWS_STORAGE_BUCKET_NAME"]
    AWS_ACCESS_KEY_ID = os.environ.get("AWS_ACCESS_KEY_ID", "")
    AWS_SECRET_ACCESS_KEY = os.environ.get("AWS_SECRET_ACCESS_KEY", "")
    AWS_S3_ENDPOINT_URL = os.environ.get("AWS_S3_ENDPOINT_URL") or None
    AWS_S3_REGION_NAME = os.environ.get("AWS_S3_REGION_NAME") or None
    AWS_S3_SIGNATURE_VERSION = "s3v4"
    AWS_QUERYSTRING_AUTH = True
    AWS_QUERYSTRING_EXPIRE = int(os.environ.get("AWS_QUERYSTRING_EXPIRE", "21600"))
    AWS_DEFAULT_ACL = None
    AWS_S3_FILE_OVERWRITE = False
    AWS_S3_ADDRESSING_STYLE = os.environ.get("AWS_S3_ADDRESSING_STYLE", "path")


# Email
# https://docs.djangoproject.com/en/6.1/topics/email/#topic-email-configuration

EMAIL_BACKEND = os.environ.get(
    "DJANGO_EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend"
    if DEBUG
    else "django.core.mail.backends.smtp.EmailBackend",
)
EMAIL_HOST = os.environ.get("DJANGO_EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("DJANGO_EMAIL_PORT", "25"))
EMAIL_HOST_USER = os.environ.get("DJANGO_EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("DJANGO_EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("DJANGO_EMAIL_USE_TLS", False)
EMAIL_USE_SSL = env_bool("DJANGO_EMAIL_USE_SSL", False)
DEFAULT_FROM_EMAIL = os.environ.get(
    "DJANGO_DEFAULT_FROM_EMAIL", "Begani <no-reply@begani.app>"
)

if EMAIL_USE_TLS and EMAIL_USE_SSL:
    raise ImproperlyConfigured(
        "Set only one of DJANGO_EMAIL_USE_TLS or DJANGO_EMAIL_USE_SSL."
    )

# Brevo's API can remain enabled for existing deployments.
if EMAIL_BACKEND == "anymail.backends.mailjet.EmailBackend":
    MAILJET_API_KEY = os.environ.get("MAILJET_API_KEY", "")
    MAILJET_SECRET_KEY = os.environ.get("MAILJET_SECRET_KEY", "")
    if not MAILJET_API_KEY or not MAILJET_SECRET_KEY:
        raise ImproperlyConfigured(
            "Set both MAILJET_API_KEY and MAILJET_SECRET_KEY "
            "when using the Mailjet email backend."
        )
    ANYMAIL = {
        "MAILJET_API_KEY": MAILJET_API_KEY,
        "MAILJET_SECRET_KEY": MAILJET_SECRET_KEY,
    }
    INSTALLED_APPS = [*INSTALLED_APPS, "anymail"]
elif os.environ.get("BREVO_API_KEY"):
    EMAIL_BACKEND = "anymail.backends.brevo.EmailBackend"
    ANYMAIL = {"BREVO_API_KEY": os.environ["BREVO_API_KEY"]}
    INSTALLED_APPS = [*INSTALLED_APPS, "anymail"]

AUTH_USER_MODEL = "accounts.User"

# Where emailed links (password reset) should point: the React app's address.
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:5173").rstrip("/")
# Seconds a password-reset link stays valid (default 1 hour).
PASSWORD_RESET_TIMEOUT = int(os.environ.get("PASSWORD_RESET_TIMEOUT", "3600"))

# Google Sign-In: the OAuth "Web application" client ID from Google Cloud Console.
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")

# M-Pesa STK Push through Safaricom Daraja. Keys live only in the environment, never in git.
DARAJA_ENV = os.environ.get("DARAJA_ENV", "sandbox")  # sandbox | production
DARAJA_CONSUMER_KEY = os.environ.get("DARAJA_CONSUMER_KEY", "")
DARAJA_CONSUMER_SECRET = os.environ.get("DARAJA_CONSUMER_SECRET", "")
# In the sandbox these default to Safaricom's public test values (the same for every developer), so
# only the consumer key and secret are needed. For a real till or Paybill set all of them yourself.
DARAJA_SANDBOX = DARAJA_ENV != "production"
DARAJA_SHORTCODE = os.environ.get(
    "DARAJA_SHORTCODE", "174379" if DARAJA_SANDBOX else ""
)
DARAJA_PASSKEY = os.environ.get(
    "DARAJA_PASSKEY",
    (
        "bfb279f9aa9bdbcf158e97dd71a467cd2e0c893059b10f78e6b72ada1ed2c919"
        if DARAJA_SANDBOX
        else ""
    ),
)
# CustomerPayBillOnline for the sandbox and for a Paybill, CustomerBuyGoodsOnline for a real Till.
DARAJA_TRANSACTION_TYPE = os.environ.get(
    "DARAJA_TRANSACTION_TYPE", "CustomerPayBillOnline"
)
# For a Till, PartyB is the till number (it can differ from the shortcode that signs the request).
# Empty means "same as the shortcode", which is what the sandbox uses.
DARAJA_PARTY_B = os.environ.get("DARAJA_PARTY_B", "")
# Safaricom posts the result to this HTTPS URL. The secret in the path stops anyone else posting fake results.
# Needs a public address (e.g. your deployed backend URL); on localhost leave it, the app checks with Safaricom itself.
DARAJA_CALLBACK_SECRET = os.environ.get("DARAJA_CALLBACK_SECRET", "change-me")
DARAJA_CALLBACK_URL = os.environ.get(
    "DARAJA_CALLBACK_URL",
    f"https://example.com/api/payments/daraja/callback/{DARAJA_CALLBACK_SECRET}/",
)
# B2C payouts require a Safaricom-approved initiator and a SecurityCredential encrypted
# with the Daraja certificate. Keep these values in the environment, never in source control.
# Optional: the shortcode that sends B2C payouts. Empty means "use DARAJA_SHORTCODE".
# In the sandbox the B2C shortcode (for example 600984) differs from the STK one (174379).
DARAJA_B2C_SHORTCODE = os.environ.get("DARAJA_B2C_SHORTCODE", "")
DARAJA_B2C_INITIATOR_NAME = os.environ.get("DARAJA_B2C_INITIATOR_NAME", "")
DARAJA_B2C_SECURITY_CREDENTIAL = os.environ.get(
    "DARAJA_B2C_SECURITY_CREDENTIAL", ""
)
DARAJA_B2C_RESULT_URL = os.environ.get("DARAJA_B2C_RESULT_URL", "")
DARAJA_B2C_TIMEOUT_URL = os.environ.get("DARAJA_B2C_TIMEOUT_URL", "")
DARAJA_B2C_COMMAND_ID = os.environ.get(
    "DARAJA_B2C_COMMAND_ID", "SalaryPayment"
)


REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "tua_chat": os.environ.get("TUA_CHAT_RATE_LIMIT", "30/hour"),
        "password_reset": os.environ.get("PASSWORD_RESET_RATE_LIMIT", "10/hour"),
        "email_code": os.environ.get("EMAIL_CODE_RATE_LIMIT", "30/hour"),
        "google_login": os.environ.get("GOOGLE_LOGIN_RATE_LIMIT", "30/hour"),
        "payment_start": os.environ.get("PAYMENT_START_RATE_LIMIT", "20/hour"),
    },
}


CORS_ALLOW_ALL_ORIGINS = env_bool("CORS_ALLOW_ALL_ORIGINS", DEBUG)
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOWED_ORIGINS = env_list(
    "CORS_ALLOWED_ORIGINS",
    (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ),
)

# HTTPS hardening for production (the hosting reverse proxy terminates TLS and sets X-Forwarded-Proto).
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "3600"))
    SECURE_CONTENT_TYPE_NOSNIFF = True

# Secret for POST /api/admin/jobs/run/ (the scheduler). Leave empty to switch that endpoint off.
CRON_SECRET = os.environ.get("CRON_SECRET", "")

# Commission applied to completed sessions when no Payout record exists yet.
PLATFORM_COMMISSION_PERCENT = os.environ.get("PLATFORM_COMMISSION_PERCENT", "10")


SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=60),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
}
