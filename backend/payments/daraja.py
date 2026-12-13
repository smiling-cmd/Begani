"""Safaricom Daraja client: M-Pesa STK Push (the pay prompt that appears on the student's phone).

Setup (see .env.example): DARAJA_ENV, DARAJA_CONSUMER_KEY, DARAJA_CONSUMER_SECRET, DARAJA_SHORTCODE,
DARAJA_PASSKEY, DARAJA_TRANSACTION_TYPE and, for a Till, DARAJA_PARTY_B.
"""
import base64
import re
import uuid
import time
from urllib.parse import urlsplit

import requests
from django.conf import settings

SANDBOX_URL = "https://sandbox.safaricom.co.ke"
PRODUCTION_URL = "https://api.safaricom.co.ke"
PAYBILL = "CustomerPayBillOnline"
TILL = "CustomerBuyGoodsOnline"

# Daraja answers an STK query with this error while the customer is still looking at the prompt.
STILL_PROCESSING = "500.001.1001"

_token = {"value": "", "expires": 0.0}


class DarajaError(Exception):
    pass


class DarajaRejected(DarajaError):
    """Daraja explicitly refused a request; it is safe to retry after resolving the cause."""


class DarajaNotConfigured(DarajaError):
    pass


def oauth_configured():
    return bool(settings.DARAJA_CONSUMER_KEY and settings.DARAJA_CONSUMER_SECRET)


def configured():
    return bool(oauth_configured() and settings.DARAJA_SHORTCODE and settings.DARAJA_PASSKEY)


def _valid_b2c_callback_url(url, secret):
    try:
        parsed = urlsplit(url)
        hostname = (parsed.hostname or "").lower()
    except ValueError:
        return False
    return bool(
        parsed.scheme == "https"
        and hostname
        and hostname not in {"your-backend", "example.com", "mydomain.com"}
        and not hostname.endswith(".example")
        and secret in parsed.path
    )


def b2c_shortcode():
    """B2C can use its own shortcode (the sandbox B2C shortcode differs from the STK one)."""
    return settings.DARAJA_B2C_SHORTCODE or settings.DARAJA_SHORTCODE


def b2c_problems():
    """Names of the B2C settings that are wrong or missing (never their values)."""
    problems = []
    secret = (settings.DARAJA_CALLBACK_SECRET or "").strip()
    if not secret or secret.lower() in {"change-me", "the-secret"}:
        problems.append("DARAJA_CALLBACK_SECRET")
    if not oauth_configured():
        problems.append("DARAJA_CONSUMER_KEY/DARAJA_CONSUMER_SECRET")
    if not b2c_shortcode():
        problems.append("DARAJA_B2C_SHORTCODE")
    if not settings.DARAJA_B2C_INITIATOR_NAME:
        problems.append("DARAJA_B2C_INITIATOR_NAME")
    if not settings.DARAJA_B2C_SECURITY_CREDENTIAL:
        problems.append("DARAJA_B2C_SECURITY_CREDENTIAL")
    if not _valid_b2c_callback_url(settings.DARAJA_B2C_RESULT_URL, secret):
        problems.append("DARAJA_B2C_RESULT_URL")
    if not _valid_b2c_callback_url(settings.DARAJA_B2C_TIMEOUT_URL, secret):
        problems.append("DARAJA_B2C_TIMEOUT_URL")
    return problems


AUTOMATIC_PAYOUTS_NOT_CONFIGURED = "Automatic M-Pesa payouts are not configured."


def b2c_not_configured_message():
    problems = b2c_problems()
    message = AUTOMATIC_PAYOUTS_NOT_CONFIGURED
    if problems:
        message += " Check: " + ", ".join(problems) + "."
    return message


def b2c_configured():
    return not b2c_problems()


def b2c_configuration():
    """Readiness for the admin screen: which setup steps are done. Never includes any secret value."""
    secret = (settings.DARAJA_CALLBACK_SECRET or "").strip()
    checks = {
        "Daraja API credentials": oauth_configured(),
        "B2C shortcode": bool(b2c_shortcode()),
        "B2C initiator name": bool(settings.DARAJA_B2C_INITIATOR_NAME),
        "B2C security credential": bool(settings.DARAJA_B2C_SECURITY_CREDENTIAL),
        "Callback secret": bool(secret) and secret.lower() not in {"change-me", "the-secret"},
        "Result URL": _valid_b2c_callback_url(settings.DARAJA_B2C_RESULT_URL, secret),
        "Timeout URL": _valid_b2c_callback_url(settings.DARAJA_B2C_TIMEOUT_URL, secret),
    }
    return {"ready": b2c_configured(), "environment": settings.DARAJA_ENV, "checks": checks}


def base_url():
    return PRODUCTION_URL if settings.DARAJA_ENV == "production" else SANDBOX_URL


def normalize_phone(raw):
    """Return +2547XXXXXXXX / +2541XXXXXXXX, or None if it isn't a Safaricom-style number."""
    digits = re.sub(r"[\s\-()]", "", raw or "")
    digits = digits.removeprefix("+")
    if digits.startswith("0") and len(digits) == 10:
        digits = "254" + digits[1:]
    elif len(digits) == 9 and digits[0] in "71":
        digits = "254" + digits
    return "+" + digits if re.fullmatch(r"254[71]\d{8}", digits) else None


def mask_phone(phone):
    return phone[:5] + "****" + phone[-3:]


def get_token():
    if not oauth_configured():
        raise DarajaNotConfigured("Payments are not configured.")
    if _token["value"] and time.time() < _token["expires"]:
        return _token["value"]
    try:
        resp = requests.get(
            base_url() + "/oauth/v1/generate?grant_type=client_credentials",
            auth=(settings.DARAJA_CONSUMER_KEY, settings.DARAJA_CONSUMER_SECRET), timeout=20,
        )
        data = resp.json()
        token = data["access_token"]
    except (requests.RequestException, ValueError, KeyError) as exc:
        raise DarajaError("Could not sign in to M-Pesa. Check the consumer key and secret.") from exc
    _token.update(value=token, expires=time.time() + max(int(data.get("expires_in", 3599)) - 60, 60))
    return token


def _timestamp():
    return time.strftime("%Y%m%d%H%M%S", time.localtime())


def _password(timestamp):
    raw = f"{settings.DARAJA_SHORTCODE}{settings.DARAJA_PASSKEY}{timestamp}"
    return base64.b64encode(raw.encode()).decode()


def _post(path, payload):
    try:
        resp = requests.post(base_url() + path, json=payload, headers={"Authorization": f"Bearer {get_token()}"}, timeout=25)
        body = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise DarajaError("Could not reach M-Pesa. Please try again.") from exc
    return body if isinstance(body, dict) else {}


def stk_push(*, phone, amount_kes, reference, description="Begani"):
    """Send the prompt. `phone` is +2547... or 2547...; returns the checkout and merchant request ids."""
    timestamp = _timestamp()
    till = settings.DARAJA_TRANSACTION_TYPE == TILL
    body = _post("/mpesa/stkpush/v1/processrequest", {
        "BusinessShortCode": settings.DARAJA_SHORTCODE,
        "Password": _password(timestamp),
        "Timestamp": timestamp,
        "TransactionType": TILL if till else PAYBILL,
        "Amount": int(amount_kes),
        "PartyA": phone.lstrip("+"),
        "PartyB": settings.DARAJA_PARTY_B or settings.DARAJA_SHORTCODE,
        "PhoneNumber": phone.lstrip("+"),
        "CallBackURL": settings.DARAJA_CALLBACK_URL,
        "AccountReference": reference[:12],
        "TransactionDesc": description[:13],
    })
    if str(body.get("ResponseCode")) != "0":
        raise DarajaError(body.get("errorMessage") or body.get("ResponseDescription") or "M-Pesa could not send the prompt.")
    return {
        "checkout_request_id": body["CheckoutRequestID"],
        "merchant_request_id": body.get("MerchantRequestID", ""),
        "message": body.get("CustomerMessage", ""),
    }


def b2c_payment(*, phone, amount_kes, reference, remarks="Therapist payout"):
    """Send an outbound B2C payment; sandbox transfers use KES 1 for demo safety."""
    if not b2c_configured():
        raise DarajaNotConfigured(b2c_not_configured_message())
    normalized = normalize_phone(phone)
    if not normalized:
        raise DarajaRejected("The therapist's payout number is invalid.")
    if int(amount_kes) <= 0:
        raise DarajaRejected("The payout amount must be greater than zero.")
    if settings.DARAJA_B2C_COMMAND_ID not in ("BusinessPayment", "SalaryPayment", "PromotionPayment"):
        raise DarajaRejected("The configured B2C command is invalid.")

    body = _post("/mpesa/b2c/v3/paymentrequest", {
        "OriginatorConversationID": str(uuid.uuid4()),
        "InitiatorName": settings.DARAJA_B2C_INITIATOR_NAME,
        "SecurityCredential": settings.DARAJA_B2C_SECURITY_CREDENTIAL,
        "CommandID": settings.DARAJA_B2C_COMMAND_ID,
        "Amount": 1 if settings.DARAJA_ENV == "sandbox" else int(amount_kes),
        "PartyA": b2c_shortcode(),
        "PartyB": normalized.lstrip("+"),
        "Remarks": remarks[:100],
        "QueueTimeOutURL": settings.DARAJA_B2C_TIMEOUT_URL,
        "ResultURL": settings.DARAJA_B2C_RESULT_URL,
        "Occasion": reference[:100],
    })
    if str(body.get("ResponseCode")) != "0":
        reason = body.get("errorMessage") or body.get("ResponseDescription") or "M-Pesa could not accept the payout."
        # The shortcode is not a secret; showing it makes a wrong value easy to spot.
        raise DarajaRejected(f"{reason} (PartyA sent: {b2c_shortcode()})")
    if not body.get("ConversationID"):
        raise DarajaError("M-Pesa accepted the payout without a conversation ID. Verify its status before retrying.")
    return {
        "conversation_id": body["ConversationID"],
        "originator_conversation_id": body.get("OriginatorConversationID", ""),
    }


def stk_query(checkout_request_id):
    """Ask Daraja how a prompt ended. Returns {'state': 'pending'|'success'|'failed', 'code', 'description'}.

    This is the fallback when Safaricom's callback can't reach us (for example on localhost).
    """
    timestamp = _timestamp()
    body = _post("/mpesa/stkpushquery/v1/query", {
        "BusinessShortCode": settings.DARAJA_SHORTCODE,
        "Password": _password(timestamp),
        "Timestamp": timestamp,
        "CheckoutRequestID": checkout_request_id,
    })
    if body.get("errorCode") == STILL_PROCESSING or "ResultCode" not in body:
        return {"state": "pending", "code": "", "description": body.get("errorMessage", "")}
    code = str(body["ResultCode"])
    description = str(body.get("ResultDesc", ""))
    if code == "4999" and "still under processing" in description.lower():
        return {"state": "pending", "code": code, "description": description}
    return {"state": "success" if code == "0" else "failed", "code": code, "description": description}


def parse_callback(payload):
    """Read Safaricom's callback JSON. Returns a dict, or None if it isn't a callback."""
    try:
        cb = payload["Body"]["stkCallback"]
        result = {
            "checkout_request_id": cb["CheckoutRequestID"],
            "merchant_request_id": cb.get("MerchantRequestID", ""),
            "code": str(cb["ResultCode"]),
            "description": str(cb.get("ResultDesc", "")),
            "amount": None, "receipt": "", "phone": "",
        }
    except (KeyError, TypeError):
        return None
    for item in (cb.get("CallbackMetadata") or {}).get("Item", []):
        name, value = item.get("Name"), item.get("Value")
        if name == "Amount":
            result["amount"] = value
        elif name == "MpesaReceiptNumber":
            result["receipt"] = str(value)
        elif name == "PhoneNumber":
            result["phone"] = str(value)
    return result


def parse_b2c_result(payload):
    """Read Daraja's B2C result or queue-timeout callback."""
    try:
        result = payload["Result"]
        parsed = {
            "conversation_id": str(result["ConversationID"]),
            "code": str(result["ResultCode"]),
            "description": str(result.get("ResultDesc", "")),
            "receipt": "",
        }
    except (KeyError, TypeError):
        return None
    parameters = (result.get("ResultParameters") or {}).get("ResultParameter", [])
    for parameter in parameters:
        if parameter.get("Key") == "TransactionReceipt":
            parsed["receipt"] = str(parameter.get("Value") or "")
            break
    return parsed
