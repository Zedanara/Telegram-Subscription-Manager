"""The amount the Stripe webhook records is what Stripe says was charged
(amount_total), never today's list price.

A Checkout Session created at 55 zł on Nov 30 and paid on Dec 1 — after the
price dropped to 35 — must be stored as 55: that is what the customer was
actually charged. The clock is pinned to the post-change price so a handler
that consulted get_current_price() would record the wrong amount.
"""
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import web

from app.domain import pricing
from app.domain.pricing import PRICING_TZ
from app.web import stripe_webhook

DEV_TELEGRAM_ID = 1590739481  # developer's own test id, never ADMIN_ID


class _StripeObject(dict):
    """Stand-in for stripe's StripeObject, which the handler converts with
    to_dict() before reading."""

    def to_dict(self) -> dict:
        return dict(self)


def _checkout_session(amount_total: int, *, event_type: str = "checkout.session.completed") -> dict:
    return {
        "id": "evt_test_1",
        "type": event_type,
        "data": {
            "object": _StripeObject(
                id="cs_test_created_on_nov30",
                client_reference_id=str(DEV_TELEGRAM_ID),
                payment_status="paid",
                currency="pln",
                amount_total=amount_total,
            )
        },
    }


@pytest.fixture
def activated(monkeypatch) -> AsyncMock:
    """Run handle_stripe_webhook with Stripe, the DB and Telegram stubbed out;
    returns the activate_paid_checkout mock that receives the amount."""
    monkeypatch.setattr(stripe_webhook.settings, "stripe_webhook_secret", "whsec_test")
    monkeypatch.setattr(stripe_webhook.PaymentRepository, "get_by_provider_ref", AsyncMock(return_value=None))
    activate = AsyncMock(return_value=SimpleNamespace(id=1))
    monkeypatch.setattr(stripe_webhook, "activate_paid_checkout", activate)
    monkeypatch.setattr(stripe_webhook, "confirm_and_grant_access", AsyncMock())
    return activate


async def _deliver(monkeypatch, event: dict) -> web.Response:
    monkeypatch.setattr(stripe_webhook, "_verify_event", lambda payload, signature: event)
    request = MagicMock()
    request.read = AsyncMock(return_value=b"{}")
    request.headers = {"Stripe-Signature": "t=0,v1=test"}
    request.app = {stripe_webhook.BOT_KEY: MagicMock()}
    return await stripe_webhook.handle_stripe_webhook(request)


@pytest.mark.parametrize(
    ("paid_at", "list_price_then", "charged_grosze", "expected"),
    [
        # created at 55 on Nov 30, paid after the drop to 35
        (datetime(2026, 12, 1, 0, 0, tzinfo=PRICING_TZ), 35, 5500, Decimal("55")),
        # created at 35 on Dec 31, paid after the rise back to 55
        (datetime(2027, 1, 1, 0, 0, tzinfo=PRICING_TZ), 55, 3500, Decimal("35")),
    ],
    ids=["paid-after-price-drop", "paid-after-price-rise"],
)
async def test_recorded_amount_is_the_charged_amount_not_the_list_price(
    paid_at, list_price_then, charged_grosze, expected, activated, monkeypatch
):
    monkeypatch.setattr(pricing, "utcnow", lambda: paid_at)
    assert pricing.get_current_price() == list_price_then  # the trap this test sets

    response = await _deliver(monkeypatch, _checkout_session(charged_grosze))

    assert response.status == 200
    activated.assert_awaited_once()
    telegram_id, session_id, amount, currency = activated.await_args.args
    assert (telegram_id, session_id) == (DEV_TELEGRAM_ID, "cs_test_created_on_nov30")
    assert amount == expected
    assert currency == "PLN"


async def test_async_payment_succeeded_uses_amount_total_too(activated, monkeypatch):
    # BLIK: the same session is confirmed later via async_payment_succeeded.
    monkeypatch.setattr(pricing, "utcnow", lambda: datetime(2026, 12, 15, tzinfo=PRICING_TZ))

    response = await _deliver(
        monkeypatch,
        _checkout_session(5500, event_type="checkout.session.async_payment_succeeded"),
    )

    assert response.status == 200
    assert activated.await_args.args[2] == Decimal("55")
