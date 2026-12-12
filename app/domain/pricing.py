"""The single source of the subscription price.

Every price a user or Stripe sees — payment screen text, button labels, the
Checkout amount, manual payment records — must come from get_current_price()
called at the moment of the user's action, and be displayed via
format_price(). Nothing outside this module may hold a price literal
(enforced by tests/test_no_price_literals.py).

A rendered Telegram message is a snapshot: a payment screen shown before a
price change keeps its old text and button labels forever. Handlers that act on a
tap from such a message must re-read the price rather than trust what the
message says (see app/handlers.py's stripe_checkout).
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from app.domain.time import utcnow

PRICING_TZ = ZoneInfo("Europe/Warsaw")

# The price before the first schedule entry starts.
_BASE_PRICE = 45

# Ordered price schedule: (start, price) — each price applies from its start
# until the next entry starts, the last one until further notice. Starts are
# midnight Polish time, not server-local or UTC: the bot container runs in
# UTC, where a naive boundary only switched at 01:00/02:00 Warsaw time.
# The next promo is one line here (keep the entries sorted).
_PRICE_SCHEDULE: tuple[tuple[datetime, int], ...] = (
    (datetime(2026, 10, 1, tzinfo=PRICING_TZ), 55),
    (datetime(2026, 12, 1, tzinfo=PRICING_TZ), 35),  # December promo
    (datetime(2027, 1, 1, tzinfo=PRICING_TZ), 55),
)
_CURRENCY_SYMBOL = "zł"


def _validate_schedule(schedule: tuple[tuple[datetime, int], ...]) -> None:
    """Fail loudly (at import) on a schedule that would silently misprice:
    a naive start, or starts not in strictly increasing order."""
    previous: datetime | None = None
    for start, _price in schedule:
        if start.tzinfo is None:
            raise ValueError(f"price schedule entry {start!r} must be timezone-aware")
        if previous is not None and start <= previous:
            raise ValueError(
                f"price schedule must be strictly increasing: {start.isoformat()} "
                f"does not come after {previous.isoformat()}"
            )
        previous = start


_validate_schedule(_PRICE_SCHEDULE)


def get_current_price(now: datetime | None = None) -> int:
    """Subscription price in whole złoty at `now` (default: utcnow()).

    `now` must be timezone-aware; the comparison is between instants, so the
    server's local timezone has no influence on when the price switches.
    """
    if now is None:
        now = utcnow()
    if now.tzinfo is None:
        raise ValueError("get_current_price() needs a timezone-aware datetime")
    price = _BASE_PRICE
    for start, scheduled_price in _PRICE_SCHEDULE:
        if now < start:
            break
        price = scheduled_price
    return price


def format_price(price: int) -> str:
    """User-facing rendering of a price, e.g. "55 zł"."""
    return f"{price} {_CURRENCY_SYMBOL}"
