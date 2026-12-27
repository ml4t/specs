from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

import ml4t.specs as specs
from ml4t.specs import ExecutionFill, OrderSide


def test_execution_report_round_trips_without_inventing_missing_fee():
    fill = ExecutionFill(
        order_id="native-1",
        asset="SPY",
        side=OrderSide.BUY,
        quantity=60,
        price=100.01,
        execution_id="exec-1",
        executed_at=datetime(2026, 8, 11, 13, 30, tzinfo=UTC),
        received_at=datetime(2026, 8, 11, 13, 31, tzinfo=UTC),
    )
    assert ExecutionFill.from_mapping(fill.to_dict()) == fill
    assert fill.to_dict()["fee"] is None


@pytest.mark.parametrize(
    ("key", "value"),
    [("quantity", 0), ("price", float("nan")), ("executed_at", "2026-08-11T13:30:00")],
)
def test_invalid_execution_report_cannot_be_deserialized(key, value):
    payload = {
        "order_id": "native-1",
        "asset": "SPY",
        "side": "buy",
        "quantity": 60,
        "price": 100.01,
    }
    payload[key] = value
    with pytest.raises(ValueError, match=key):
        ExecutionFill.from_mapping(payload)


def test_execution_report_retains_fee_currency_and_negative_price():
    fill = ExecutionFill(
        order_id="native-1",
        asset="CL",
        side=OrderSide.SELL,
        quantity=2,
        price=-10,
        venue="NYMEX",
        fee=-0.03,
        fee_currency="USD",
        currency="USD",
        multiplier=1000,
    )
    assert ExecutionFill.from_mapping(fill.to_dict()) == fill


def test_execution_replay_does_not_drop_instrument_or_invent_venue_evidence():
    raw = {
        "order_id": "native-1",
        "asset": "MESZ26",
        "side": "buy",
        "quantity": 2,
        "price": 5000,
        "instrument_id": "catalog-72",
    }
    restored = ExecutionFill.from_mapping(raw).to_dict()
    assert restored.get("instrument_id") == "catalog-72"
    assert restored["venue_order_id"] is restored["venue"] is restored["execution_id"] is None
    assert restored["currency"] is restored["multiplier"] is None
    del raw["instrument_id"]
    assert "instrument_id" not in ExecutionFill.from_mapping(raw).to_dict()


def test_replay_fails_when_fill_identity_or_observed_terms_conflict():
    binding = specs.InstrumentBinding(
        asset="MESZ26",
        instrument_id="catalog-72",
        instrument_type="future",
        exchange="CME",
        root="MES",
        expiry=date(2026, 12, 18),
        multiplier=5,
        currency="USD",
        tick_size=0.25,
        quantity_increment=1,
        available_at=datetime(2026, 7, 1, tzinfo=UTC),
    )
    fill = ExecutionFill(
        order_id="order-1",
        asset="MESZ26",
        side=OrderSide.BUY,
        quantity=2,
        price=5000,
        instrument_id="catalog-72",
    )
    fill.validate_instrument(binding)
    replace(fill, currency="USD", multiplier=5).validate_instrument(binding)
    for changed in (
        replace(fill, instrument_id=None),
        replace(fill, instrument_id="catalog-71"),
        replace(fill, asset="MESU26"),
        replace(fill, currency="CAD"),
        replace(fill, multiplier=1),
    ):
        with pytest.raises(ValueError, match="conflicts"):
            changed.validate_instrument(binding)
