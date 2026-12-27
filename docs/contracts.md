# Contract guide

## Market data

FeedSpec and MarketDataSpec define column mappings, frequency, timestamps, calendars, storage, and
provenance. Consumers validate the contract before interpreting a table.

### Calendar selection and temporal contract versions

New time-aware consumers use `time_contract_version=2`. This temporal version is independent of
the artifact's `version`. It preserves an omitted calendar separately from an explicit `None`:

| Declaration | Effective calendar |
|---|---|
| Explicit function argument | That name, or no calendar when `None` |
| Argument omitted, metadata declares a calendar | The metadata value, including explicit `None` in version 2 |
| Neither declares a calendar | `NYSE` |

Use the same `calendar` keyword in functions, configs and serialized metadata. Consumers use
`UNSET_CALENDAR` as their omitted-argument default and call `FeedSpec.resolve_calendar`. Ordinary
callers do not need the marker. `None` means observation order/row counts; a named `24/7` calendar
still defines expected times and can detect missing observations.

```python
from ml4t.specs import FeedSpec, UNSET_CALENDAR

metadata = FeedSpec(time_contract_version=2, calendar="24/7")
assert metadata.resolve_calendar() == "24/7"
assert metadata.resolve_calendar(calendar=None) is None
assert FeedSpec(time_contract_version=2).resolve_calendar() == "NYSE"

disabled = metadata.with_overrides(calendar=None)
assert disabled.to_dict()["calendar"] is None
inherited = disabled.with_overrides(calendar=UNSET_CALENDAR)
assert "calendar" not in inherited.to_dict()
```

Serialize with `FeedSpec.to_dict()`, `MarketDataSemantics.to_dict()` or `MarketDataSpec.to_dict()`
before using the shared JSON/YAML writer. These methods omit an undeclared calendar and retain
explicit null. `dataclasses.asdict` is an in-memory projection, not the version-2 wire format.
Copied/replaced version-2 objects and nested artifact-to-feed projections preserve declaration
presence. Consumers must resolve the calendar before passing it to a provider; the unset marker is
not a provider name. Specs validates names structurally; consumers validate provider availability
and the requested schedule without substituting a different exchange.

Constructors and payloads without a temporal version retain version 1. Its null metadata means
unspecified and its `with_overrides(calendar=None)` retains the previous calendar. Explicit arguments
to the new resolver still take precedence, including `None`. Migrating a legacy payload requires
choosing whether an old null meant no declaration or an intentional opt-out: remove the key for
inheritance, or retain null for disable, then set `time_contract_version=2`. Do not relabel legacy
payloads automatically. Non-calendar null overrides retain the legacy no-override convention.

### Fixed-bar grid declarations

Version 2 adds explicit `bar_grid_anchor`, `bar_label` and `partial_bar_policy` fields. They are
optional metadata, without inferred defaults. A consumer performing grid validation must require
the fields it needs along with declared `data_frequency`, timestamp semantics and timezone for
naive timestamps. Specs does not infer a frequency or compute market schedules.

| Field | Supported declaration and meaning |
|---|---|
| `bar_grid_anchor` | `session_open`: start the grid at each authoritative tradable interval's open, including a reopen after a break. A continuous daily schedule uses its declared daily boundary. |
| `bar_label` | `left` or `right`: which boundary the bar timestamp names. `bar_close` timestamp semantics requires `right`; `event_time` alone does not choose a side. |
| `partial_bar_policy` | `include` or `exclude`: retain or omit a final interval shorter than the declared duration at a break or close. |

Session labels are identifiers, not intraday bar timestamps; they cannot declare an intraday grid.
Calendar closures and breaks come from the selected schedule, not missing observations. The metadata
does not authorize filling prices, changing row counts, or treating event-count bars as fixed-time
bars. Validation of invalid declarations occurs before a contract is returned or persisted.

`WindowUnit` distinguishes `observation` (input rows), `expected_bar` (declared grid steps),
`session` (authoritative trading sessions) and `elapsed` (an explicit duration). It performs no
conversion. Consumers must retain the selected unit and must not reinterpret, for example, a
session-count window as a count of observed dates when a scheduled session is absent. Annualization
is a separately declared numerical convention; a calendar-free workflow does not imply NYSE scaling.

The temporal contract does not change the defaults of already released consumers. Each library must
adopt the resolver and serializer and qualify its public workflows before claiming conformance.

## Lifecycle and events

LifecycleContract defines callback ordering, information availability, intent permissions, and
exception behavior. MarketEvent carries versioned event identity and immutable metadata.

## Strategy intent and execution

CanonicalTargetIntent records the strategy decision. CanonicalChildOrderIntent records the order
derived from it, including session lineage and fill eligibility. ExecutionPolicy records the
assumptions required to execute those orders.

### Binding a target to tradable instruments

Use `BoundTargetIntent(intent, bindings)` when exchanging a decision that depends on instrument
terms. Version 1 nests the existing canonical intent under `intent` alongside `bindings`. A legacy
reader looking for top-level targets fails before it can discard those terms. Keep existing
stock-only payloads unchanged where the runtime already verifies the stock universe. Upgrade
readers before writing bound decisions. Never unwrap a bound payload as a compatibility fallback.

Each `InstrumentBinding` maps one strategy asset key to a stable catalog `instrument_id`.
Resolve the active listing using the catalog's dated identity and availability records.
Use the catalog's stable ID, with its namespace if necessary. Keep broker contract IDs in a
separate verified venue mapping. One ID cannot name multiple legs. Two futures on the same
exchange and root must have distinct expiry dates. Resolve continuous series and roots to
individual contracts before creating a target.

| Term | Meaning |
|---|---|
| `instrument_type` | `equity` uses shares with multiplier 1. `future` uses contracts and requires a root and expiry session date. |
| `multiplier` | Value in `currency` of a one-point price change for one share or contract. Normalize prices, multiplier and tick together before binding. |
| `tick_size`, `quantity_increment` | Price step and minimum quantity step in the stated units. Futures increments are whole contracts. |
| `available_at` | UTC instant when the terms became known. The producer's observation must precede or equal the intent's information cutoff. |

Before registering, processing or recovering a decision, supply a fresh catalog of independently
verified instruments the runtime supports for the effective session. Exclude unsupported currency,
account, venue or instrument combinations. Check the whole batch before updating any order,
position, cash balance or saved strategy state.

```python
from ml4t.specs import BoundTargetIntent

bound = BoundTargetIntent.from_mapping(saved_payload)
bound.validate_against(eligible_by_asset, as_of=clock_utc, session=current_session)
```

Only the observations' availability times may differ. The consumer's observation must be known
by `as_of`. A future effective session permits staging only. The runtime enforces the execution
phase, session calendar, trading cutoffs, causal prices, sizing policy, risk and collateral.
Use the immutable bindings from the verified decision. Persist the complete envelope alongside
the order journal and check it again on restart. Stop for reconciliation if a mapping changes.
Installing Specs alone leaves existing Backtest and Live execution behavior unchanged.

### Sizing opening orders

After catalog verification, `size_target_orders` converts a bound pre-open target into signed
order quantities keyed by asset. Positive values buy, negative values sell. Unchanged assets
are absent. Supply the complete decision, with an explicit holding for each asset, including
zero when flat. Use the account currency for every instrument, cost and account input.

```python
from ml4t.specs import size_target_orders

orders = size_target_orders(
    bound,
    equity=100_000,
    cash=100_000,
    holdings={"MESU26": 0, "MESZ26": 0},
    prices={"MESU26": (5000, observed_at), "MESZ26": (5000, observed_at)},
    as_of=clock_utc,
    policy=execution_policy,
)
```

For weights of -50% and +50%, multiplier five and zero costs, the result is
`{"MESU26": -2.0, "MESZ26": 2.0}`. Unit shares at the same price give -10 and +10.

By default, each price must be available by the strategy's information cutoff. For an
already registered decision sized at the observed open, the runtime can pass
`opening_session=verified_session` with `opening_auction="client"`. First verify the
opening event, its session, the clock and quote freshness. Supply the opening snapshot
with prices known by `as_of`. The strategy still sees only prior information at
`pre_open`. Broker-native auctions require prior prices. Both paths require regular
session support and matching lifecycle versions.

- Weights use supplied equity after the larger of the target and runtime cash buffers.
  Positive weight increases reserve costs on the buy quantity, including short covers.
  Reductions and short targets use unadjusted exposure. Quantity targets specify positions
  directly in shares or contracts.
- Fee, spread, slippage and impact basis points apply to traded notional. An optional
  pure `estimate_cost(asset, signed_quantity)` may raise the reserve. Return total
  nonnegative costs, nondecreasing with buy size. For custom costs, the fraction of a
  lot is the share of the gap between adjacent executable totals the budget covers.
- Round positions in units of `quantity_increment` before subtracting holdings.
  `nearest` breaks ties away from zero and can exceed a target allocation. Use
  `toward_zero` to truncate. Either `rounding="none"` or `residual="reject"` requires
  an exact multiple. Off-grid holdings invalidate the decision.
- `keep_cash` leaves residuals unallocated. `largest_remainder` requires long-only
  holdings and weights, whole-unit increments and `toward_zero`. Consider one extra lot
  per asset in descending fractional order, breaking ties by asset name. Each extra lot
  must fit the unspent allocation and buffered cash after costs. Equity trims release
  proceeds. Futures change cash only through costs in this calculation.

Cash limits extra lots only. Runtimes must check the entire resulting batch for buying
power, collateral, market eligibility and venue limits before changing state or sending orders.

## Position rules

PositionRulePolicy defines portable exit behavior. PositionRuleState persists stateful rule progress
so simulation and live runtimes can resume consistently.

Backtest and live must validate these objects against the same contract rather than relying on
undocumented engine-specific interpretations.

## Observed executions

`ExecutionFill` records an incremental fill with the runtime order ID, asset,
side, quantity, and price. A provider can also supply its own order and
execution IDs. Deduplicate by execution identity within the run and venue.
Keep venue execution time and local receipt time separate. Fees, fee currency,
quote currency, and contract multiplier remain absent when the producer cannot
establish them. A cumulative order status is a reconciliation record.

When a fill can be linked to a verified binding, retain its `instrument_id` and call
`fill.validate_instrument(binding)` to compare the asset, identity and any reported currency or
multiplier. Keep missing provider evidence absent. The order journal links the fill to its
original decision, including the exact economic terms used for that order.
