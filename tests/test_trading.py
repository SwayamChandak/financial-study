"""Paper trading through the HTTP API with a fake market and clock."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from conftest import UserSwitch
from fastapi import HTTPException
from fastapi.testclient import TestClient

from frontend import server
from trading import quotes, review, routes
from trading.analysis import Tag
from trading.review import Evidence, IssueDraft, ReviewDraft, ReviewError

SYMBOL = "RELIANCE.NS"
BASE = "/api/trade"


def ist(hour: int, minute: int, day: int = 2) -> datetime:
    """A 2026 March moment given in IST (2 March 2026 is a Monday)."""
    return datetime(2026, 3, day, hour, minute, tzinfo=UTC) - timedelta(
        hours=5, minutes=30
    )


class Desk:
    """A scripted market: prices, candles, and the clock."""

    def __init__(self) -> None:
        self.now = ist(10, 30)
        self.quote_age = timedelta(minutes=1)
        self.prices: dict[str, float] = {SYMBOL: 100.0, "^NSEI": 22000.0}
        self.candles: dict[str, list[dict[str, Any]]] = {}
        self.failing: set[str] = set()

    def add_candle(
        self, start: datetime, open_: float, high: float, low: float, close: float
    ) -> None:
        self.candles.setdefault(SYMBOL, []).append(
            {
                "time": int(start.timestamp()),
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "volume": 1000,
            }
        )

    def fetch(self, symbol: str, period: str, interval: str) -> dict[str, Any]:
        if symbol in self.failing:
            raise HTTPException(502, "Yahoo Finance is unavailable.")
        if symbol not in self.prices:
            raise HTTPException(404, "Stock data not found.")
        price = self.prices[symbol]
        candles = self.candles.get(symbol) or [
            {
                "time": int(self.now.timestamp()),
                "open": price,
                "high": price,
                "low": price,
                "close": price,
                "volume": 1,
            }
        ]
        return {
            "symbol": symbol,
            "name": symbol.split(".")[0].title(),
            "currency": "INR",
            "price": price,
            "market_time": int((self.now - self.quote_age).timestamp()),
            "interval": "1d" if period not in {"1d", "5d"} else interval,
            "candles": candles,
        }


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch) -> Desk:
    market = Desk()
    monkeypatch.setattr(quotes, "fetch_chart", market.fetch)
    monkeypatch.setattr(routes, "utcnow", lambda: market.now)
    return market


@pytest.fixture
def api(signed_in: UserSwitch, desk: Desk) -> Iterator[TestClient]:
    with TestClient(server.app) as http:
        yield http


def order(api: TestClient, **fields: Any) -> Any:
    body = {
        "client_order_id": uuid4().hex,
        "symbol": SYMBOL,
        "side": "BUY",
        "order_type": "MARKET",
        "product": "CNC",
        "quantity": 10,
        **fields,
    }
    return api.post(f"{BASE}/orders", json=body)


def account(api: TestClient) -> dict[str, Any]:
    return api.get(f"{BASE}/account").json()


def book_entry(api: TestClient, order_id: str) -> dict[str, Any]:
    book = api.get(f"{BASE}/orders").json()
    return next(entry for entry in book if entry["id"] == order_id)


def positions(api: TestClient, status: str = "open") -> list[dict[str, Any]]:
    return api.get(f"{BASE}/positions", params={"status": status}).json()


def test_capabilities_unlock_chapter_by_chapter(
    api: TestClient, signed_in: UserSwitch
) -> None:
    def unlocked() -> dict[str, bool]:
        caps = api.get(f"{BASE}/capabilities").json()
        return {item["key"]: item["unlocked"] for item in caps["features"]}

    assert not any(unlocked().values())
    signed_in.grant((1, 6))
    assert unlocked() == {
        "delivery_orders": True,
        "benchmark": False,
        "advanced_orders": False,
        "intraday_short": False,
        "target_rrr": False,
    }
    signed_in.grant((1, 9))
    assert unlocked()["advanced_orders"] and unlocked()["benchmark"]
    assert not unlocked()["target_rrr"]
    signed_in.grant((2, 18))
    assert all(unlocked().values())


def test_every_feature_is_refused_until_its_chapter_is_done(
    api: TestClient, signed_in: UserSwitch
) -> None:
    blocked = order(api)
    assert blocked.status_code == 403
    assert "Module 1, Chapter 6: The Stock Markets" in blocked.json()["detail"]

    signed_in.grant((1, 6))
    assert order(api).status_code == 201
    limit = order(api, order_type="LIMIT", limit_price=95)
    assert limit.status_code == 403
    assert "Module 1, Chapter 9: The Trading Terminal" in limit.json()["detail"]
    assert order(api, product="MIS").status_code == 403
    assert api.get(f"{BASE}/orders").status_code == 403
    assert api.get(f"{BASE}/fills").status_code == 403
    target = order(api, target_price=120)
    assert target.status_code == 403
    assert "Module 2, Chapter 18" in target.json()["detail"]


def test_market_buy_and_sell_move_cash_and_realise_profit(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 6))
    assert account(api)["cash"] == 1_000_000

    bought = order(api, quantity=10)
    assert bought.status_code == 201
    assert bought.json()["status"] == "FILLED"
    assert bought.json()["filled_price"] == 100
    assert account(api)["cash"] == 999_000
    assert positions(api)[0]["quantity"] == 10

    desk.prices[SYMBOL] = 110.0
    sold = order(api, side="SELL", quantity=4)
    assert sold.json()["status"] == "FILLED"
    snapshot = account(api)
    assert snapshot["cash"] == 999_440
    assert snapshot["realized_pnl"] == 40
    assert snapshot["unrealized_pnl"] == 60
    assert snapshot["equity"] == 1_000_100
    assert snapshot["total_pnl"] == 100
    assert snapshot["returns"]["absolute_pct"] == 0.01

    order(api, side="SELL", quantity=6)
    assert positions(api) == []
    history = positions(api, "closed")
    assert history[0]["realized_pnl"] == 100
    assert history[0]["avg_exit"] == 110


def test_buying_more_averages_the_entry_price(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 6))
    order(api, quantity=10)
    desk.prices[SYMBOL] = 120.0
    order(api, quantity=10)

    position = positions(api)[0]
    assert position["quantity"] == 20
    assert position["avg_entry"] == 110


def test_orders_are_refused_without_cash_or_shares(
    api: TestClient, signed_in: UserSwitch
) -> None:
    signed_in.grant((1, 6))

    poor = order(api, quantity=10_001)
    assert poor.status_code == 400
    assert "Not enough cash" in poor.json()["detail"]

    nothing = order(api, side="SELL")
    assert nothing.status_code == 400
    assert "intraday (MIS)" in nothing.json()["detail"]

    order(api, quantity=5)
    too_many = order(api, side="SELL", quantity=6)
    assert too_many.status_code == 400
    assert "at most 5" in too_many.json()["detail"]
    assert order(api, symbol="AAPL").status_code == 400


def test_repeating_a_client_order_id_does_not_trade_twice(
    api: TestClient, signed_in: UserSwitch
) -> None:
    signed_in.grant((1, 6))
    key = uuid4().hex

    first = order(api, client_order_id=key)
    second = order(api, client_order_id=key)

    assert first.json()["id"] == second.json()["id"]
    assert account(api)["cash"] == 999_000


def test_limit_order_reserves_cash_then_fills_when_price_dips(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 9))
    placed = order(api, order_type="LIMIT", limit_price=95)
    assert placed.json()["status"] == "PENDING"
    assert placed.json()["reserved"] == 950
    snapshot = account(api)
    assert snapshot["cash"] == 1_000_000
    assert snapshot["available_cash"] == 999_050

    desk.now = ist(10, 50)
    desk.add_candle(ist(10, 35), 99, 100, 94, 96)
    book = api.get(f"{BASE}/orders").json()

    assert book[0]["status"] == "FILLED"
    assert book[0]["filled_price"] == 95
    assert account(api)["cash"] == 999_050
    assert api.get(f"{BASE}/fills").json()[0]["price"] == 95


def test_a_gap_below_the_limit_fills_at_the_better_open(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 9))
    order(api, order_type="LIMIT", limit_price=95)

    desk.now = ist(10, 50)
    desk.add_candle(ist(10, 35), 90, 92, 88, 91)

    assert api.get(f"{BASE}/orders").json()[0]["filled_price"] == 90


def test_candles_before_the_order_do_not_fill_it(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 9))
    desk.add_candle(ist(10, 0), 99, 100, 90, 95)
    order(api, order_type="LIMIT", limit_price=95)

    desk.now = ist(10, 40)

    assert api.get(f"{BASE}/orders").json()[0]["status"] == "PENDING"


def test_a_limit_order_at_or_above_the_price_fills_immediately(
    api: TestClient, signed_in: UserSwitch
) -> None:
    signed_in.grant((1, 9))

    placed = order(api, order_type="LIMIT", limit_price=101)

    assert placed.json()["status"] == "FILLED"
    assert placed.json()["filled_price"] == 100


def test_pending_orders_can_be_modified_and_cancelled(
    api: TestClient, signed_in: UserSwitch
) -> None:
    signed_in.grant((1, 9))
    placed = order(api, order_type="LIMIT", limit_price=95).json()

    changed = api.patch(
        f"{BASE}/orders/{placed['id']}", json={"limit_price": 96, "quantity": 20}
    )
    assert changed.json()["reserved"] == 1920
    assert account(api)["available_cash"] == 998_080

    cancelled = api.delete(f"{BASE}/orders/{placed['id']}")
    assert cancelled.json()["status"] == "CANCELLED"
    assert account(api)["available_cash"] == 1_000_000
    assert api.delete(f"{BASE}/orders/{placed['id']}").status_code == 409


def test_stop_loss_orders_validate_trigger_direction(
    api: TestClient, signed_in: UserSwitch
) -> None:
    signed_in.grant((1, 9))
    order(api)

    above = order(api, side="SELL", order_type="SL_M", trigger_price=105)
    missing_limit = order(api, side="SELL", order_type="SL", trigger_price=95)
    no_trigger = order(api, side="SELL", order_type="SL_M")

    assert above.status_code == 400
    assert "below the current price" in above.json()["detail"]
    assert missing_limit.status_code == 400
    assert no_trigger.status_code == 400


def test_stop_loss_market_sells_at_the_trigger_or_the_gap_open(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 9))
    order(api)
    stop = order(api, side="SELL", order_type="SL_M", trigger_price=95)
    assert stop.json()["status"] == "PENDING"

    desk.now = ist(11, 0)
    desk.add_candle(ist(10, 35), 98, 99, 97, 98)
    desk.add_candle(ist(10, 40), 92, 93, 90, 91)
    filled = book_entry(api, stop.json()["id"])

    assert filled["status"] == "FILLED"
    assert filled["filled_price"] == 92
    assert positions(api, "closed")[0]["realized_pnl"] == -80


def test_stop_limit_orders_can_be_triggered_but_unfilled(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 9))
    order(api)
    stop = order(
        api, side="SELL", order_type="SL", trigger_price=95, limit_price=94
    ).json()["id"]

    desk.now = ist(11, 0)
    desk.add_candle(ist(10, 35), 90, 91, 88, 89)
    pending = book_entry(api, stop)
    assert pending["status"] == "PENDING"
    assert pending["triggered"] is True

    desk.add_candle(ist(10, 40), 90, 95, 89, 94)
    assert book_entry(api, stop)["filled_price"] == 94


def test_intraday_short_sale_collateralises_cash_and_books_profit(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 9))

    shorted = order(api, side="SELL", product="MIS")
    assert shorted.json()["status"] == "FILLED"
    assert account(api)["cash"] == 999_000
    open_short = positions(api)[0]
    assert open_short["direction"] == "SHORT"

    desk.prices[SYMBOL] = 90.0
    assert account(api)["equity"] == 1_000_100
    too_many = order(api, side="BUY", product="MIS", quantity=11)
    assert too_many.status_code == 400
    assert "at most 10" in too_many.json()["detail"]

    covered = order(api, side="BUY", product="MIS")
    assert covered.json()["status"] == "FILLED"
    assert account(api)["cash"] == 1_000_100
    assert positions(api, "closed")[0]["realized_pnl"] == 100


def test_intraday_orders_need_an_open_market_before_the_square_off(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 9))

    desk.now = ist(19, 0)
    desk.quote_age = timedelta(hours=3)
    closed = order(api, product="MIS")
    assert closed.status_code == 400
    assert "market is open" in closed.json()["detail"]

    desk.now = ist(15, 25)
    desk.quote_age = timedelta(minutes=1)
    late = order(api, product="MIS")
    assert late.status_code == 400
    assert "15:20" in late.json()["detail"]


def test_delivery_orders_after_hours_fill_at_the_last_close(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 6))
    desk.now = ist(19, 0)
    desk.quote_age = timedelta(hours=3)

    placed = order(api)

    assert placed.json()["status"] == "FILLED"
    assert placed.json()["after_hours"] is True


def test_open_intraday_positions_are_squared_off_at_1520(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 9))
    order(api, product="MIS")

    desk.now = ist(16, 0)
    desk.add_candle(ist(15, 15), 104, 106, 104, 105)
    desk.add_candle(ist(15, 20), 105, 108, 105, 107)
    history = positions(api, "closed")

    assert history[0]["realized_pnl"] == 50
    assert positions(api) == []
    assert account(api)["cash"] == 1_000_050
    squared = [o for o in api.get(f"{BASE}/orders").json() if o["note"]]
    assert squared[0]["note"] == "Auto square-off at 15:20 IST."


def test_pending_intraday_orders_expire_at_1520(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 9))
    order(api, product="MIS", order_type="LIMIT", limit_price=90)

    desk.now = ist(16, 0)
    desk.add_candle(ist(15, 15), 100, 101, 99, 100)
    expired = api.get(f"{BASE}/orders").json()[0]

    assert expired["status"] == "CANCELLED"
    assert "expired" in expired["note"]
    assert account(api)["available_cash"] == 1_000_000


def test_target_and_reward_to_risk_follow_the_trade_plan(
    api: TestClient, signed_in: UserSwitch
) -> None:
    signed_in.grant((2, 18))

    backwards = order(api, stop_loss_price=105)
    assert backwards.status_code == 400
    assert "below the entry price" in backwards.json()["detail"]

    assert order(api, stop_loss_price=95, target_price=110).status_code == 201
    position = positions(api)[0]
    assert (position["stop_loss_price"], position["target_price"]) == (95, 110)
    assert position["reward_to_risk"] == 2


def test_reward_to_risk_is_hidden_until_unlocked(
    api: TestClient, signed_in: UserSwitch
) -> None:
    signed_in.grant((1, 9))
    order(api, stop_loss_price=95)

    assert positions(api)[0]["reward_to_risk"] is None


def test_the_benchmark_compares_with_the_nifty_after_chapter_7(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 6))
    assert account(api)["benchmark"] is None

    signed_in.grant((1, 7))
    desk.prices["^NSEI"] = 22_220.0
    benchmark = account(api)["benchmark"]

    assert benchmark["start"] == 22_000
    assert benchmark["return_pct"] == 1.0


def test_valuation_falls_back_to_cost_when_a_price_is_unavailable(
    api: TestClient, signed_in: UserSwitch, desk: Desk
) -> None:
    signed_in.grant((1, 6))
    order(api)
    desk.failing.add(SYMBOL)

    snapshot = account(api)

    assert snapshot["stale_symbols"] == [SYMBOL]
    assert snapshot["equity"] == 1_000_000


def test_each_learner_has_their_own_account_and_orders(
    api: TestClient, signed_in: UserSwitch
) -> None:
    signed_in.grant((1, 9))
    signed_in.grant((1, 9), user=signed_in.other)
    mine = order(api, order_type="LIMIT", limit_price=95).json()

    signed_in.user = signed_in.other
    assert account(api)["cash"] == 1_000_000
    assert api.get(f"{BASE}/orders").json() == []
    assert api.delete(f"{BASE}/orders/{mine['id']}").status_code == 404
    assert positions(api) == []


def test_quote_reports_whether_the_market_is_open(
    api: TestClient, desk: Desk
) -> None:
    quote = api.get(f"{BASE}/quote/{SYMBOL}").json()

    assert quote["price"] == 100
    assert quote["market_open"] is True

    desk.now = ist(20, 0)
    assert api.get(f"{BASE}/quote/{SYMBOL}").json()["market_open"] is False
    assert api.get(f"{BASE}/quote/AAPL").status_code == 400


class Reviewer:
    """Scripted retrieval and LLM for review tests."""

    def __init__(self) -> None:
        self.drafts = 0
        self.facts: dict[str, Any] = {}
        self.error: Exception | None = None

    def passages(self, tags: list[Tag]) -> dict[str, list[Evidence]]:
        return {
            tag.key: [Evidence(1, 9, "The Trading Terminal", "9.5", "text", 1)]
            for tag in tags
        }

    def draft(
        self,
        llm_session_id: str | None,
        facts: dict[str, Any],
        tags: list[Tag],
        evidence: list[Evidence],
    ) -> ReviewDraft:
        if self.error is not None:
            raise self.error
        self.drafts += 1
        self.facts = facts
        return ReviewDraft(
            summary="Solid effort.",
            went_well=["You used a plan."],
            issues=[IssueDraft(observation="Check the order type.", module=1, chapter=9)],
            next_steps=["Keep a journal."],
        )


@pytest.fixture
def reviewer(monkeypatch: pytest.MonkeyPatch) -> Reviewer:
    scripted = Reviewer()
    monkeypatch.setattr(review, "_passages", scripted.passages)
    monkeypatch.setattr(review, "_draft", scripted.draft)
    return scripted


def closed_trade(api: TestClient, desk: Desk, **entry: Any) -> str:
    order(api, **entry)
    desk.prices[SYMBOL] = 110.0
    order(api, side="SELL")
    desk.prices[SYMBOL] = 100.0
    return positions(api, "closed")[0]["id"]


def test_review_of_a_closed_trade_is_grounded_cached_and_regenerable(
    api: TestClient, signed_in: UserSwitch, desk: Desk, reviewer: Reviewer
) -> None:
    signed_in.grant((1, 9))
    position_id = closed_trade(api, desk, stop_loss_price=95)

    first = api.post(f"{BASE}/positions/{position_id}/review", json={})
    assert first.status_code == 200
    body = first.json()
    assert body["cached"] is False
    assert body["summary"] == "Solid effort."
    assert body["issues"][0] == {
        "observation": "Check the order type.",
        "module": 1,
        "chapter": 9,
        "chapter_title": "The Trading Terminal",
        "studied": True,
    }
    assert body["facts"]["pnl"] == 100
    assert body["facts"]["stop_loss_set"] is True
    assert body["facts"]["quantity"] == 10

    again = api.post(f"{BASE}/positions/{position_id}/review", json={})
    assert again.json()["cached"] is True
    assert reviewer.drafts == 1

    fresh = api.post(f"{BASE}/positions/{position_id}/review", json={"regenerate": True})
    assert fresh.json()["cached"] is False
    assert reviewer.drafts == 2


def test_review_notes_a_missing_stop_loss_and_unstudied_chapters(
    api: TestClient, signed_in: UserSwitch, desk: Desk, reviewer: Reviewer
) -> None:
    signed_in.grant((1, 6))
    position_id = closed_trade(api, desk)

    body = api.post(f"{BASE}/positions/{position_id}/review").json()

    assert reviewer.facts["stop_loss_set"] is False
    assert body["issues"][0]["studied"] is False


def test_review_sees_a_stop_loss_order_that_ended_the_trade(
    api: TestClient, signed_in: UserSwitch, desk: Desk, reviewer: Reviewer
) -> None:
    signed_in.grant((1, 9))
    order(api)
    order(api, side="SELL", order_type="SL_M", trigger_price=95)
    desk.now = ist(11, 0)
    desk.add_candle(ist(10, 35), 97, 98, 94, 95)
    position_id = positions(api, "closed")[0]["id"]

    api.post(f"{BASE}/positions/{position_id}/review")

    assert reviewer.facts["stop_loss_set"] is True
    assert reviewer.facts["exited_by_stop"] is True
    assert reviewer.facts["pnl"] == -50


def test_only_closed_positions_owned_by_the_learner_can_be_reviewed(
    api: TestClient, signed_in: UserSwitch, reviewer: Reviewer
) -> None:
    signed_in.grant((1, 6))
    order(api)
    open_id = positions(api)[0]["id"]

    assert api.post(f"{BASE}/positions/{open_id}/review").status_code == 409
    assert api.post(f"{BASE}/positions/{uuid4()}/review").status_code == 404

    signed_in.user = signed_in.other
    assert api.post(f"{BASE}/positions/{open_id}/review").status_code == 404


def test_review_failures_are_reported_without_provider_details(
    api: TestClient, signed_in: UserSwitch, desk: Desk, reviewer: Reviewer
) -> None:
    signed_in.grant((1, 6))
    position_id = closed_trade(api, desk)

    reviewer.error = RuntimeError("secret-provider-detail")
    failed = api.post(f"{BASE}/positions/{position_id}/review")
    assert failed.status_code == 502
    assert "secret" not in failed.text
    assert "LLM settings" in failed.json()["detail"]

    reviewer.error = ReviewError("The reviewer returned an answer that could not be read.")
    unreadable = api.post(f"{BASE}/positions/{position_id}/review")
    assert unreadable.status_code == 502
    assert "could not be read" in unreadable.json()["detail"]
