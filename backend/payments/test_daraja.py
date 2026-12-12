"""Focused tests for the current Daraja client contract.

End-to-end payment and payout flows live in test_payments.py and test_payouts.py.
Keeping this module small prevents it drifting from the provider client again.
"""
from unittest import mock

from django.test import TestCase, override_settings

from . import daraja


class DarajaClientTests(TestCase):
    @override_settings(
        DARAJA_ENV="sandbox",
        DARAJA_SHORTCODE="174379",
        DARAJA_PASSKEY="passkey",
        DARAJA_CALLBACK_URL="https://begani.example/callback/secret-token/",
    )
    def test_stk_push_uses_current_request_contract(self):
        reply = {"ResponseCode": "0", "CheckoutRequestID": "ws_CO_test_123", "MerchantRequestID": "merchant_test_123"}
        with mock.patch.object(daraja, "_post", return_value=reply) as post:
            data = daraja.stk_push(phone="+254712345678", amount_kes=25, reference="bgn_test")
        payload = post.call_args.args[1]
        self.assertEqual(data["checkout_request_id"], "ws_CO_test_123")
        self.assertEqual(payload["PhoneNumber"], "254712345678")
        self.assertEqual(payload["CallBackURL"], "https://begani.example/callback/secret-token/")

    def test_b2c_configuration_reports_missing_values_without_secrets(self):
        with override_settings(DARAJA_CONSUMER_KEY="", DARAJA_B2C_SECURITY_CREDENTIAL=""):
            status = daraja.b2c_configuration()
        self.assertFalse(status["ready"])
        self.assertFalse(status["checks"]["Daraja API credentials"])
        self.assertFalse(status["checks"]["B2C security credential"])
