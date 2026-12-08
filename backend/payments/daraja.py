"""Safaricom Daraja client for M-Pesa STK Push and transaction queries."""
import base64
import hashlib
import hmac
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone


class DarajaError(Exception):
    pass


class DarajaNotConfigured(DarajaError):
    pass


def base_url():
    environment = settings.MPESA_ENVIRONMENT.strip().lower()
    if environment == "sandbox":
        return "https://sandbox.safaricom.co.ke"
    if environment == "production":
        return "https://api.safaricom.co.ke"
    raise DarajaNotConfigured("Set MPESA_ENVIRONMENT to sandbox or production.")


def normalize_phone(raw):
    """Return +2547XXXXXXXX / +2541XXXXXXXX or None."""
    digits = re.sub(r"[\s\-()]", "", raw or "")
    if digits.startswith("+"):
        digits = digits[1:]
    if digits.startswith("0") and len(digits) == 10:
        digits = "254" + digits[1:]
    elif len(digits) == 9 and digits[0] in "71":
        digits = "254" + digits
    if re.fullmatch(r"254[71]\d{8}", digits):
        return "+" + digits
    return None


def _credentials():
    key = settings.MPESA_CONSUMER_KEY
    secret = settings.MPESA_CONSUMER_SECRET
    if not key or not secret:
        raise DarajaNotConfigured("M-Pesa payments are not configured.")
    return key, secret


def get_token():
    key, secret = _credentials()
    cache_key = "daraja_token_" + hashlib.sha256(f"{key}:{secret}".encode()).hexdigest()
    token = cache.get(cache_key)
    if token:
        return token
    try:
        response = requests.get(
            base_url() + "/oauth/v1/generate?grant_type=client_credentials",
            auth=(key, secret),
            timeout=20,
        )
        body = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise DarajaError("Could not reach the M-Pesa payment service.") from exc
    if not response.ok or not isinstance(body, dict) or not body.get("access_token"):
        raise DarajaError("Could not authenticate with the M-Pesa payment service.")
    token = body["access_token"]
    try:
        expires_in = int(body.get("expires_in", 3600))
    except (TypeError, ValueError):
        expires_in = 3600
    cache.set(cache_key, token, timeout=max(expires_in - 60, 1))
    return token


def _request(method, path, **kwargs):
    headers = kwargs.pop("headers", {})
    headers["Authorization"] = f"Bearer {get_token()}"
    headers.setdefault("Content-Type", "application/json")
    try:
        response = requests.request(
            method, base_url() + path, headers=headers, timeout=20, **kwargs
        )
        body = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise DarajaError("Could not reach the M-Pesa payment service.") from exc
    if not isinstance(body, dict):
        raise DarajaError("Unexpected response from the M-Pesa payment service.")
    if not response.ok or body.get("errorMessage"):
        raise DarajaError(body.get("errorMessage") or "M-Pesa payment request failed.")
    return body


def callback_url():
    url = settings.MPESA_CALLBACK_URL.strip()
    token = settings.MPESA_CALLBACK_TOKEN
    if not url or not token:
        raise DarajaNotConfigured("Set the public M-Pesa callback URL and callback token.")
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["token"] = token
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def valid_callback_token(token):
    expected = settings.MPESA_CALLBACK_TOKEN
    return bool(expected and token and hmac.compare_digest(expected, token))


def stk_push(*, phone, amount_kes):
    shortcode = settings.MPESA_SHORTCODE
    passkey = settings.MPESA_PASSKEY
    if not shortcode or not passkey:
        raise DarajaNotConfigured("M-Pesa payments are not configured.")

    timestamp = timezone.localtime(
        timezone.now(), ZoneInfo("Africa/Nairobi")
    ).strftime("%Y%m%d%H%M%S")
    password = base64.b64encode(f"{shortcode}{passkey}{timestamp}".encode()).decode()
    phone_number = phone.lstrip("+")
    body = _request(
        "POST",
        "/mpesa/stkpush/v1/processrequest",
        json={
            "BusinessShortCode": shortcode,
            "Password": password,
            "Timestamp": timestamp,
            "TransactionType": "CustomerPayBillOnline",
            "Amount": int(amount_kes),
            "PartyA": phone_number,
            "PartyB": shortcode,
            "PhoneNumber": phone_number,
            "CallBackURL": callback_url(),
            "AccountReference": settings.MPESA_ACCOUNT_REFERENCE[:12],
            "TransactionDesc": settings.MPESA_TRANSACTION_DESC[:13],
        },
    )
    if str(body.get("ResponseCode")) != "0":
        raise DarajaError(body.get("ResponseDescription") or "Could not start the M-Pesa prompt.")
    if not body.get("CheckoutRequestID") or not body.get("MerchantRequestID"):
        raise DarajaError("M-Pesa did not return a checkout request ID.")
    return body


def stk_query(checkout_request_id):
    shortcode = settings.MPESA_SHORTCODE
    passkey = settings.MPESA_PASSKEY
    if not shortcode or not passkey:
        raise DarajaNotConfigured("M-Pesa payments are not configured.")
    timestamp = timezone.localtime(
        timezone.now(), ZoneInfo("Africa/Nairobi")
    ).strftime("%Y%m%d%H%M%S")
    password = base64.b64encode(f"{shortcode}{passkey}{timestamp}".encode()).decode()
    body = _request(
        "POST",
        "/mpesa/stkpushquery/v1/query",
        json={
            "BusinessShortCode": shortcode,
            "Password": password,
            "Timestamp": timestamp,
            "CheckoutRequestID": checkout_request_id,
        },
    )
    if str(body.get("ResponseCode")) != "0":
        raise DarajaError(body.get("ResponseDescription") or "Could not check the M-Pesa payment.")
    return body
