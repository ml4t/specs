"""Pure target sizing from one verified decision and a causal account snapshot."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from fractions import Fraction
from math import floor, trunc

from ._validation import finite, utc
from .instruments import BoundTargetIntent
from .intents import (
    CanonicalTargetIntent,
    ExecutionBehavior,
    ExecutionPolicy,
    ResidualPolicy,
    RoundingPolicy,
    SessionPolicy,
    TargetMeasure,
)
from .lifecycle import LifecyclePhase


def _number(value: float, name: str) -> Fraction:
    # Preserve decimal lot boundaries and exact remainder ties across different prices.
    return Fraction(str(finite(value, name)))


@dataclass(frozen=True, slots=True)
class _Leg:
    asset: str
    step: Fraction
    lot_value: Fraction
    stock: bool
    held: int
    rate: Fraction
    estimate: Callable[[str, float], float] | None

    def quantity(self, delta: int) -> float:
        exact = delta * self.step
        quantity = float(exact)
        if Fraction(str(quantity)) != exact:
            raise ValueError(f"order for {self.asset} loses quantity precision")
        return quantity

    def cost(self, lots: int) -> Fraction:
        delta = lots - self.held
        declared = abs(delta) * self.lot_value * self.rate
        if not delta or self.estimate is None:
            return declared
        quoted = _number(self.estimate(self.asset, self.quantity(delta)), "estimated cost")
        if quoted < 0:
            raise ValueError("estimated cost must be non-negative")
        return max(declared, quoted)

    def weighted_lots(self, allocation: Fraction) -> Fraction:
        raw = allocation / self.lot_value
        if raw <= 0 or raw <= self.held:
            return raw
        # Existing units need no entry reserve. A reversal must also buy back the short.
        raw = (raw + self.held * self.rate) / (1 + self.rate)
        if raw < 0:
            raise ValueError(f"{self.asset} allocation cannot cover reversal costs")
        if self.estimate is None:
            return raw

        # Nonlinear quotes are defined for tradable orders only. Interpolate the
        # final lot's share of the budget between adjacent executable quantities.
        low, high = max(0, self.held), floor(raw) + 1
        while high - low > 1:
            mid = (low + high) // 2
            if mid * self.lot_value + self.cost(mid) <= allocation:
                low = mid
            else:
                high = mid
        spent = low * self.lot_value + self.cost(low)
        if spent > allocation:
            raise ValueError(f"{self.asset} allocation cannot cover reversal costs")
        extra = high * self.lot_value + self.cost(high) - spent
        return low + (allocation - spent) / extra


def _round_lots(raw: Fraction, rounding: RoundingPolicy, residual: ResidualPolicy) -> int:
    if raw.denominator != 1 and (
        rounding is RoundingPolicy.NONE or residual is ResidualPolicy.REJECT
    ):
        raise ValueError("target leaves a rounding residual at its quantity increment")
    if rounding is RoundingPolicy.NEAREST:
        magnitude = floor(abs(raw) + Fraction(1, 2))
        return -magnitude if raw < 0 else magnitude
    return trunc(raw)


def _allocate_remainders(
    legs: list[_Leg], raw: list[Fraction], desired: list[int], cash: Fraction, budget: Fraction
) -> None:
    candidates = []
    for i, leg in enumerate(legs):
        lots = desired[i]
        cost = leg.cost(lots)
        budget -= lots * leg.lot_value + cost
        cash -= cost
        if leg.stock:
            cash -= (lots - leg.held) * leg.lot_value
        if raw[i] > lots:
            candidates.append((lots - raw[i], leg.asset, i, cost))
    for _, _, i, cost in sorted(candidates):
        leg = legs[i]
        fee = leg.cost(desired[i] + 1) - cost
        extra = leg.lot_value + fee
        cash_needed = extra if leg.stock else fee
        if extra <= budget and cash_needed <= cash:
            desired[i] += 1
            cash -= cash_needed
            budget -= extra


def _price_cutoff(
    intent: CanonicalTargetIntent,
    policy: ExecutionPolicy,
    as_of: datetime,
    opening_session: date | None,
) -> datetime:
    if intent.effective_phase is not LifecyclePhase.PRE_OPEN:
        raise ValueError("opening sizing requires a pre_open target")
    if (
        intent.lifecycle_version is not policy.lifecycle_version
        or policy.opening_auction is ExecutionBehavior.DISABLED
        or not {SessionPolicy.ANY, SessionPolicy.REGULAR}.intersection(policy.supported_sessions)
    ):
        raise ValueError("execution policy must allow the target's regular opening auction")
    now = utc(as_of, "as_of")
    if now < intent.decision_time:
        raise ValueError("as_of precedes the decision")
    if opening_session is None:
        return intent.information_cutoff
    if now == intent.decision_time:
        raise ValueError("the decision must precede the opening event")
    if policy.opening_auction is not ExecutionBehavior.CLIENT:
        raise ValueError("observed opening prices require client opening execution")
    if opening_session != intent.effective_session or abs((now.date() - opening_session).days) > 1:
        raise ValueError("opening event must match the effective session")
    return now


def size_target_orders(
    bound: BoundTargetIntent,
    *,
    equity: float,
    cash: float,
    holdings: Mapping[str, float],
    prices: Mapping[str, tuple[float, datetime]],
    as_of: datetime,
    policy: ExecutionPolicy,
    opening_session: date | None = None,
    cash_buffer: float = 0.0,
    estimate_cost: Callable[[str, float], float] | None = None,
) -> dict[str, float]:
    """Return nonzero signed order quantities by asset, or fail the entire decision.

    Supply each target's holding (zero when flat) and (price, UTC availability).
    Prices must be known by the strategy cutoff unless the runtime supplies the
    verified opening_session for client execution at the observed open.
    The optional pure estimator quotes total incremental costs in account currency
    for an asset and signed order quantity. Buy costs must be nondecreasing in size.
    Runtimes verify the catalog, price source, session, valuation and order admission.
    """
    if not isinstance(bound, BoundTargetIntent):
        raise TypeError("sizing requires a BoundTargetIntent")
    intent = bound.intent
    cutoff = _price_cutoff(intent, policy, as_of, opening_session)
    value = _number(equity, "equity")
    available = _number(cash, "cash")
    reserve = _number(cash_buffer, "cash_buffer")
    if value <= 0 or not 0 <= reserve < 1:
        raise ValueError("equity must be positive and cash_buffer in [0, 1)")
    fraction = 1 - max(reserve, Fraction(str(intent.cash_buffer)))
    bps = (policy.fee_bps, policy.slippage_bps, policy.spread_bps, policy.impact_bps)
    rate = sum((Fraction(str(b)) for b in bps), Fraction()) / 10_000
    largest = intent.residual is ResidualPolicy.LARGEST_REMAINDER
    if len({binding.currency for binding in bound.bindings}) != 1:
        raise ValueError("sizing requires a single currency")
    legs = []
    for target, binding in zip(intent.targets, bound.bindings, strict=True):
        asset = binding.asset
        if asset not in prices or asset not in holdings:
            raise ValueError(f"missing price or holding for {asset}")
        quote, available_at = prices[asset]
        price = _number(quote, "price")
        if price <= 0 or utc(available_at, "available_at") > cutoff:
            raise ValueError(f"invalid or unavailable price for {asset}")
        step = Fraction(str(binding.quantity_increment))
        held = _number(holdings[asset], "holding") / step
        if held.denominator != 1:
            raise ValueError(f"holding for {asset} violates quantity increment")
        if largest and (
            intent.rounding is not RoundingPolicy.TOWARD_ZERO
            or intent.measure is not TargetMeasure.WEIGHT
            or step.denominator != 1
            or target.value < 0
            or held < 0
        ):
            raise ValueError(
                "largest_remainder requires long-only whole lots and weight targets rounded toward zero"
            )
        lot_value = price * Fraction(str(binding.multiplier)) * step
        legs.append(
            _Leg(
                asset,
                step,
                lot_value,
                binding.instrument_type == "equity",
                int(held),
                rate,
                estimate_cost,
            )
        )

    values = [Fraction(str(target.value)) for target in intent.targets]
    if intent.measure is TargetMeasure.WEIGHT:
        allocations = [value * fraction * weight for weight in values]
        raw = [leg.weighted_lots(a) for leg, a in zip(legs, allocations, strict=True)]
    else:
        raw = [q / leg.step for leg, q in zip(legs, values, strict=True)]
    desired = [_round_lots(q, intent.rounding, intent.residual) for q in raw]
    if largest:
        _allocate_remainders(
            legs, raw, desired, available * fraction, value * fraction * sum(values)
        )
    return {
        leg.asset: leg.quantity(lots - leg.held)
        for leg, lots in zip(legs, desired, strict=True)
        if lots != leg.held
    }
