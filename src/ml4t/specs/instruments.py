"""Portable instrument terms and all-or-nothing verification of a strategy decision."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any, Literal

from ._validation import finite, non_empty, require_fields, utc
from .intents import CanonicalTargetIntent


@dataclass(frozen=True, slots=True, kw_only=True)
class InstrumentBinding:
    """One asset key and its verified catalog identity, in normalized quote units.

    Equality compares economic terms and identity. Independent observations can
    have different availability times, checked separately against each cutoff.
    """

    asset: str
    instrument_id: str
    instrument_type: Literal["equity", "future"]
    exchange: str
    currency: str
    multiplier: float
    tick_size: float
    quantity_increment: float
    available_at: datetime = field(compare=False)
    root: str | None = None
    expiry: date | None = None

    def __post_init__(self) -> None:
        for name in ("asset", "instrument_id", "exchange", "currency"):
            object.__setattr__(self, name, non_empty(getattr(self, name), name))
        if not (
            len(self.currency) == 3
            and self.currency.isascii()
            and self.currency.isalpha()
            and self.currency.isupper()
        ):
            raise ValueError("currency must be a three-letter uppercase code")
        object.__setattr__(self, "available_at", utc(self.available_at, "available_at"))
        for name in ("multiplier", "tick_size", "quantity_increment"):
            number = finite(getattr(self, name), name)
            if number <= 0:
                raise ValueError(f"{name} must be positive")
            object.__setattr__(self, name, number)
        if self.instrument_type == "equity":
            if self.multiplier != 1 or self.root is not None or self.expiry is not None:
                raise ValueError("equity requires unit multiplier and no root or expiry")
        elif self.instrument_type == "future":
            object.__setattr__(self, "root", non_empty(self.root, "root"))
            if not isinstance(self.expiry, date) or isinstance(self.expiry, datetime):
                raise ValueError("future requires a dated expiry")
            if not self.quantity_increment.is_integer():
                raise ValueError("future quantity_increment must be whole contracts")
        else:
            raise ValueError("instrument_type must be equity or a dated future")

    @property
    def quantity_unit(self) -> Literal["shares", "contracts"]:
        """Units of quantities and increments, independent of the target measure."""
        return "shares" if self.instrument_type == "equity" else "contracts"

    def to_dict(self) -> dict[str, Any]:
        """Serialize a catalog observation within a bound target."""
        return {
            **asdict(self),
            "available_at": self.available_at.isoformat(),
            "expiry": self.expiry.isoformat() if self.expiry else None,
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> InstrumentBinding:
        """Reject unknown terms, including provider-specific routing fields."""
        require_fields(data, "available_at")
        values = dict(data)
        values["available_at"] = datetime.fromisoformat(values["available_at"])
        if values.get("expiry") is not None:
            values["expiry"] = date.fromisoformat(values["expiry"])
        return cls(**values)


@dataclass(frozen=True, slots=True)
class BoundTargetIntent:
    """One complete decision. Consumers must validate against their own eligible catalog."""

    intent: CanonicalTargetIntent
    bindings: tuple[InstrumentBinding, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.intent, CanonicalTargetIntent):
            raise TypeError("intent must be a CanonicalTargetIntent")
        bindings = tuple(self.bindings)
        if any(not isinstance(b, InstrumentBinding) for b in bindings):
            raise TypeError("each binding must be an InstrumentBinding")
        ordered = tuple(sorted(bindings, key=lambda b: b.asset))
        if tuple(b.asset for b in ordered) != tuple(t.asset for t in self.intent.targets):
            raise ValueError("each target asset requires exactly one binding")
        if len({b.instrument_id for b in ordered}) != len(ordered):
            raise ValueError("each instrument_id must appear only once")
        deliveries = set()
        for binding in ordered:
            if binding.available_at > self.intent.information_cutoff:
                raise ValueError(f"{binding.asset} unavailable at information_cutoff")
            if binding.expiry is not None:
                if binding.expiry < self.intent.effective_session:
                    raise ValueError(f"{binding.asset} expired before the effective session")
                delivery = (binding.exchange, binding.root, binding.expiry)
                if delivery in deliveries:
                    raise ValueError("duplicate futures delivery")
                deliveries.add(delivery)
        object.__setattr__(self, "bindings", ordered)

    def validate_against(
        self, catalog: Mapping[str, InstrumentBinding], *, as_of: datetime, session: date
    ) -> None:
        """Preflight every leg against currently supported facts, including on recovery.

        A later effective session permits staging only. The runtime must still
        enforce the effective session, lifecycle phase and venue cutoff at use.
        """
        as_of = utc(as_of, "as_of")
        if as_of < self.intent.decision_time:
            raise ValueError("as_of precedes the decision")
        if not isinstance(session, date) or isinstance(session, datetime):
            raise TypeError("session must be a date")
        if session > self.intent.effective_session:
            raise ValueError("target session has passed")
        if (as_of.date() - self.intent.effective_session).days > 1:
            raise ValueError("effective session is stale relative to as_of")
        for binding in self.bindings:
            current = catalog.get(binding.asset)
            if not isinstance(current, InstrumentBinding) or current != binding:
                raise ValueError(f"unknown or conflicting instrument for {binding.asset}")
            if current.available_at > as_of:
                raise ValueError(f"catalog entry for {binding.asset} unavailable at as_of")

    def to_dict(self) -> dict[str, Any]:
        """Keep the decision nested so a legacy target reader cannot drop the bindings."""
        return {
            "version": 1,
            "intent": self.intent.to_dict(),
            "bindings": [binding.to_dict() for binding in self.bindings],
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> BoundTargetIntent:
        """Restore the full decision without consulting or mutating a runtime."""
        if set(data) != {"version", "intent", "bindings"}:
            raise ValueError("expected version, intent and bindings")
        if type(data["version"]) is not int or data["version"] != 1:
            raise ValueError("unsupported bound target version")
        if not isinstance(data["bindings"], list):
            raise TypeError("bindings must be a list")
        intent = CanonicalTargetIntent.from_mapping(data["intent"])
        if intent.to_dict() != data["intent"]:
            raise ValueError("expected a canonical intent without additional terms")
        return cls(intent, tuple(InstrumentBinding.from_mapping(b) for b in data["bindings"]))
