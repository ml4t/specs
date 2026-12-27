from __future__ import annotations

import json
import math
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, cast

import pytest
from hypothesis import given
from hypothesis import strategies as st

import ml4t.specs as specs
from ml4t.specs import (
    AssetTarget,
    BarPathPolicy,
    CanonicalChildOrderIntent,
    CanonicalTargetIntent,
    EvaluationMode,
    ExecutionBehavior,
    ExecutionCapability,
    ExecutionPolicy,
    ExitReason,
    FillEligibility,
    IntentReason,
    LifecyclePhase,
    LifecycleVersion,
    OrderParameters,
    OrderSide,
    OrderType,
    PositionActionType,
    PositionRuleDefinition,
    PositionRulePolicy,
    PositionRuleState,
    PositionRuleType,
    ResidualPolicy,
    RoundingPolicy,
    RuleActivation,
    RuleComposition,
    ScaledExitTarget,
    SessionPolicy,
    TargetMeasure,
    TimeInForce,
    canonical_intent_fixture,
    compare_child_intents,
    compare_target_intents,
    validate_child_against_policy,
    validate_child_lineage,
    validate_rule_policy_against_execution_policy,
    validate_state_against_policy,
    validate_target_against_rule_policy,
)

DECISION_TIME = datetime(2026, 8, 8, 13, 0, tzinfo=UTC)
FIXTURE_PATH = Path(__file__).parent / "fixtures" / "canonical_intent_v1.json"


def target(**overrides: Any) -> CanonicalTargetIntent:
    values: dict[str, Any] = {
        "intent_id": "target-1",
        "decision_time": DECISION_TIME,
        "information_cutoff": DECISION_TIME - timedelta(seconds=1),
        "effective_session": date(2026, 8, 10),
        "effective_phase": LifecyclePhase.PRE_OPEN,
        "targets": (AssetTarget("SPY", TargetMeasure.WEIGHT, 0.5),),
        "idempotency_key": "target-key",
        "measure": TargetMeasure.WEIGHT,
        "cash_buffer": 0.05,
        "rounding": RoundingPolicy.TOWARD_ZERO,
        "residual": ResidualPolicy.KEEP_CASH,
        "reason": IntentReason.REBALANCE,
        "lifecycle_version": LifecycleVersion.V1,
    }
    values.update(overrides)
    return CanonicalTargetIntent(**cast("Any", values))


def child(**overrides: Any) -> CanonicalChildOrderIntent:
    values = {
        "child_intent_id": "child-1",
        "target_intent_id": "target-1",
        "idempotency_key": "child-key",
        "asset": "SPY",
        "side": OrderSide.BUY,
        "quantity": 10.0,
        "order_type": OrderType.MARKET,
        "parameters": OrderParameters(),
        "decision_session": date(2026, 8, 10),
        "effective_session": date(2026, 8, 10),
        "eligibility_phase": LifecyclePhase.PRE_OPEN,
        "fill_eligibility": FillEligibility.OPENING_AUCTION,
        "time_in_force": TimeInForce.OPG,
        "session_policy": SessionPolicy.REGULAR,
        "capabilities": (ExecutionCapability.OPENING_AUCTION,),
        "reason": IntentReason.REBALANCE,
        "lifecycle_version": LifecycleVersion.V1,
    }
    values.update(overrides)
    return CanonicalChildOrderIntent(**cast("Any", values))


def execution_policy(**overrides: Any) -> ExecutionPolicy:
    values = {
        "policy_id": "execution-1",
        "market_fill_phase": LifecyclePhase.OPENING_AUCTION,
        "opening_auction": ExecutionBehavior.BROKER_NATIVE,
        "close_auction": ExecutionBehavior.BROKER_NATIVE,
        "limit": ExecutionBehavior.BROKER_NATIVE,
        "stop": ExecutionBehavior.CLIENT,
        "stop_limit": ExecutionBehavior.CLIENT,
        "trailing": ExecutionBehavior.CLIENT,
        "contingent": ExecutionBehavior.DISABLED,
        "fee_bps": 1.0,
        "slippage_bps": 2.0,
        "spread_bps": 3.0,
        "impact_bps": 4.0,
        "latency_ms": 5.0,
        "liquidity_fraction": 0.1,
        "allow_partial_fills": True,
        "bar_path": BarPathPolicy.REJECT_AMBIGUOUS,
    }
    values.update(overrides)
    return ExecutionPolicy(**cast("Any", values))


def rule_state(**overrides: Any) -> PositionRuleState:
    values = {
        "policy_id": "rules-1",
        "rule_id": "stop",
        "asset": "SPY",
        "activation": RuleActivation.ACTIVE,
        "entry_time": DECISION_TIME,
        "entry_side": OrderSide.BUY,
        "entry_price": 100.0,
        "entry_quantity": 10.0,
        "high_water_mark": 110.0,
        "low_water_mark": 95.0,
        "max_favorable_excursion": 0.1,
        "max_adverse_excursion": -0.05,
        "remaining_exit_quantity": 10.0,
        "idempotency_key": "rule-state-key",
        "action": PositionActionType.HOLD,
        "exit_reason": ExitReason.NONE,
        "evaluation_mode": EvaluationMode.CLIENT,
    }
    values.update(overrides)
    return PositionRuleState(**cast("Any", values))


def position_rule(
    rule_id: str, rule_type: PositionRuleType, **overrides: Any
) -> PositionRuleDefinition:
    parameters = {
        PositionRuleType.STOP_LOSS: (("pct", 0.05),),
        PositionRuleType.TAKE_PROFIT: (("pct", 0.1),),
        PositionRuleType.TRAILING_STOP: (("pct", 0.05),),
        PositionRuleType.TIME_EXIT: (("max_bars", 20),),
        PositionRuleType.SCALED_EXIT: (),
        PositionRuleType.COMPOSITE: (),
    }[rule_type]
    values: dict[str, Any] = {"parameters": parameters}
    if rule_type is PositionRuleType.SCALED_EXIT:
        values["scaled_targets"] = (ScaledExitTarget(0.05, 0.25),)
    values.update(overrides)
    return PositionRuleDefinition(rule_id, rule_type, **values)


def test_golden_fixture_loads_unchanged_and_round_trips() -> None:
    fixture = canonical_intent_fixture()
    assert fixture == json.loads(FIXTURE_PATH.read_text())
    assert json.dumps(fixture, indent=2, sort_keys=True) + "\n" == FIXTURE_PATH.read_text()
    assert json.loads(json.dumps(fixture)) == fixture
    restored_target = CanonicalTargetIntent.from_mapping(fixture["target"])
    restored_child = CanonicalChildOrderIntent.from_mapping(fixture["child"])

    assert restored_target.to_dict() == fixture["target"]
    assert restored_child.to_dict() == fixture["child"]
    validate_child_lineage(restored_target, restored_child)


@given(
    target_values=st.lists(
        st.tuples(
            st.floats(allow_nan=False, allow_infinity=False, width=64),
            st.one_of(st.none(), st.sampled_from(("rules-a", "rules-b"))),
        ),
        min_size=1,
        max_size=8,
    ),
    measure=st.sampled_from(TargetMeasure),
)
def test_generated_target_intents_round_trip(
    target_values: list[tuple[float, str | None]], measure: TargetMeasure
) -> None:
    original = target(
        measure=measure,
        targets=tuple(
            AssetTarget(
                f"ASSET-{index:03d}",
                measure,
                value,
                position_rule_policy_id=policy_id,
            )
            for index, (value, policy_id) in enumerate(target_values)
        ),
    )
    restored = CanonicalTargetIntent.from_mapping(original.to_dict())

    assert restored == original
    assert tuple(item.value for item in restored.targets) == tuple(
        value for value, _ in target_values
    )


def test_target_round_trip_and_optional_position_rule_policy() -> None:
    original = target(position_rule_policy_id="rules-1")

    assert CanonicalTargetIntent.from_mapping(original.to_dict()) == original


def test_asset_target_position_rule_policy_round_trip_preserves_legacy_shape() -> None:
    legacy = AssetTarget("SPY", TargetMeasure.WEIGHT, 0.5)
    expected_legacy = {"asset": "SPY", "measure": "weight", "value": 0.5}

    assert legacy.to_dict() == expected_legacy
    assert AssetTarget.from_mapping(expected_legacy) == legacy

    target_with_policy = AssetTarget(
        "QQQ",
        TargetMeasure.WEIGHT,
        0.4,
        position_rule_policy_id=" trailing-5 ",
    )
    assert target_with_policy.position_rule_policy_id == "trailing-5"
    assert target_with_policy.to_dict() == {
        "asset": "QQQ",
        "measure": "weight",
        "value": 0.4,
        "position_rule_policy_id": "trailing-5",
    }
    assert AssetTarget.from_mapping(target_with_policy.to_dict()) == target_with_policy


@pytest.mark.parametrize("policy_id", ["", " "])
def test_asset_target_rejects_empty_position_rule_policy_id(policy_id: str) -> None:
    with pytest.raises(ValueError, match="position_rule_policy_id"):
        AssetTarget(
            "SPY",
            TargetMeasure.WEIGHT,
            0.5,
            position_rule_policy_id=policy_id,
        )


def test_target_rejects_mixed_intent_and_asset_rule_policy_modes() -> None:
    with pytest.raises(ValueError, match="intent-level.*target-level"):
        target(
            position_rule_policy_id="default-stop",
            targets=(
                AssetTarget(
                    "SPY",
                    TargetMeasure.WEIGHT,
                    0.5,
                    position_rule_policy_id="asset-stop",
                ),
            ),
        )


def test_target_order_is_canonical_by_asset() -> None:
    first = target(
        targets=(
            AssetTarget("SPY", TargetMeasure.WEIGHT, 0.5),
            AssetTarget("QQQ", TargetMeasure.WEIGHT, 0.4),
        )
    )
    second = target(targets=tuple(reversed(first.targets)))

    assert first == second
    assert tuple(item.asset for item in first.targets) == ("QQQ", "SPY")
    assert compare_target_intents(first, second).equivalent


def test_target_materializes_single_pass_iterables_before_validation() -> None:
    valid_targets = (
        AssetTarget(asset, TargetMeasure.WEIGHT, value) for asset, value in [("SPY", 1)]
    )
    original = target(targets=valid_targets)

    assert original.targets == (AssetTarget("SPY", TargetMeasure.WEIGHT, 1),)
    with pytest.raises(ValueError, match="measure"):
        target(targets=(AssetTarget("SPY", TargetMeasure.QUANTITY, 1) for _ in range(1)))
    with pytest.raises(TypeError, match="iterable"):
        target(targets=cast("Any", "SPY"))


@pytest.mark.parametrize(
    ("overrides", "error", "message"),
    [
        ({"intent_id": ""}, ValueError, "intent_id"),
        ({"idempotency_key": " "}, ValueError, "idempotency_key"),
        ({"decision_time": datetime(2026, 8, 8)}, ValueError, "decision_time"),
        (
            {"information_cutoff": datetime(2026, 8, 8, tzinfo=timezone(timedelta(hours=1)))},
            ValueError,
            "information_cutoff",
        ),
        ({"information_cutoff": DECISION_TIME + timedelta(seconds=1)}, ValueError, "must not"),
        ({"effective_session": DECISION_TIME}, TypeError, "date"),
        ({"effective_session": cast("Any", "2026-08-10")}, TypeError, "date"),
        (
            {
                "decision_time": datetime(2026, 8, 20, tzinfo=UTC),
                "information_cutoff": datetime(2026, 8, 20, tzinfo=UTC),
                "effective_session": date(2026, 8, 10),
            },
            ValueError,
            "stale",
        ),
        ({"effective_phase": cast("Any", "run_start")}, ValueError, "does not allow"),
        ({"targets": ()}, ValueError, "must not be empty"),
        ({"targets": cast("Any", 1)}, TypeError, "targets must be an iterable"),
        ({"targets": cast("Any", ({"asset": "SPY"},))}, TypeError, "AssetTarget"),
        (
            {
                "targets": (
                    AssetTarget("SPY", TargetMeasure.WEIGHT, 0.5),
                    AssetTarget("SPY", TargetMeasure.WEIGHT, 0.4),
                )
            },
            ValueError,
            "each asset once",
        ),
        (
            {"targets": (AssetTarget("SPY", TargetMeasure.QUANTITY, 1),)},
            ValueError,
            "measure",
        ),
        ({"cash_buffer": cast("Any", True)}, TypeError, "number"),
        ({"cash_buffer": math.inf}, ValueError, "finite"),
        ({"cash_buffer": -0.1}, ValueError, r"\[0, 1\)"),
        ({"cash_buffer": 1.0}, ValueError, r"\[0, 1\)"),
        ({"position_rule_policy_id": ""}, ValueError, "position_rule_policy_id"),
        ({"lifecycle_version": cast("Any", "2")}, ValueError, "version"),
    ],
)
def test_target_rejection_is_atomic(
    overrides: dict[str, Any], error: type[Exception], message: str
) -> None:
    registry: list[CanonicalTargetIntent] = []
    with pytest.raises(error, match=message):
        registry.append(target(**overrides))
    assert registry == []


@pytest.mark.parametrize("value", ["", " "])
def test_asset_target_rejects_empty_asset(value: str) -> None:
    with pytest.raises(ValueError, match="asset"):
        AssetTarget(value, TargetMeasure.WEIGHT, 0.5)


def test_asset_target_rejects_non_string_asset() -> None:
    with pytest.raises(TypeError, match="must be a string"):
        AssetTarget(cast("Any", 1), TargetMeasure.WEIGHT, 0.5)


@pytest.mark.parametrize("value", [math.inf, math.nan])
def test_asset_target_rejects_nonfinite_value(value: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        AssetTarget("SPY", TargetMeasure.WEIGHT, value)


def test_asset_target_mapping_and_invalid_target_collections() -> None:
    asset_target = AssetTarget("SPY", TargetMeasure.WEIGHT, 0.5)
    assert AssetTarget.from_mapping(asset_target.to_dict()) == asset_target
    record = target().to_dict()
    for invalid in ("targets", 1):
        record["targets"] = invalid
        with pytest.raises(TypeError, match="targets"):
            CanonicalTargetIntent.from_mapping(record)

    record = target().to_dict()
    record["targets"] = [["SPY", "weight", 0.5]]
    with pytest.raises(TypeError, match="each target"):
        CanonicalTargetIntent.from_mapping(record)


@pytest.mark.parametrize(
    ("order_type", "parameters", "capabilities"),
    [
        (OrderType.MARKET, OrderParameters(), ()),
        (
            OrderType.LIMIT,
            OrderParameters(limit_price=100),
            (ExecutionCapability.LIMIT,),
        ),
        (OrderType.STOP, OrderParameters(stop_price=99), (ExecutionCapability.STOP,)),
        (
            OrderType.STOP_LIMIT,
            OrderParameters(stop_price=99, limit_price=98),
            (ExecutionCapability.STOP_LIMIT,),
        ),
        (
            OrderType.TRAILING_STOP,
            OrderParameters(trail_amount=2),
            (ExecutionCapability.TRAILING_STOP,),
        ),
        (
            OrderType.TRAILING_STOP,
            OrderParameters(trail_percent=0.02),
            (ExecutionCapability.TRAILING_STOP,),
        ),
        (OrderType.MOC, OrderParameters(), (ExecutionCapability.CLOSE_AUCTION,)),
    ],
)
def test_child_order_types_round_trip(
    order_type: OrderType,
    parameters: OrderParameters,
    capabilities: tuple[ExecutionCapability, ...],
) -> None:
    eligibility = (
        FillEligibility.CLOSE_AUCTION if order_type is OrderType.MOC else FillEligibility.NEXT_PHASE
    )
    time_in_force = TimeInForce.CLS if order_type is OrderType.MOC else TimeInForce.DAY
    original = child(
        order_type=order_type,
        parameters=parameters,
        eligibility_phase=LifecyclePhase.INTRABAR,
        fill_eligibility=eligibility,
        time_in_force=time_in_force,
        capabilities=capabilities,
    )

    assert CanonicalChildOrderIntent.from_mapping(original.to_dict()) == original


@pytest.mark.parametrize(
    ("overrides", "capability"),
    [
        (
            {
                "time_in_force": TimeInForce.OPG,
                "fill_eligibility": FillEligibility.OPENING_AUCTION,
            },
            ExecutionCapability.OPENING_AUCTION,
        ),
        (
            {
                "time_in_force": TimeInForce.CLS,
                "fill_eligibility": FillEligibility.CLOSE_AUCTION,
            },
            ExecutionCapability.CLOSE_AUCTION,
        ),
        (
            {"fill_eligibility": FillEligibility.OPENING_AUCTION},
            ExecutionCapability.OPENING_AUCTION,
        ),
        (
            {"fill_eligibility": FillEligibility.CLOSE_AUCTION},
            ExecutionCapability.CLOSE_AUCTION,
        ),
    ],
)
def test_auction_semantics_require_matching_capability(
    overrides: dict[str, Any], capability: ExecutionCapability
) -> None:
    values: dict[str, Any] = {
        "time_in_force": TimeInForce.DAY,
        "fill_eligibility": FillEligibility.NEXT_PHASE,
        "capabilities": (),
    }
    values.update(overrides)

    with pytest.raises(ValueError, match=capability.value):
        child(**values)

    values["capabilities"] = (capability,)
    assert child(**values).capabilities == (capability,)


def test_child_capability_order_is_canonical() -> None:
    capabilities = (ExecutionCapability.PARTIAL_FILL, ExecutionCapability.CONTINGENT)
    first = child(
        eligibility_phase=LifecyclePhase.INTRABAR,
        fill_eligibility=FillEligibility.NEXT_PHASE,
        time_in_force=TimeInForce.DAY,
        capabilities=capabilities,
    )
    second = child(
        eligibility_phase=LifecyclePhase.INTRABAR,
        fill_eligibility=FillEligibility.NEXT_PHASE,
        time_in_force=TimeInForce.DAY,
        capabilities=tuple(reversed(capabilities)),
    )

    assert first == second
    assert first.capabilities == (
        ExecutionCapability.CONTINGENT,
        ExecutionCapability.PARTIAL_FILL,
    )
    assert compare_child_intents(first, second).equivalent


@pytest.mark.parametrize(
    ("overrides", "error", "message"),
    [
        ({"child_intent_id": ""}, ValueError, "child_intent_id"),
        ({"target_intent_id": ""}, ValueError, "target_intent_id"),
        ({"idempotency_key": ""}, ValueError, "idempotency_key"),
        ({"asset": ""}, ValueError, "asset"),
        ({"quantity": 0}, ValueError, "positive and unsigned"),
        ({"quantity": -1}, ValueError, "positive and unsigned"),
        ({"quantity": 10**400}, ValueError, "finite"),
        ({"quantity": cast("Any", True)}, TypeError, "number"),
        ({"decision_session": DECISION_TIME}, TypeError, "decision_session"),
        ({"decision_session": cast("Any", "2026-08-10")}, TypeError, "decision_session"),
        ({"effective_session": DECISION_TIME}, TypeError, "effective_session"),
        ({"effective_session": cast("Any", "2026-08-10")}, TypeError, "effective_session"),
        ({"parameters": cast("Any", {"limit_price": 100})}, TypeError, "OrderParameters"),
        (
            {"decision_session": date(2026, 8, 11), "effective_session": date(2026, 8, 10)},
            ValueError,
            "must not precede",
        ),
        (
            {
                "decision_session": date(2026, 8, 10),
                "effective_session": date(2026, 8, 11),
                "eligibility_phase": LifecyclePhase.INTRABAR,
                "fill_eligibility": FillEligibility.CURRENT_PHASE,
                "time_in_force": TimeInForce.IOC,
                "capabilities": (),
            },
            ValueError,
            "requires the decision session",
        ),
        ({"capabilities": cast("Any", "limit")}, TypeError, "capabilities must be an iterable"),
        ({"capabilities": cast("Any", 1)}, TypeError, "capabilities must be an iterable"),
        ({"eligibility_phase": LifecyclePhase.RUN_END}, ValueError, "does not allow"),
        (
            {"order_type": OrderType.LIMIT, "parameters": OrderParameters(), "capabilities": ()},
            ValueError,
            "requires capability",
        ),
        (
            {
                "capabilities": (
                    ExecutionCapability.OPENING_AUCTION,
                    ExecutionCapability.OPENING_AUCTION,
                )
            },
            ValueError,
            "unique",
        ),
        (
            {
                "eligibility_phase": LifecyclePhase.CLOSE,
                "fill_eligibility": FillEligibility.CURRENT_PHASE,
                "time_in_force": TimeInForce.DAY,
                "capabilities": (),
            },
            ValueError,
            "market-fill phase",
        ),
        (
            {
                "eligibility_phase": LifecyclePhase.CLOSE,
                "order_type": OrderType.MOC,
                "fill_eligibility": FillEligibility.CLOSE_AUCTION,
                "time_in_force": TimeInForce.CLS,
                "capabilities": (ExecutionCapability.CLOSE_AUCTION,),
            },
            ValueError,
            "current_close",
        ),
        (
            {
                "eligibility_phase": LifecyclePhase.OPENING_AUCTION,
                "fill_eligibility": FillEligibility.OPENING_AUCTION,
                "time_in_force": TimeInForce.OPG,
                "capabilities": (ExecutionCapability.OPENING_AUCTION,),
            },
            ValueError,
            "current_open",
        ),
        (
            {
                "eligibility_phase": LifecyclePhase.INTRABAR,
                "fill_eligibility": FillEligibility.CURRENT_PHASE,
                "time_in_force": TimeInForce.IOC,
                "capabilities": (),
            },
            ValueError,
            "current_high, current_low",
        ),
        (
            {
                "eligibility_phase": LifecyclePhase.PRE_OPEN,
                "fill_eligibility": FillEligibility.CURRENT_PHASE,
                "time_in_force": TimeInForce.IOC,
                "capabilities": (),
            },
            ValueError,
            "market-fill phase",
        ),
        (
            {
                "order_type": OrderType.LIMIT,
                "parameters": OrderParameters(limit_price=100),
                "eligibility_phase": LifecyclePhase.PRE_OPEN,
                "fill_eligibility": FillEligibility.CURRENT_PHASE,
                "time_in_force": TimeInForce.IOC,
                "capabilities": (ExecutionCapability.LIMIT,),
            },
            ValueError,
            "market-fill phase",
        ),
        (
            {
                "eligibility_phase": LifecyclePhase.OPENING_AUCTION,
                "fill_eligibility": FillEligibility.CURRENT_PHASE,
                "time_in_force": TimeInForce.IOC,
                "capabilities": (),
            },
            ValueError,
            "current_open",
        ),
        (
            {
                "order_type": OrderType.LIMIT,
                "parameters": OrderParameters(),
                "capabilities": (
                    ExecutionCapability.LIMIT,
                    ExecutionCapability.OPENING_AUCTION,
                ),
            },
            ValueError,
            "limit_price",
        ),
        (
            {
                "order_type": OrderType.STOP,
                "parameters": OrderParameters(),
                "capabilities": (
                    ExecutionCapability.STOP,
                    ExecutionCapability.OPENING_AUCTION,
                ),
            },
            ValueError,
            "stop_price",
        ),
        (
            {
                "order_type": OrderType.STOP_LIMIT,
                "parameters": OrderParameters(stop_price=99),
                "capabilities": (
                    ExecutionCapability.STOP_LIMIT,
                    ExecutionCapability.OPENING_AUCTION,
                ),
            },
            ValueError,
            "stop_price and limit_price",
        ),
        (
            {
                "order_type": OrderType.TRAILING_STOP,
                "parameters": OrderParameters(),
                "capabilities": (
                    ExecutionCapability.TRAILING_STOP,
                    ExecutionCapability.OPENING_AUCTION,
                ),
            },
            ValueError,
            "exactly one",
        ),
        (
            {
                "order_type": OrderType.TRAILING_STOP,
                "parameters": OrderParameters(trail_amount=1, trail_percent=0.01),
                "capabilities": (
                    ExecutionCapability.TRAILING_STOP,
                    ExecutionCapability.OPENING_AUCTION,
                ),
            },
            ValueError,
            "exactly one",
        ),
        ({"lifecycle_version": cast("Any", "2")}, ValueError, "version"),
    ],
)
def test_child_rejection_is_atomic(
    overrides: dict[str, Any], error: type[Exception], message: str
) -> None:
    registry: list[CanonicalChildOrderIntent] = []
    with pytest.raises(error, match=message):
        registry.append(child(**overrides))
    assert registry == []


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        (
            {
                "fill_eligibility": FillEligibility.NEXT_PHASE,
                "time_in_force": TimeInForce.OPG,
                "capabilities": (ExecutionCapability.OPENING_AUCTION,),
            },
            "opg time in force requires opening_auction",
        ),
        (
            {
                "order_type": OrderType.MOC,
                "fill_eligibility": FillEligibility.OPENING_AUCTION,
                "time_in_force": TimeInForce.OPG,
                "capabilities": (
                    ExecutionCapability.CLOSE_AUCTION,
                    ExecutionCapability.OPENING_AUCTION,
                ),
            },
            "moc order requires close_auction",
        ),
        (
            {
                "fill_eligibility": FillEligibility.OPENING_AUCTION,
                "time_in_force": TimeInForce.CLS,
                "capabilities": (
                    ExecutionCapability.CLOSE_AUCTION,
                    ExecutionCapability.OPENING_AUCTION,
                ),
            },
            "cls time in force requires close_auction",
        ),
        (
            {
                "fill_eligibility": FillEligibility.NEXT_PHASE,
                "time_in_force": TimeInForce.IOC,
                "capabilities": (),
            },
            "ioc time in force requires current_phase",
        ),
        (
            {
                "fill_eligibility": FillEligibility.NEXT_PHASE,
                "time_in_force": TimeInForce.FOK,
                "capabilities": (),
            },
            "fok time in force requires current_phase",
        ),
        (
            {
                "effective_session": date(2026, 8, 11),
                "time_in_force": TimeInForce.DAY,
            },
            "cross-session fills require gtc or the matching auction time in force",
        ),
        (
            {
                "effective_session": date(2026, 8, 11),
                "order_type": OrderType.MOC,
                "fill_eligibility": FillEligibility.CLOSE_AUCTION,
                "time_in_force": TimeInForce.DAY,
                "capabilities": (ExecutionCapability.CLOSE_AUCTION,),
            },
            "cross-session fills require gtc or the matching auction time in force",
        ),
    ],
)
def test_child_rejects_contradictory_execution_fields(
    overrides: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        child(**overrides)


@pytest.mark.parametrize("time_in_force", [TimeInForce.IOC, TimeInForce.FOK])
def test_evolving_market_events_support_immediate_time_in_force(
    time_in_force: TimeInForce,
) -> None:
    order = child(
        eligibility_phase=LifecyclePhase.MARKET_EVENT,
        fill_eligibility=FillEligibility.CURRENT_PHASE,
        time_in_force=time_in_force,
        capabilities=(),
    )

    assert order.time_in_force is time_in_force


def test_completed_intrabar_data_cannot_drive_immediate_fill() -> None:
    with pytest.raises(ValueError, match="current_high, current_low"):
        child(
            eligibility_phase=LifecyclePhase.INTRABAR,
            fill_eligibility=FillEligibility.CURRENT_PHASE,
            time_in_force=TimeInForce.IOC,
            capabilities=(),
        )


@pytest.mark.parametrize(
    ("order_type", "parameters", "capabilities", "irrelevant"),
    [
        (OrderType.MARKET, OrderParameters(stop_price=99), (), "stop_price"),
        (
            OrderType.LIMIT,
            OrderParameters(limit_price=100, trail_percent=0.5),
            (ExecutionCapability.LIMIT,),
            "trail_percent",
        ),
    ],
)
def test_child_rejects_irrelevant_order_parameters(
    order_type: OrderType,
    parameters: OrderParameters,
    capabilities: tuple[ExecutionCapability, ...],
    irrelevant: str,
) -> None:
    with pytest.raises(ValueError, match=irrelevant):
        child(
            order_type=order_type,
            parameters=parameters,
            eligibility_phase=LifecyclePhase.INTRABAR,
            fill_eligibility=FillEligibility.NEXT_PHASE,
            time_in_force=TimeInForce.DAY,
            capabilities=capabilities,
        )


@pytest.mark.parametrize(
    ("parameters", "error", "message"),
    [
        ({"limit_price": math.inf}, ValueError, "finite"),
        ({"stop_price": math.nan}, ValueError, "finite"),
        ({"trail_amount": 0}, ValueError, "positive"),
        ({"trail_amount": math.inf}, ValueError, "finite"),
        ({"trail_percent": cast("Any", True)}, TypeError, "number"),
        ({"trail_percent": 1.01}, ValueError, "at most 1"),
    ],
)
def test_order_parameters_reject_invalid_values(
    parameters: dict[str, Any], error: type[Exception], message: str
) -> None:
    with pytest.raises(error, match=message):
        OrderParameters(**parameters)


def test_order_parameters_support_nonpositive_instrument_prices() -> None:
    parameters = OrderParameters(limit_price=-10, stop_price=0)

    assert parameters.limit_price == -10
    assert parameters.stop_price == 0


def test_contract_numerics_are_canonical_floats() -> None:
    assert isinstance(AssetTarget("SPY", TargetMeasure.QUANTITY, 1).value, float)
    assert isinstance(target(cash_buffer=0).cash_buffer, float)
    assert isinstance(child(quantity=10).quantity, float)
    assert isinstance(execution_policy(fee_bps=1).fee_bps, float)
    assert isinstance(rule_state(entry_price=100).entry_price, float)


def test_partial_fill_remainder_is_validated() -> None:
    order = child(quantity=10)
    assert order.remaining_after_fill(4) == 6
    assert order.remaining_after_fill(10) == 0
    for invalid in (-1, 11):
        with pytest.raises(ValueError, match="between zero"):
            order.remaining_after_fill(invalid)
    with pytest.raises(TypeError, match="number"):
        order.remaining_after_fill(cast("Any", True))


def test_child_mapping_rejects_non_mapping_parameters() -> None:
    record = child().to_dict()
    record["parameters"] = []
    with pytest.raises(TypeError, match="parameters"):
        CanonicalChildOrderIntent.from_mapping(record)


def test_execution_policy_round_trip_and_records_all_assumptions() -> None:
    original = execution_policy()

    assert ExecutionPolicy.from_mapping(original.to_dict()) == original
    assert original.to_dict()["bar_path"] == "reject_ambiguous"


@pytest.mark.parametrize(
    ("overrides", "error", "message"),
    [
        ({"policy_id": ""}, ValueError, "policy_id"),
        ({"fee_bps": -1}, ValueError, "non-negative"),
        ({"slippage_bps": math.inf}, ValueError, "finite"),
        ({"spread_bps": cast("Any", True)}, TypeError, "number"),
        ({"liquidity_fraction": 0}, ValueError, r"\(0, 1\]"),
        ({"liquidity_fraction": 1.1}, ValueError, r"\(0, 1\]"),
        ({"market_fill_phase": LifecyclePhase.RUN_START}, ValueError, "market fills"),
        ({"market_fill_phase": LifecyclePhase.RUN_END}, ValueError, "market fills"),
        ({"market_fill_phase": LifecyclePhase.CAUSAL_INITIALIZATION}, ValueError, "market fills"),
        ({"market_fill_phase": cast("Any", "close")}, ValueError, "market fills"),
        (
            {"opening_auction": ExecutionBehavior.DISABLED},
            ValueError,
            "requires opening_auction",
        ),
        ({"allow_partial_fills": cast("Any", 1)}, TypeError, "must be a bool"),
        ({"supported_sessions": ()}, ValueError, "must not be empty"),
        (
            {"supported_sessions": (SessionPolicy.REGULAR, SessionPolicy.REGULAR)},
            ValueError,
            "unique",
        ),
        (
            {"supported_sessions": cast("Any", "regular")},
            TypeError,
            "supported_sessions",
        ),
        (
            {"supported_sessions": cast("Any", 1)},
            TypeError,
            "supported_sessions",
        ),
        (
            {"supported_sessions": (SessionPolicy.ANY, SessionPolicy.EXTENDED)},
            ValueError,
            "cannot be combined",
        ),
        ({"lifecycle_version": cast("Any", "2")}, ValueError, "version"),
    ],
)
def test_execution_policy_validation(
    overrides: dict[str, Any], error: type[Exception], message: str
) -> None:
    with pytest.raises(error, match=message):
        execution_policy(**overrides)


def test_execution_policy_rejects_unknown_recorded_policy() -> None:
    record = execution_policy().to_dict()
    record["bar_path"] = "guess"
    with pytest.raises(ValueError, match="guess"):
        ExecutionPolicy.from_mapping(record)


def test_child_must_be_supported_by_execution_policy() -> None:
    limit_child = child(
        order_type=OrderType.LIMIT,
        parameters=OrderParameters(limit_price=100),
        capabilities=(ExecutionCapability.LIMIT, ExecutionCapability.OPENING_AUCTION),
    )
    partial_child = child(
        capabilities=(ExecutionCapability.OPENING_AUCTION, ExecutionCapability.PARTIAL_FILL)
    )

    validate_child_against_policy(execution_policy(), limit_child)
    mismatched_policy = execution_policy()
    object.__setattr__(mismatched_policy, "lifecycle_version", cast("Any", "other"))
    with pytest.raises(ValueError, match="lifecycle version"):
        validate_child_against_policy(mismatched_policy, limit_child)
    with pytest.raises(ValueError, match="limit"):
        validate_child_against_policy(
            execution_policy(limit=ExecutionBehavior.DISABLED), limit_child
        )
    close_auction_child = child(
        order_type=OrderType.LIMIT,
        parameters=OrderParameters(limit_price=100),
        eligibility_phase=LifecyclePhase.INTRABAR,
        fill_eligibility=FillEligibility.CLOSE_AUCTION,
        time_in_force=TimeInForce.CLS,
        capabilities=(ExecutionCapability.LIMIT, ExecutionCapability.CLOSE_AUCTION),
    )
    with pytest.raises(ValueError, match="close_auction"):
        validate_child_against_policy(
            execution_policy(close_auction=ExecutionBehavior.DISABLED),
            close_auction_child,
        )
    with pytest.raises(ValueError, match="partial fills"):
        validate_child_against_policy(execution_policy(allow_partial_fills=False), partial_child)
    contingent_child = child(
        eligibility_phase=LifecyclePhase.INTRABAR,
        fill_eligibility=FillEligibility.NEXT_PHASE,
        time_in_force=TimeInForce.DAY,
        capabilities=(ExecutionCapability.CONTINGENT,),
    )
    with pytest.raises(ValueError, match="contingent"):
        validate_child_against_policy(execution_policy(), contingent_child)
    extra_capability_child = child(
        capabilities=(
            ExecutionCapability.OPENING_AUCTION,
            ExecutionCapability.TRAILING_STOP,
        )
    )
    with pytest.raises(ValueError, match="trailing"):
        validate_child_against_policy(
            execution_policy(trailing=ExecutionBehavior.DISABLED),
            extra_capability_child,
        )
    extended_child = child(session_policy=SessionPolicy.EXTENDED)
    with pytest.raises(ValueError, match="session extended"):
        validate_child_against_policy(execution_policy(), extended_child)
    validate_child_against_policy(
        execution_policy(supported_sessions=(SessionPolicy.REGULAR, SessionPolicy.EXTENDED)),
        extended_child,
    )
    any_session_child = child(session_policy=SessionPolicy.ANY)
    with pytest.raises(ValueError, match="session any"):
        validate_child_against_policy(execution_policy(), any_session_child)
    validate_child_against_policy(
        execution_policy(supported_sessions=(SessionPolicy.REGULAR, SessionPolicy.EXTENDED)),
        any_session_child,
    )


def test_market_child_fill_phase_must_match_execution_policy() -> None:
    current_phase_child = child(
        eligibility_phase=LifecyclePhase.MARKET_EVENT,
        fill_eligibility=FillEligibility.CURRENT_PHASE,
        time_in_force=TimeInForce.IOC,
        capabilities=(),
    )
    later_rank_child = child(
        eligibility_phase=LifecyclePhase.OPENING_AUCTION,
        fill_eligibility=FillEligibility.NEXT_PHASE,
        time_in_force=TimeInForce.DAY,
        capabilities=(),
    )

    validate_child_against_policy(
        execution_policy(market_fill_phase=LifecyclePhase.MARKET_EVENT), current_phase_child
    )
    validate_child_against_policy(
        execution_policy(market_fill_phase=LifecyclePhase.MARKET_EVENT),
        later_rank_child,
    )
    with pytest.raises(ValueError, match="market_event.*opening_auction"):
        validate_child_against_policy(execution_policy(), current_phase_child)
    with pytest.raises(ValueError, match="must use opening_auction eligibility"):
        child(
            eligibility_phase=LifecyclePhase.PRE_OPEN,
            fill_eligibility=FillEligibility.NEXT_PHASE,
            time_in_force=TimeInForce.DAY,
            capabilities=(),
        )
    current_phase_limit = child(
        order_type=OrderType.LIMIT,
        parameters=OrderParameters(limit_price=100),
        eligibility_phase=LifecyclePhase.MARKET_EVENT,
        fill_eligibility=FillEligibility.CURRENT_PHASE,
        time_in_force=TimeInForce.IOC,
        capabilities=(ExecutionCapability.LIMIT,),
    )
    with pytest.raises(ValueError, match="market_event.*opening_auction"):
        validate_child_against_policy(execution_policy(), current_phase_limit)
    with pytest.raises(ValueError, match="no later fill phase"):
        child(
            eligibility_phase=LifecyclePhase.CLOSE,
            fill_eligibility=FillEligibility.NEXT_PHASE,
            time_in_force=TimeInForce.DAY,
            capabilities=(),
        )

    for eligibility_phase in (LifecyclePhase.INTRABAR, LifecyclePhase.MARKET_EVENT):
        next_event_order = child(
            eligibility_phase=eligibility_phase,
            fill_eligibility=FillEligibility.NEXT_PHASE,
            time_in_force=TimeInForce.DAY,
            capabilities=(),
        )
        validate_child_against_policy(
            execution_policy(market_fill_phase=eligibility_phase), next_event_order
        )

    for eligibility_phase in (LifecyclePhase.INTRABAR, LifecyclePhase.CLOSE):
        with pytest.raises(ValueError, match="opening_auction or close_auction"):
            child(
                decision_session=date(2026, 8, 10),
                effective_session=date(2026, 8, 11),
                eligibility_phase=eligibility_phase,
                fill_eligibility=FillEligibility.NEXT_PHASE,
                time_in_force=TimeInForce.DAY,
                capabilities=(),
            )


def test_close_decisions_support_next_session_auctions() -> None:
    next_open = child(
        decision_session=date(2026, 8, 10),
        effective_session=date(2026, 8, 11),
        eligibility_phase=LifecyclePhase.CLOSE,
        fill_eligibility=FillEligibility.OPENING_AUCTION,
        time_in_force=TimeInForce.OPG,
        capabilities=(ExecutionCapability.OPENING_AUCTION,),
    )
    next_close = child(
        decision_session=date(2026, 8, 10),
        effective_session=date(2026, 8, 11),
        eligibility_phase=LifecyclePhase.CLOSE,
        order_type=OrderType.MOC,
        fill_eligibility=FillEligibility.CLOSE_AUCTION,
        time_in_force=TimeInForce.CLS,
        capabilities=(ExecutionCapability.CLOSE_AUCTION,),
    )

    assert next_open.effective_session == date(2026, 8, 11)
    assert next_close.effective_session == date(2026, 8, 11)


def test_position_rule_definition_and_policy_round_trip() -> None:
    stop = PositionRuleDefinition(
        "stop",
        PositionRuleType.STOP_LOSS,
        parameters=(("pct", 0.05),),
    )
    profit = PositionRuleDefinition(
        "profit",
        PositionRuleType.TAKE_PROFIT,
        parameters=(("pct", 0.1),),
    )
    root = PositionRuleDefinition(
        "root",
        PositionRuleType.COMPOSITE,
        children=("stop", "profit"),
        composition=RuleComposition.FIRST_TRIGGERED,
    )
    original = PositionRulePolicy(
        "rules-1",
        "root",
        (root, stop, profit),
        EvaluationMode.CLIENT,
    )

    assert PositionRulePolicy.from_mapping(original.to_dict()) == original
    assert PositionRuleDefinition.from_mapping(stop.to_dict()) == stop

    reordered_scaled = position_rule(
        "scale",
        PositionRuleType.SCALED_EXIT,
        scaled_targets=(ScaledExitTarget(0.1, 0.5), ScaledExitTarget(0.05, 0.25)),
    )
    assert tuple(target.return_threshold for target in reordered_scaled.scaled_targets) == (
        0.05,
        0.1,
    )
    reordered_policy = PositionRulePolicy(
        "rules-1", "root", tuple(reversed(original.rules)), EvaluationMode.CLIENT
    )
    assert reordered_policy == original


def test_scaled_exit_targets_are_typed_canonical_and_round_trip() -> None:
    original = position_rule(
        "scale",
        PositionRuleType.SCALED_EXIT,
        scaled_targets=(ScaledExitTarget(0.1, 0.5), ScaledExitTarget(0.05, 0.25)),
    )

    assert original.scaled_targets == (
        ScaledExitTarget(0.05, 0.25),
        ScaledExitTarget(0.1, 0.5),
    )
    assert PositionRuleDefinition.from_mapping(original.to_dict()) == original
    assert (
        ScaledExitTarget.from_mapping(original.scaled_targets[0].to_dict())
        == (original.scaled_targets[0])
    )


@pytest.mark.parametrize(
    ("values", "error", "message"),
    [
        ((0, 0.5), ValueError, "return_threshold"),
        ((0.05, 0), ValueError, "exit_fraction"),
        ((0.05, 1.1), ValueError, "exit_fraction"),
        ((cast("Any", True), 0.5), TypeError, "return_threshold"),
    ],
)
def test_scaled_exit_target_validation(
    values: tuple[Any, Any], error: type[Exception], message: str
) -> None:
    with pytest.raises(error, match=message):
        ScaledExitTarget(*values)


def test_scaled_exit_target_mapping_reports_missing_fields() -> None:
    with pytest.raises(ValueError, match="exit_fraction"):
        ScaledExitTarget.from_mapping({"return_threshold": 0.05})


def test_intent_contract_records_encode_as_json_and_restore() -> None:
    rule = position_rule("root", PositionRuleType.STOP_LOSS)
    rule_policy = PositionRulePolicy("rules-1", "root", (rule,), EvaluationMode.CLIENT)
    contracts = (
        (target(), CanonicalTargetIntent.from_mapping),
        (child(), CanonicalChildOrderIntent.from_mapping),
        (execution_policy(), ExecutionPolicy.from_mapping),
        (rule_policy, PositionRulePolicy.from_mapping),
        (rule_state(), PositionRuleState.from_mapping),
    )

    for original, restore in contracts:
        decoded = json.loads(json.dumps(original.to_dict()))
        assert decoded == original.to_dict()
        assert restore(decoded) == original


@pytest.mark.parametrize(
    ("restore", "record", "field"),
    [
        (
            AssetTarget.from_mapping,
            AssetTarget("SPY", TargetMeasure.WEIGHT, 0.5).to_dict(),
            "asset",
        ),
        (CanonicalTargetIntent.from_mapping, target().to_dict(), "intent_id"),
        (CanonicalChildOrderIntent.from_mapping, child().to_dict(), "child_intent_id"),
        (ExecutionPolicy.from_mapping, execution_policy().to_dict(), "policy_id"),
        (
            PositionRuleDefinition.from_mapping,
            position_rule("stop", PositionRuleType.STOP_LOSS).to_dict(),
            "rule_id",
        ),
        (
            PositionRulePolicy.from_mapping,
            PositionRulePolicy(
                "rules-1",
                "stop",
                (position_rule("stop", PositionRuleType.STOP_LOSS),),
                EvaluationMode.CLIENT,
            ).to_dict(),
            "policy_id",
        ),
        (PositionRuleState.from_mapping, rule_state().to_dict(), "rule_id"),
    ],
)
def test_intent_mapping_missing_required_fields_are_contract_errors(
    restore: Any, record: dict[str, Any], field: str
) -> None:
    malformed = dict(record)
    malformed.pop(field)

    with pytest.raises(ValueError, match=f"missing required fields: {field}"):
        restore(malformed)


@pytest.mark.parametrize(
    ("restore", "field", "malformed"),
    [
        (CanonicalChildOrderIntent.from_mapping, "capabilities", "limit"),
        (CanonicalChildOrderIntent.from_mapping, "capabilities", 1),
        (ExecutionPolicy.from_mapping, "supported_sessions", "regular"),
        (ExecutionPolicy.from_mapping, "supported_sessions", 1),
    ],
)
def test_intent_mapping_rejects_malformed_nested_sequences(
    restore: Any, field: str, malformed: object
) -> None:
    record = child().to_dict() if field == "capabilities" else execution_policy().to_dict()
    record[field] = malformed

    with pytest.raises(TypeError, match=field):
        restore(record)


def test_rule_contracts_materialize_mutable_collections() -> None:
    leaf = PositionRuleDefinition(
        "leaf",
        cast("Any", "stop_loss"),
        parameters=cast("Any", [["pct", 0.05]]),
        children=cast("Any", []),
    )
    policy = PositionRulePolicy(
        "rules-1",
        "leaf",
        cast("Any", [leaf]),
        cast("Any", "client"),
    )

    assert leaf.parameters == (("pct", 0.05),)
    assert leaf.children == ()
    assert policy.rules == (leaf,)
    assert PositionRulePolicy.from_mapping(policy.to_dict()) == policy


@pytest.mark.parametrize(
    ("rules", "message"),
    [("root", "sequence"), ({"root": {}}, "sequence"), (["root"], "each rule")],
)
def test_position_rule_policy_mapping_rejects_malformed_rules(rules: object, message: str) -> None:
    record = PositionRulePolicy(
        "rules-1",
        "root",
        (position_rule("root", PositionRuleType.STOP_LOSS),),
        EvaluationMode.CLIENT,
    ).to_dict()
    record["rules"] = rules

    with pytest.raises(TypeError, match=message):
        PositionRulePolicy.from_mapping(record)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("parameters", "pct", "parameters must be a sequence"),
        ("parameters", ["pct"], "each parameter must be a mapping"),
        ("children", "root", "children must be a sequence"),
        ("children", 1, "children must be a sequence"),
    ],
)
def test_position_rule_definition_mapping_rejects_malformed_collections(
    field: str, value: object, message: str
) -> None:
    record = position_rule("root", PositionRuleType.STOP_LOSS).to_dict()
    record[field] = value

    with pytest.raises(TypeError, match=message):
        PositionRuleDefinition.from_mapping(record)


def test_position_rule_definition_mapping_requires_parameter_fields() -> None:
    record = position_rule("root", PositionRuleType.STOP_LOSS).to_dict()
    record["parameters"] = [{"name": "pct"}]

    with pytest.raises(ValueError, match="contain name and value"):
        PositionRuleDefinition.from_mapping(record)


@pytest.mark.parametrize("malformed", ["targets", 1])
def test_position_rule_definition_mapping_rejects_malformed_scaled_targets(
    malformed: object,
) -> None:
    record = position_rule("scale", PositionRuleType.SCALED_EXIT).to_dict()
    record["scaled_targets"] = malformed

    with pytest.raises(TypeError, match="scaled_targets must be a sequence"):
        PositionRuleDefinition.from_mapping(record)

    record["scaled_targets"] = [malformed]
    with pytest.raises(TypeError, match="each scaled target must be a mapping"):
        PositionRuleDefinition.from_mapping(record)


@pytest.mark.parametrize(
    ("factory", "message"),
    [
        (
            lambda: PositionRuleDefinition(
                "", PositionRuleType.STOP_LOSS, parameters=(("pct", 0.05),)
            ),
            "rule_id",
        ),
        (
            lambda: PositionRuleDefinition(
                "rule", PositionRuleType.STOP_LOSS, parameters=cast("Any", 1)
            ),
            "iterable",
        ),
        (
            lambda: PositionRuleDefinition(
                "rule", PositionRuleType.STOP_LOSS, children=cast("Any", 1)
            ),
            "children must be an iterable",
        ),
        (
            lambda: PositionRuleDefinition(
                "rule", PositionRuleType.STOP_LOSS, parameters=(("pct", 1), ("pct", 2))
            ),
            "names",
        ),
        (
            lambda: PositionRuleDefinition(
                "rule", PositionRuleType.STOP_LOSS, parameters=(("", 1),)
            ),
            "parameter name",
        ),
        (
            lambda: PositionRuleDefinition(
                "rule", PositionRuleType.STOP_LOSS, parameters=((cast("Any", 1), 1),)
            ),
            "parameter name",
        ),
        (
            lambda: PositionRuleDefinition(
                "rule", PositionRuleType.STOP_LOSS, parameters=(("pct", math.inf),)
            ),
            "finite",
        ),
        (
            lambda: PositionRuleDefinition(
                "rule", PositionRuleType.STOP_LOSS, parameters=cast("Any", (("pct",),))
            ),
            "two-item",
        ),
        (
            lambda: PositionRuleDefinition("rule", PositionRuleType.COMPOSITE, children=("a",)),
            "composite rules require",
        ),
        (
            lambda: PositionRuleDefinition(
                "rule", PositionRuleType.COMPOSITE, composition=RuleComposition.ALL
            ),
            "composite rules require",
        ),
        (
            lambda: PositionRuleDefinition(
                "rule",
                PositionRuleType.STOP_LOSS,
                parameters=(("pct", 0.05),),
                children=("a",),
                composition=RuleComposition.ALL,
            ),
            "leaf rules forbid",
        ),
        (
            lambda: PositionRuleDefinition(
                "rule",
                PositionRuleType.COMPOSITE,
                children=("a", "a"),
                composition=RuleComposition.ALL,
            ),
            "unique",
        ),
        (
            lambda: PositionRuleDefinition(
                "rule",
                PositionRuleType.COMPOSITE,
                children=cast("Any", "ab"),
                composition=RuleComposition.ALL,
            ),
            "children must be an iterable",
        ),
        (
            lambda: PositionRuleDefinition(
                "rule", PositionRuleType.STOP_LOSS, parameters=cast("Any", "ab")
            ),
            "parameters must be an iterable",
        ),
        (
            lambda: PositionRuleDefinition("rule", PositionRuleType.STOP_LOSS),
            "parameters must be exactly: pct",
        ),
        (
            lambda: PositionRuleDefinition(
                "rule",
                PositionRuleType.COMPOSITE,
                parameters=(("pct", 0.05),),
                children=("leaf",),
                composition=RuleComposition.ALL,
            ),
            "parameters must be exactly: none",
        ),
        (
            lambda: position_rule("rule", PositionRuleType.STOP_LOSS, parameters=(("pct", 0),)),
            r"pct rule parameter must be in \(0, 1\]",
        ),
        (
            lambda: position_rule("rule", PositionRuleType.STOP_LOSS, parameters=(("pct", 5),)),
            r"pct rule parameter must be in \(0, 1\]",
        ),
        (
            lambda: position_rule(
                "rule", PositionRuleType.TIME_EXIT, parameters=(("max_bars", 0),)
            ),
            "max_bars.*positive integer",
        ),
        (
            lambda: position_rule(
                "rule", PositionRuleType.TIME_EXIT, parameters=(("max_bars", 1.5),)
            ),
            "max_bars.*positive integer",
        ),
        (
            lambda: position_rule("rule", PositionRuleType.SCALED_EXIT, scaled_targets=()),
            "requires scaled_targets",
        ),
        (
            lambda: position_rule(
                "rule",
                PositionRuleType.STOP_LOSS,
                scaled_targets=(ScaledExitTarget(0.05, 0.25),),
            ),
            "only valid for scaled_exit",
        ),
        (
            lambda: position_rule(
                "rule",
                PositionRuleType.SCALED_EXIT,
                scaled_targets=(ScaledExitTarget(0.05, 0.25),) * 2,
            ),
            "thresholds must be unique",
        ),
        (
            lambda: position_rule(
                "rule", PositionRuleType.SCALED_EXIT, scaled_targets=cast("Any", "targets")
            ),
            "scaled_targets must be an iterable",
        ),
        (
            lambda: position_rule(
                "rule", PositionRuleType.SCALED_EXIT, scaled_targets=cast("Any", 1)
            ),
            "scaled_targets must be an iterable",
        ),
        (
            lambda: position_rule(
                "rule", PositionRuleType.SCALED_EXIT, scaled_targets=cast("Any", (object(),))
            ),
            "each scaled target",
        ),
    ],
)
def test_position_rule_definition_validation(factory: Any, message: str) -> None:
    with pytest.raises((TypeError, ValueError), match=message):
        factory()


def test_position_rule_policy_validation() -> None:
    rule = position_rule("root", PositionRuleType.STOP_LOSS)
    child_rule = position_rule("child", PositionRuleType.TAKE_PROFIT)
    for values, message in (
        ({"policy_id": ""}, "policy_id"),
        ({"root_rule_id": ""}, "root_rule_id"),
        ({"rules": (rule, rule)}, "unique"),
        ({"root_rule_id": "missing"}, "identify a rule"),
        (
            {
                "rules": (
                    PositionRuleDefinition(
                        "root",
                        PositionRuleType.COMPOSITE,
                        children=("missing",),
                        composition=RuleComposition.ALL,
                    ),
                    child_rule,
                )
            },
            "unknown",
        ),
        ({"lifecycle_version": cast("Any", "2")}, "version"),
    ):
        arguments: dict[str, Any] = {
            "policy_id": "rules-1",
            "root_rule_id": "root",
            "rules": (rule,),
            "evaluation_mode": EvaluationMode.CLIENT,
        }
        arguments.update(values)
        with pytest.raises(ValueError, match=message):
            PositionRulePolicy(**cast("Any", arguments))

    with pytest.raises(TypeError, match="rules must be an iterable"):
        PositionRulePolicy("rules-1", "root", cast("Any", "root"), EvaluationMode.CLIENT)
    with pytest.raises(TypeError, match="rules must be an iterable"):
        PositionRulePolicy("rules-1", "root", cast("Any", 1), EvaluationMode.CLIENT)
    with pytest.raises(TypeError, match="each rule"):
        PositionRulePolicy(
            "rules-1", "root", cast("Any", [{"rule_id": "root"}]), EvaluationMode.CLIENT
        )


def test_position_rule_policy_rejects_cycles_and_unreachable_rules() -> None:
    cyclic_root = PositionRuleDefinition(
        "root",
        PositionRuleType.COMPOSITE,
        children=("child",),
        composition=RuleComposition.ALL,
    )
    cyclic_child = PositionRuleDefinition(
        "child",
        PositionRuleType.COMPOSITE,
        children=("root",),
        composition=RuleComposition.ALL,
    )
    with pytest.raises(ValueError, match="cycle"):
        PositionRulePolicy("rules-1", "root", (cyclic_root, cyclic_child), EvaluationMode.CLIENT)

    root = position_rule("root", PositionRuleType.STOP_LOSS)
    unreachable = position_rule("unreachable", PositionRuleType.TAKE_PROFIT)
    with pytest.raises(ValueError, match="unreachable"):
        PositionRulePolicy("rules-1", "root", (root, unreachable), EvaluationMode.CLIENT)


def test_position_rule_policy_accepts_shared_acyclic_children() -> None:
    leaf = position_rule("leaf", PositionRuleType.STOP_LOSS)
    left = PositionRuleDefinition(
        "left",
        PositionRuleType.COMPOSITE,
        children=("leaf",),
        composition=RuleComposition.ALL,
    )
    right = PositionRuleDefinition(
        "right",
        PositionRuleType.COMPOSITE,
        children=("leaf",),
        composition=RuleComposition.ALL,
    )
    root = PositionRuleDefinition(
        "root",
        PositionRuleType.COMPOSITE,
        children=("left", "right"),
        composition=RuleComposition.ALL,
    )

    policy = PositionRulePolicy("rules-1", "root", (root, left, right, leaf), EvaluationMode.CLIENT)

    assert policy.root_rule_id == "root"

    dependency = PositionRuleDefinition(
        "dependency",
        PositionRuleType.COMPOSITE,
        children=("leaf",),
        composition=RuleComposition.ALL,
    )
    duplicate_path_root = PositionRuleDefinition(
        "duplicate-path-root",
        PositionRuleType.COMPOSITE,
        children=("dependency", "leaf"),
        composition=RuleComposition.ALL,
    )
    duplicate_path_policy = PositionRulePolicy(
        "rules-2",
        "duplicate-path-root",
        (duplicate_path_root, dependency, leaf),
        EvaluationMode.CLIENT,
    )
    assert duplicate_path_policy.root_rule_id == "duplicate-path-root"


def test_position_rule_policy_accepts_deep_acyclic_graph() -> None:
    rules = [position_rule("leaf", PositionRuleType.STOP_LOSS)]
    child_id = "leaf"
    for index in range(1_200):
        rule_id = f"node-{index}"
        rules.append(
            PositionRuleDefinition(
                rule_id,
                PositionRuleType.COMPOSITE,
                children=(child_id,),
                composition=RuleComposition.ALL,
            )
        )
        child_id = rule_id

    policy = PositionRulePolicy("rules-1", child_id, tuple(reversed(rules)), EvaluationMode.CLIENT)

    assert len(policy.rules) == 1_201


def test_position_rule_state_round_trip_for_hold_adjustment_and_exit() -> None:
    hold = rule_state()
    adjustment = rule_state(
        action=PositionActionType.ADJUST_STOP,
        adjusted_stop_price=102,
    )
    exit_state = rule_state(
        activation=RuleActivation.TRIGGERED,
        remaining_exit_quantity=4,
        action=PositionActionType.EXIT_PARTIAL,
        exit_reason=ExitReason.STOP_LOSS,
        action_quantity=2,
    )
    complete = rule_state(
        activation=RuleActivation.COMPLETE,
        remaining_exit_quantity=0,
        action=PositionActionType.EXIT_FULL,
        exit_reason=ExitReason.STOP_LOSS,
    )
    partially_triggered_hold = rule_state(
        activation=RuleActivation.TRIGGERED,
        remaining_exit_quantity=4,
        action=PositionActionType.HOLD,
        exit_reason=ExitReason.STOP_LOSS,
    )

    assert PositionRuleState.from_mapping(hold.to_dict()) == hold
    assert PositionRuleState.from_mapping(adjustment.to_dict()) == adjustment
    assert PositionRuleState.from_mapping(exit_state.to_dict()) == exit_state
    assert PositionRuleState.from_mapping(complete.to_dict()) == complete
    assert (
        PositionRuleState.from_mapping(partially_triggered_hold.to_dict())
        == partially_triggered_hold
    )


def test_fractional_position_rule_quantities_allow_floating_point_roundoff() -> None:
    state = rule_state(
        entry_quantity=0.3,
        activation=RuleActivation.TRIGGERED,
        remaining_exit_quantity=0.2,
        action=PositionActionType.EXIT_PARTIAL,
        action_quantity=0.1,
        exit_reason=ExitReason.STOP_LOSS,
    )

    assert state.action_quantity == 0.1


def test_position_rule_state_and_target_must_match_policy() -> None:
    stop = position_rule("stop", PositionRuleType.STOP_LOSS)
    policy = PositionRulePolicy("rules-1", "stop", (stop,), EvaluationMode.CLIENT)
    state = rule_state()
    target_with_policy = target(position_rule_policy_id="rules-1")
    target_with_asset_policy = target(
        targets=(
            AssetTarget(
                "SPY",
                TargetMeasure.WEIGHT,
                0.5,
                position_rule_policy_id="rules-1",
            ),
        )
    )

    validate_state_against_policy(policy, state)
    validate_target_against_rule_policy(target_with_policy, policy)
    validate_target_against_rule_policy(target_with_asset_policy, policy)

    with pytest.raises(ValueError, match="policy_id"):
        validate_state_against_policy(replace(policy, policy_id="other"), state)
    with pytest.raises(ValueError, match="rule_id"):
        validate_state_against_policy(policy, replace(state, rule_id="missing"))
    with pytest.raises(ValueError, match="evaluation_mode"):
        validate_state_against_policy(
            replace(policy, evaluation_mode=EvaluationMode.BROKER_NATIVE), state
        )
    mismatched_policy = replace(policy)
    object.__setattr__(mismatched_policy, "lifecycle_version", cast("Any", "other"))
    with pytest.raises(ValueError, match="lifecycle version"):
        validate_state_against_policy(mismatched_policy, state)

    wrong_reason = rule_state(
        activation=RuleActivation.COMPLETE,
        remaining_exit_quantity=0,
        action=PositionActionType.EXIT_FULL,
        exit_reason=ExitReason.TAKE_PROFIT,
    )
    with pytest.raises(ValueError, match="incompatible.*stop_loss"):
        validate_state_against_policy(policy, wrong_reason)

    composite = PositionRuleDefinition(
        "root",
        PositionRuleType.COMPOSITE,
        children=("stop",),
        composition=RuleComposition.FIRST_TRIGGERED,
    )
    composite_policy = PositionRulePolicy(
        "rules-1", "root", (composite, stop), EvaluationMode.CLIENT
    )
    validate_state_against_policy(composite_policy, replace(wrong_reason, rule_id="root"))

    scaled = position_rule("scale", PositionRuleType.SCALED_EXIT)
    scaled_policy = PositionRulePolicy("rules-1", "scale", (scaled,), EvaluationMode.CLIENT)
    scaled_state = rule_state(
        rule_id="scale",
        activation=RuleActivation.TRIGGERED,
        remaining_exit_quantity=8,
        action=PositionActionType.EXIT_PARTIAL,
        action_quantity=2,
        exit_reason=ExitReason.SCALED_EXIT,
    )
    validate_state_against_policy(scaled_policy, scaled_state)
    with pytest.raises(ValueError, match="incompatible.*scaled_exit"):
        validate_state_against_policy(
            scaled_policy,
            replace(scaled_state, exit_reason=ExitReason.SIGNAL),
        )

    with pytest.raises(ValueError, match="position_rule_policy_id"):
        validate_target_against_rule_policy(target(), policy)
    with pytest.raises(ValueError, match="position_rule_policy_id"):
        validate_target_against_rule_policy(
            target_with_asset_policy,
            replace(policy, policy_id="unreferenced"),
        )
    future_policy = replace(policy, policy_id="rules-1")
    object.__setattr__(future_policy, "lifecycle_version", cast("Any", "other"))
    with pytest.raises(ValueError, match="lifecycle version"):
        validate_target_against_rule_policy(target_with_policy, future_policy)


def test_position_rule_policy_must_match_execution_behavior() -> None:
    trailing = position_rule("trail", PositionRuleType.TRAILING_STOP)
    client_rules = PositionRulePolicy("rules-1", "trail", (trailing,), EvaluationMode.CLIENT)

    validate_rule_policy_against_execution_policy(execution_policy(), client_rules)
    with pytest.raises(ValueError, match="disables trailing behavior"):
        validate_rule_policy_against_execution_policy(
            execution_policy(trailing=ExecutionBehavior.DISABLED), client_rules
        )

    native_rules = replace(client_rules, evaluation_mode=EvaluationMode.BROKER_NATIVE)
    with pytest.raises(ValueError, match="requires broker-native trailing"):
        validate_rule_policy_against_execution_policy(execution_policy(), native_rules)
    validate_rule_policy_against_execution_policy(
        execution_policy(trailing=ExecutionBehavior.BROKER_NATIVE), native_rules
    )

    timed = position_rule("time", PositionRuleType.TIME_EXIT)
    timed_rules = PositionRulePolicy("rules-2", "time", (timed,), EvaluationMode.CLIENT)
    validate_rule_policy_against_execution_policy(
        execution_policy(contingent=ExecutionBehavior.CLIENT), timed_rules
    )

    scaled = position_rule("scale", PositionRuleType.SCALED_EXIT)
    scaled_rules = PositionRulePolicy("rules-3", "scale", (scaled,), EvaluationMode.CLIENT)
    validate_rule_policy_against_execution_policy(
        execution_policy(
            allow_partial_fills=False,
            contingent=ExecutionBehavior.CLIENT,
        ),
        scaled_rules,
    )

    composite = PositionRuleDefinition(
        "root",
        PositionRuleType.COMPOSITE,
        children=("time",),
        composition=RuleComposition.ALL,
    )
    for native_contingent_rules in (
        replace(timed_rules, evaluation_mode=EvaluationMode.BROKER_NATIVE),
        replace(scaled_rules, evaluation_mode=EvaluationMode.BROKER_NATIVE),
        PositionRulePolicy(
            "rules-4",
            "root",
            (composite, timed),
            EvaluationMode.BROKER_NATIVE,
        ),
    ):
        with pytest.raises(ValueError, match="requires broker-native contingent"):
            validate_rule_policy_against_execution_policy(
                execution_policy(contingent=ExecutionBehavior.CLIENT),
                native_contingent_rules,
            )
        validate_rule_policy_against_execution_policy(
            execution_policy(contingent=ExecutionBehavior.BROKER_NATIVE),
            native_contingent_rules,
        )

    mismatched_execution = execution_policy()
    object.__setattr__(mismatched_execution, "lifecycle_version", cast("Any", "other"))
    with pytest.raises(ValueError, match="lifecycle versions"):
        validate_rule_policy_against_execution_policy(mismatched_execution, client_rules)


def test_position_rule_state_supports_negative_instrument_prices() -> None:
    original = rule_state(
        entry_price=-10,
        high_water_mark=-5,
        low_water_mark=-40,
        max_favorable_excursion=0.5,
        max_adverse_excursion=-3.0,
    )

    assert PositionRuleState.from_mapping(original.to_dict()) == original


def test_position_rule_state_mapping_accepts_omitted_nullable_action_payload() -> None:
    record = rule_state().to_dict()
    record.pop("action_quantity")
    record.pop("adjusted_stop_price")

    assert PositionRuleState.from_mapping(record) == rule_state()


def test_short_position_rule_state_uses_low_as_favorable_water_mark() -> None:
    original = rule_state(
        entry_side=OrderSide.SELL,
        max_favorable_excursion=0.05,
        max_adverse_excursion=-0.1,
    )

    assert PositionRuleState.from_mapping(original.to_dict()) == original


@pytest.mark.parametrize(
    ("overrides", "error", "message"),
    [
        ({"policy_id": ""}, ValueError, "policy_id"),
        ({"rule_id": ""}, ValueError, "rule_id"),
        ({"asset": ""}, ValueError, "asset"),
        ({"idempotency_key": ""}, ValueError, "idempotency_key"),
        ({"entry_time": datetime(2026, 8, 8)}, ValueError, "entry_time"),
        ({"entry_price": math.inf}, ValueError, "finite"),
        ({"entry_price": 0}, ValueError, "non-zero"),
        ({"entry_quantity": 0}, ValueError, "entry_quantity"),
        ({"remaining_exit_quantity": -1}, ValueError, "between zero"),
        ({"remaining_exit_quantity": 11}, ValueError, "between zero"),
        ({"remaining_exit_quantity": 0}, ValueError, "requires a complete"),
        (
            {
                "activation": RuleActivation.TRIGGERED,
                "action": PositionActionType.EXIT_PARTIAL,
                "exit_reason": ExitReason.STOP_LOSS,
            },
            ValueError,
            "requires action_quantity",
        ),
        (
            {
                "activation": RuleActivation.TRIGGERED,
                "action": PositionActionType.EXIT_PARTIAL,
                "exit_reason": ExitReason.STOP_LOSS,
                "action_quantity": 0,
            },
            ValueError,
            "action_quantity must be in",
        ),
        ({"action_quantity": 1}, ValueError, "only valid for exit_partial"),
        (
            {
                "activation": RuleActivation.TRIGGERED,
                "remaining_exit_quantity": 9,
                "action": PositionActionType.EXIT_PARTIAL,
                "exit_reason": ExitReason.STOP_LOSS,
                "action_quantity": 2,
            },
            ValueError,
            "exceed entry_quantity",
        ),
        (
            {
                "activation": RuleActivation.COMPLETE,
                "remaining_exit_quantity": 0,
                "action": PositionActionType.EXIT_PARTIAL,
                "exit_reason": ExitReason.STOP_LOSS,
                "action_quantity": 10,
            },
            ValueError,
            "must use exit_full",
        ),
        (
            {"action": PositionActionType.ADJUST_STOP},
            ValueError,
            "requires adjusted_stop_price",
        ),
        ({"adjusted_stop_price": 99}, ValueError, "only valid for adjust_stop"),
        ({"action_quantity": math.inf}, ValueError, "finite"),
        ({"adjusted_stop_price": cast("Any", True)}, TypeError, "number"),
        (
            {
                "activation": RuleActivation.TRIGGERED,
                "remaining_exit_quantity": 0,
                "action": PositionActionType.EXIT_FULL,
                "exit_reason": ExitReason.STOP_LOSS,
            },
            ValueError,
            "requires a complete",
        ),
        ({"low_water_mark": 111}, ValueError, "must not exceed"),
        ({"high_water_mark": 99}, ValueError, "entry_price must be between"),
        ({"low_water_mark": 101}, ValueError, "entry_price must be between"),
        ({"max_favorable_excursion": -0.01}, ValueError, "non-negative fractional"),
        ({"max_adverse_excursion": 0.01}, ValueError, "non-positive fractional"),
        ({"max_favorable_excursion": 0.2}, ValueError, "inconsistent.*water marks"),
        ({"max_adverse_excursion": -0.1}, ValueError, "inconsistent.*water marks"),
        (
            {
                "activation": RuleActivation.INACTIVE,
                "action": PositionActionType.EXIT_FULL,
                "exit_reason": ExitReason.SIGNAL,
            },
            ValueError,
            "inactive.*hold",
        ),
        (
            {"activation": RuleActivation.TRIGGERED},
            ValueError,
            "require an exit reason",
        ),
        (
            {
                "activation": RuleActivation.ACTIVE,
                "action": PositionActionType.EXIT_FULL,
                "exit_reason": ExitReason.STOP_LOSS,
            },
            ValueError,
            "triggered or complete",
        ),
        (
            {
                "activation": RuleActivation.TRIGGERED,
                "action": PositionActionType.EXIT_FULL,
                "exit_reason": ExitReason.STOP_LOSS,
            },
            ValueError,
            "exit_full action requires a complete rule",
        ),
        (
            {
                "activation": RuleActivation.COMPLETE,
                "action": PositionActionType.EXIT_FULL,
                "exit_reason": ExitReason.SIGNAL,
            },
            ValueError,
            "zero remaining",
        ),
        ({"lifecycle_version": cast("Any", "2")}, ValueError, "version"),
        ({"exit_reason": ExitReason.SIGNAL}, ValueError, "untriggered hold"),
        (
            {
                "action": PositionActionType.ADJUST_STOP,
                "exit_reason": ExitReason.STOP_LOSS,
                "adjusted_stop_price": 99,
            },
            ValueError,
            "adjust_stop action",
        ),
    ],
)
def test_position_rule_state_validation(
    overrides: dict[str, Any], error: type[Exception], message: str
) -> None:
    with pytest.raises(error, match=message):
        rule_state(**overrides)


def test_intent_comparison_identifies_only_canonical_differences() -> None:
    first_target = target()
    first_child = child()

    assert compare_target_intents(first_target, first_target).equivalent
    target_difference = compare_target_intents(first_target, replace(first_target, cash_buffer=0.1))
    child_difference = compare_child_intents(first_child, replace(first_child, quantity=11))
    assert target_difference.differences == ("cash_buffer",)
    assert not target_difference.equivalent
    assert child_difference.differences == ("quantity",)
    assert not child_difference.equivalent
    assert compare_child_intents(first_child, first_child).equivalent
    assert compare_target_intents(
        first_target, replace(first_target, intent_id="other")
    ).differences == ("intent_id",)


def test_direct_construction_normalizes_string_enum_values() -> None:
    direct_target = target(
        effective_phase=cast("Any", "pre_open"),
        measure=cast("Any", "weight"),
        rounding=cast("Any", "toward_zero"),
        residual=cast("Any", "keep_cash"),
        reason=cast("Any", "rebalance"),
        targets=(AssetTarget("SPY", cast("Any", "weight"), 0.5),),
    )
    direct_child = child(
        side=cast("Any", "buy"),
        order_type=cast("Any", "market"),
        eligibility_phase=cast("Any", "pre_open"),
        fill_eligibility=cast("Any", "opening_auction"),
        time_in_force=cast("Any", "opg"),
        session_policy=cast("Any", "regular"),
        capabilities=cast("Any", ("opening_auction",)),
        reason=cast("Any", "rebalance"),
    )
    direct_policy = execution_policy(
        market_fill_phase=cast("Any", "opening_auction"),
        opening_auction=cast("Any", "broker_native"),
        close_auction=cast("Any", "broker_native"),
        limit=cast("Any", "broker_native"),
        stop=cast("Any", "client"),
        stop_limit=cast("Any", "client"),
        trailing=cast("Any", "client"),
        contingent=cast("Any", "disabled"),
        bar_path=cast("Any", "reject_ambiguous"),
    )
    direct_state = rule_state(
        activation=cast("Any", "active"),
        action=cast("Any", "hold"),
        exit_reason=cast("Any", "none"),
        evaluation_mode=cast("Any", "client"),
    )

    assert CanonicalTargetIntent.from_mapping(direct_target.to_dict()) == direct_target
    assert CanonicalChildOrderIntent.from_mapping(direct_child.to_dict()) == direct_child
    assert ExecutionPolicy.from_mapping(direct_policy.to_dict()) == direct_policy
    assert PositionRuleState.from_mapping(direct_state.to_dict()) == direct_state


def test_contract_identifiers_are_whitespace_canonicalized() -> None:
    direct_target = target(
        intent_id=" target-1 ",
        idempotency_key=" target-key ",
        position_rule_policy_id=" rules-1 ",
        targets=(AssetTarget(" SPY ", TargetMeasure.WEIGHT, 0.5),),
    )
    direct_child = child(
        child_intent_id=" child-1 ",
        target_intent_id=" target-1 ",
        idempotency_key=" child-key ",
        asset=" SPY ",
    )

    assert direct_target.intent_id == "target-1"
    assert direct_target.targets[0].asset == "SPY"
    assert direct_child.target_intent_id == direct_target.intent_id
    validate_child_lineage(direct_target, direct_child)


def test_child_lineage_validation() -> None:
    parent = target()
    valid = child()
    validate_child_lineage(parent, valid)

    for invalid, message in (
        (replace(valid, target_intent_id="other"), "target_intent_id"),
        (replace(valid, asset="QQQ"), "absent"),
    ):
        with pytest.raises(ValueError, match=message):
            validate_child_lineage(parent, invalid)

    mismatched_version = child()
    # V1 is the only constructible version, so mutate a frozen fixture to test the future guard.
    object.__setattr__(mismatched_version, "lifecycle_version", cast("Any", "other"))
    with pytest.raises(ValueError, match="lifecycle version"):
        validate_child_lineage(parent, mismatched_version)

    later_target = target(effective_phase=LifecyclePhase.CLOSE)
    with pytest.raises(ValueError, match="precedes"):
        validate_child_lineage(later_target, valid)

    mismatched_decision_session = replace(
        valid,
        decision_session=date(2026, 8, 11),
        effective_session=date(2026, 8, 11),
    )
    with pytest.raises(ValueError, match="decision session"):
        validate_child_lineage(parent, mismatched_decision_session)

    next_session_child = replace(
        valid,
        effective_session=date(2026, 8, 11),
        eligibility_phase=LifecyclePhase.CLOSE,
    )
    validate_child_lineage(later_target, next_session_child)

    impossible_next_session_child = replace(valid, effective_session=date(2026, 8, 11))
    with pytest.raises(ValueError, match="precedes"):
        validate_child_lineage(later_target, impossible_next_session_child)

    market_event_target = target(effective_phase=LifecyclePhase.MARKET_EVENT)
    close_child = child(
        order_type=OrderType.LIMIT,
        parameters=OrderParameters(limit_price=100),
        effective_session=date(2026, 8, 11),
        eligibility_phase=LifecyclePhase.CLOSE,
        fill_eligibility=FillEligibility.OPENING_AUCTION,
        time_in_force=TimeInForce.OPG,
        capabilities=(ExecutionCapability.LIMIT, ExecutionCapability.OPENING_AUCTION),
    )
    validate_child_lineage(market_event_target, close_child)

    close_target = target(effective_phase=LifecyclePhase.CLOSE)
    market_event_child = child(
        order_type=OrderType.LIMIT,
        parameters=OrderParameters(limit_price=100),
        eligibility_phase=LifecyclePhase.MARKET_EVENT,
        fill_eligibility=FillEligibility.NEXT_PHASE,
        time_in_force=TimeInForce.DAY,
        capabilities=(ExecutionCapability.LIMIT,),
    )
    with pytest.raises(ValueError, match="precedes"):
        validate_child_lineage(close_target, market_event_child)


def bound_payload() -> dict[str, Any]:
    return json.loads(FIXTURE_PATH.with_name("bound_target_v1.json").read_text())


def test_two_expiries_survive_replay_without_downgrade_to_a_symbol_only_target():
    raw = bound_payload()
    with pytest.raises(ValueError, match="missing required fields"):
        CanonicalTargetIntent.from_mapping(raw)
    bound = specs.BoundTargetIntent.from_mapping(raw)
    assert json.loads(json.dumps(bound.to_dict())) == raw
    assert [(b.asset, b.instrument_id, b.expiry, b.quantity_unit) for b in bound.bindings] == [
        ("MESU26", "catalog-71", date(2026, 9, 18), "contracts"),
        ("MESZ26", "catalog-72", date(2026, 12, 18), "contracts"),
    ]


def test_binding_snapshot_cannot_change_with_input_order_or_mutation():
    raw = bound_payload()
    raw["bindings"].reverse()
    restored = specs.BoundTargetIntent.from_mapping(raw)
    raw["bindings"][0]["multiplier"] = 1
    assert restored.to_dict() == bound_payload()
    with pytest.raises(TypeError, match="CanonicalTargetIntent"):
        specs.BoundTargetIntent(raw["intent"], restored.bindings)
    with pytest.raises(TypeError, match="InstrumentBinding"):
        specs.BoundTargetIntent(restored.intent, raw["bindings"])


def test_missing_duplicate_or_extra_binding_cannot_pass_batch_preflight():
    raw = bound_payload()
    september, december = raw["bindings"]
    for bindings in ([september], [september, september], [september, december, december]):
        with pytest.raises(ValueError, match="exactly one binding"):
            specs.BoundTargetIntent.from_mapping({**raw, "bindings": bindings})


@pytest.mark.parametrize(
    ("change", "error", "message"),
    [
        ({"instrument_id": "catalog-71"}, ValueError, "instrument_id"),
        ({"expiry": "2026-09-18"}, ValueError, "duplicate futures delivery"),
        ({"expiry": "2026-08-09"}, ValueError, "expired"),
        ({"expiry": None}, ValueError, "dated expiry"),
        ({"root": ""}, ValueError, "root"),
        ({"currency": "?"}, ValueError, "currency"),
        ({"instrument_type": "continuous"}, ValueError, "instrument_type"),
        ({"instrument_type": "root"}, ValueError, "instrument_type"),
        ({"instrument_type": "equity"}, ValueError, "equity"),
        ({"instrument_type": "option"}, ValueError, "instrument_type"),
        ({"tick_size": 0}, ValueError, "tick_size"),
        ({"quantity_increment": 0.5}, ValueError, "whole contracts"),
        ({"multiplier": math.inf}, ValueError, "multiplier"),
        ({"multiplier": True}, TypeError, "multiplier"),
        ({"venue_contract_id": 123}, TypeError, "venue_contract_id"),
        ({"available_at": DECISION_TIME.isoformat()}, ValueError, "information_cutoff"),
        ({"available_at": "2026-07-01T00:00:00"}, ValueError, "UTC"),
    ],
)
def test_invalid_second_leg_rejects_entire_decision(change, error, message):
    raw = bound_payload()
    raw["bindings"][1].update(change)
    with pytest.raises(error, match=message):
        specs.BoundTargetIntent.from_mapping(raw)


def test_bound_payload_cannot_hide_extra_terms_or_use_unknown_version():
    raw = bound_payload()
    with pytest.raises(ValueError, match="bindings"):
        specs.BoundTargetIntent.from_mapping(raw["intent"])
    for version in (True, 2):
        with pytest.raises(ValueError, match="version"):
            specs.BoundTargetIntent.from_mapping({**raw, "version": version})
    with pytest.raises(TypeError, match="bindings"):
        specs.BoundTargetIntent.from_mapping({**raw, "bindings": {}})
    raw["intent"]["targets"][0]["multiplier"] = 10
    with pytest.raises(ValueError, match="additional terms"):
        specs.BoundTargetIntent.from_mapping(raw)


def test_stock_legacy_payload_survives_binding_and_fractional_unit_replay():
    raw = json.loads(FIXTURE_PATH.read_text())["target"]
    stock = specs.InstrumentBinding(
        asset="SPY",
        instrument_id="catalog-1",
        instrument_type="equity",
        exchange="ARCX",
        multiplier=1,
        currency="USD",
        tick_size=0.01,
        quantity_increment=0.001,
        available_at=DECISION_TIME - timedelta(days=8),
    )
    bound = specs.BoundTargetIntent(CanonicalTargetIntent.from_mapping(raw), (stock,))
    saved = bound.to_dict()
    assert saved["intent"] == raw
    restored = specs.BoundTargetIntent.from_mapping(saved)
    assert restored.bindings[0].quantity_unit == "shares"
    assert restored.bindings[0].quantity_increment == 0.001
    with pytest.raises(ValueError, match="equity"):
        replace(stock, multiplier=2)


@pytest.mark.parametrize(
    "change",
    [
        {"instrument_id": "reassigned"},
        {"expiry": date(2027, 3, 19)},
        {"root": "ES"},
        {"multiplier": 50},
        {"currency": "CAD"},
        {"tick_size": 0.5},
        {"quantity_increment": 2},
        {"exchange": "CBOT"},
        {"available_at": DECISION_TIME + timedelta(seconds=1)},
        None,
    ],
)
def test_replay_rejects_missing_or_conflicting_second_leg_before_returning(change):
    saved = bound_payload()
    bound = specs.BoundTargetIntent.from_mapping(saved)
    first, last = bound.bindings
    eligible = {first.asset: first}
    if change is not None:
        eligible[last.asset] = replace(last, **change)
    before = eligible.copy()
    with pytest.raises(ValueError, match="MESZ26"):
        bound.validate_against(eligible, as_of=DECISION_TIME, session=date(2026, 8, 10))
    assert eligible == before
    assert bound.to_dict() == saved


def test_replay_uses_current_session_and_catalog_cutoff_across_nonconsecutive_dates():
    bound = specs.BoundTargetIntent.from_mapping(bound_payload())
    refreshed = {b.asset: replace(b, available_at=DECISION_TIME) for b in bound.bindings}
    session = date(2026, 8, 10)
    bound.validate_against(refreshed, as_of=DECISION_TIME, session=session)
    bound.validate_against(refreshed, as_of=DECISION_TIME, session=DECISION_TIME.date())
    with pytest.raises(ValueError, match="precedes"):
        bound.validate_against(
            refreshed, as_of=DECISION_TIME - timedelta(seconds=1), session=session
        )
    with pytest.raises(TypeError, match="session"):
        bound.validate_against(refreshed, as_of=DECISION_TIME, session=DECISION_TIME)
    with pytest.raises(ValueError, match="passed"):
        bound.validate_against(
            refreshed, as_of=datetime(2026, 12, 21, tzinfo=UTC), session=date(2026, 12, 21)
        )
    with pytest.raises(ValueError, match="stale"):
        bound.validate_against(refreshed, as_of=datetime(2026, 12, 21, tzinfo=UTC), session=session)
