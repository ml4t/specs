"""Order quantities from a frozen decision and a later opening observation."""

import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest

import ml4t.specs as specs

FIXTURES = Path(__file__).parent / "fixtures"
CASE = json.loads((FIXTURES / "sizing_v1.json").read_text())
OPEN = datetime.fromisoformat(CASE["as_of"])
POLICY = specs.ExecutionPolicy.from_mapping(CASE["policy"])
FUTURES = specs.BoundTargetIntent.from_mapping(
    json.loads((FIXTURES / CASE["futures"]["target"]).read_text())
)


def stocks(
    weights: dict[str, float], *, step: float = 1, **changes: Any
) -> specs.BoundTargetIntent:
    measure = changes.get("measure", specs.TargetMeasure.WEIGHT)
    intent = replace(
        FUTURES.intent,
        targets=tuple(specs.AssetTarget(a, measure, v) for a, v in weights.items()),
        **changes,
    )
    bindings = tuple(
        specs.InstrumentBinding(
            asset=asset,
            instrument_id=f"equity-{asset}",
            instrument_type="equity",
            exchange="XNAS",
            currency="USD",
            multiplier=1,
            tick_size=0.01,
            quantity_increment=step,
            available_at=intent.information_cutoff,
        )
        for asset in weights
    )
    return specs.BoundTargetIntent(intent, bindings)


def size(
    bound: specs.BoundTargetIntent,
    price: float = 100,
    **changes: Any,
) -> dict[str, float]:
    args: dict[str, Any] = {
        "equity": CASE["equity"],
        "cash": CASE["cash"],
        "policy": POLICY,
        "as_of": OPEN,
        "opening_session": bound.intent.effective_session,
        "holdings": {b.asset: 0 for b in bound.bindings},
        "prices": {b.asset: (price, OPEN) for b in bound.bindings},
    }
    return specs.size_target_orders(bound, **(args | changes))


def test_target_units_and_residuals():
    future = CASE["futures"]
    prices = {a: (p, OPEN) for a, p in future["prices"].items()}
    assert size(FUTURES, prices=prices) == future["orders"]
    assert size(FUTURES, prices=prices, holdings=future["orders"]) == {}
    assert size(FUTURES, prices=prices, holdings={"MESU26": -1, "MESZ26": -1}) == {
        "MESU26": -1,
        "MESZ26": 3,
    }
    assert size(stocks({"A": -0.5, "B": 0.5}), 5000) == {"A": -10, "B": 10}
    stock = CASE["stocks"]
    prices = {a: (p, OPEN) for a, p in stock["prices"].items()}
    for policy in ("keep_cash", "largest_remainder"):
        bound = stocks(stock["weights"], residual=policy)
        assert size(bound, prices=prices) == stock[policy]
        assert size(bound, prices=prices, holdings=stock[policy], cash=79_900) == {}


def test_costs_reserve_only_new_units_and_reversal_covers():
    policy = replace(POLICY, fee_bps=10, spread_bps=20, slippage_bps=30, impact_bps=40)
    target = stocks({"A": 1})
    assert size(target, policy=policy) == {"A": 990}
    assert size(target, policy=policy, holdings={"A": 1000}) == {}
    assert size(target, policy=policy, holdings={"A": 1100}) == {"A": -100}
    # 900 units are already held. Buying 99 costs 9999 including the fee.
    assert size(target, policy=policy, holdings={"A": 900}) == {"A": 99}
    # Cover 10 shorts and buy 990 units. Only a 1000-unit buy fits the budget.
    assert size(target, policy=policy, holdings={"A": -10}) == {"A": 1000}
    assert size(FUTURES, 5000, policy=policy) == {"MESU26": -2, "MESZ26": 1}
    with pytest.raises(ValueError, match="reversal"):
        size(stocks({"A": 0.00001}), policy=policy, holdings={"A": -10})


def test_quoted_cost_can_raise_but_never_replace_the_declared_reserve():
    target = stocks({"A": 1})
    assert size(target, estimate_cost=lambda asset, delta: 5) == {"A": 999}
    assert size(target, estimate_cost=lambda asset, delta: delta * 0.25) == {"A": 997}
    assert size(
        target, estimate_cost=lambda asset, delta: 5, policy=replace(POLICY, fee_bps=100)
    ) == {"A": 990}
    with pytest.raises(ValueError, match="non-negative"):
        size(target, estimate_cost=lambda asset, delta: -1)
    with pytest.raises(ValueError, match="reversal"):
        size(stocks({"A": 0.00001}), holdings={"A": -10}, estimate_cost=lambda asset, delta: 5)


def test_buffer_is_taken_once_and_signed_quantities_bypass_weight_sizing():
    target = stocks({"A": -0.5, "B": 0.5}, cash_buffer=0.2, step=3)
    assert size(target, price=5000, cash_buffer=0.1) == {"A": -6, "B": 6}
    assert size(target, price=5000, cash_buffer=0.5) == {"A": -3, "B": 3}
    target = stocks({"A": -0.15, "B": 0.15}, step=0.1, measure="quantity", rounding="nearest")
    assert size(target, cash_buffer=0.9, policy=replace(POLICY, fee_bps=500)) == {
        "A": -0.2,
        "B": 0.2,
    }
    exact = stocks({"A": 0.3}, step=0.1, measure="quantity", rounding="none")
    assert size(exact, holdings={"A": 0.1}) == {"A": 0.2}


def test_cash_and_fees_limit_the_extra_lots_and_trims_free_only_their_net_proceeds():
    # Each budget of 464.60 buys 4.6 lots at 101 per lot. The tie goes to A.
    target = stocks({"B": 0.004646, "A": 0.004646}, residual="largest_remainder")
    policy = replace(POLICY, fee_bps=100)
    assert size(target, cash=908, policy=policy) == {"A": 4, "B": 4}
    assert size(target, cash=909, policy=policy) == {"A": 5, "B": 4}
    held = {"A": 10, "B": 0}
    assert size(target, cash=0, holdings=held, policy=policy) == {"A": -5, "B": 4}
    assert held == {"A": 10, "B": 0}
    target = stocks({"A": 0.0019, "B": 0.0019, "C": 0.0019}, residual="largest_remainder")
    assert size(target, cash=400) == {"A": 2, "B": 1, "C": 1}


def test_futures_residual_uses_lot_notional_without_a_principal_transfer():
    intent = replace(
        FUTURES.intent,
        targets=tuple(replace(t, value=0.4) for t in FUTURES.intent.targets),
        residual="largest_remainder",
    )
    target = specs.BoundTargetIntent(intent, FUTURES.bindings)
    assert size(target, 5000, cash=0) == {"MESU26": 2, "MESZ26": 1}


@pytest.mark.parametrize(
    "changes",
    [
        {"step": 0.1},
        {"rounding": "nearest"},
        {"rounding": "none"},
        {"measure": "quantity"},
    ],
)
def test_unsupported_largest_remainder_rejects_the_batch(changes):
    with pytest.raises(ValueError, match="largest_remainder"):
        size(stocks({"A": 0.5}, residual="largest_remainder", **changes))


@pytest.mark.parametrize("changes", [{"rounding": "none"}, {"residual": "reject"}])
def test_off_grid_second_target_does_not_return_any_orders(changes):
    holdings = {"A": 30, "B": 0}
    target = stocks({"A": 0.5, "B": 0.0011}, **changes)
    with pytest.raises(ValueError, match="rounding residual"):
        size(target, holdings=holdings)
    assert holdings == {"A": 30, "B": 0}


def test_second_observation_must_be_known_by_sizing_time_even_after_a_session_gap():
    assert size(FUTURES, 5000, as_of=OPEN) == {"MESU26": -2, "MESZ26": 2}
    prices = {"MESU26": (5000, OPEN), "MESZ26": (5000, OPEN + timedelta(microseconds=1))}
    with pytest.raises(ValueError, match="MESZ26"):
        size(FUTURES, prices=prices)
    with pytest.raises(ValueError, match="precedes"):
        size(FUTURES, as_of=FUTURES.intent.information_cutoff)


def test_missing_or_invalid_second_holding_rejects_before_quoting_any_cost():
    target = stocks({"A": 0.5, "B": 0.2})

    def unexpected(asset: str, delta: float) -> float:
        raise AssertionError("cost quote before complete preflight")

    for holdings in ({"A": 0}, {"A": 0, "B": 0.5}):
        with pytest.raises(ValueError, match="B"):
            size(target, holdings=holdings, estimate_cost=unexpected)
    with pytest.raises(ValueError, match="missing"):
        size(target, prices={"A": (100, OPEN)}, estimate_cost=unexpected)
    mixed = replace(
        target, bindings=(target.bindings[0], replace(target.bindings[1], currency="CAD"))
    )
    with pytest.raises(ValueError, match="currency"):
        size(mixed)


@pytest.mark.parametrize(
    "changes", [{"cash_buffer": 1}, {"equity": 0}, {"cash": float("inf")}, {"price": 0}]
)
def test_invalid_financial_inputs_never_produce_orders(changes):
    with pytest.raises(ValueError):
        size(FUTURES, **changes)


def test_only_fractional_lots_can_receive_residual_and_expensive_candidates_are_skipped():
    target = stocks({"A": 0.0038, "B": 0.0015, "C": 0.001}, residual="largest_remainder")
    prices = {"A": (200, OPEN), "B": (100, OPEN), "C": (100, OPEN)}
    # A has the largest residual but the 150 available after whole lots only funds B.
    assert size(target, prices=prices, cash=550) == {"A": 1, "B": 2, "C": 1}
    # Even with cash, do not use the unallocated portfolio weight for another lot.
    assert size(stocks({"A": 0.0019}, residual="largest_remainder")) == {"A": 1}


def test_price_after_decision_cutoff_requires_explicit_client_opening_evidence():
    earlier = FUTURES.intent.information_cutoff
    prices = {b.asset: (5000, earlier) for b in FUTURES.bindings}
    assert size(FUTURES, prices=prices, opening_session=None) == {"MESU26": -2, "MESZ26": 2}
    prices["MESZ26"] = (5000, FUTURES.intent.decision_time)
    with pytest.raises(ValueError, match="MESZ26"):
        size(FUTURES, prices=prices, opening_session=None)
    with pytest.raises(ValueError, match="session"):
        size(FUTURES, opening_session=OPEN.date() + timedelta(days=1))
    with pytest.raises(ValueError, match="session"):
        size(FUTURES, opening_session=OPEN.date(), as_of=OPEN + timedelta(days=4))
    with pytest.raises(ValueError, match="precede"):
        size(FUTURES, as_of=FUTURES.intent.decision_time)
    with pytest.raises(ValueError, match="client"):
        size(
            FUTURES,
            opening_session=OPEN.date(),
            policy=replace(POLICY, opening_auction="broker_native"),
        )


def test_opening_sizing_requires_a_compatible_execution_policy():
    with pytest.raises(ValueError, match="pre_open"):
        size(stocks({"SPY": 0.5}, effective_phase="market_event"))
    for policy in (
        replace(POLICY, market_fill_phase="market_event", opening_auction="disabled"),
        replace(POLICY, supported_sessions=("extended",)),
    ):
        with pytest.raises(ValueError, match="regular"):
            size(FUTURES, policy=policy)


def test_unbound_or_unrepresentable_order_cannot_reach_an_executor():
    with pytest.raises(TypeError, match="BoundTargetIntent"):
        specs.size_target_orders(
            cast(Any, FUTURES.intent),
            equity=100_000,
            cash=100_000,
            prices={},
            holdings={},
            policy=POLICY,
            as_of=OPEN,
        )
    with pytest.raises(ValueError, match="precision"):
        size(stocks({"A": 1.0}), equity=1e16, price=1, holdings={"A": 1})


def test_negative_largest_remainder_positions_or_targets_fail_before_allocation():
    with pytest.raises(ValueError, match="largest_remainder"):
        size(stocks({"A": 0.5, "B": -0.01}, residual="largest_remainder"))
    with pytest.raises(ValueError, match="largest_remainder"):
        size(stocks({"A": 0.5}, residual="largest_remainder"), holdings={"A": -1})
