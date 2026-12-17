"""Build a manual trading plan from screened Bazaar candidates."""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Session:
    checks: int
    check_minutes: int
    order_slots: int
    max_actions: int
    buy_fill_share: float
    sell_fill_share: float
    slow_multiplier: float
    tax_rate: float
    scenario: str


@dataclass(frozen=True)
class Position:
    product_id: str
    units: int
    buy_order_price: float
    sell_offer_price: float
    capital_ticks: int
    profit_per_cycle: float
    planned_cycles: int
    typical_buy_checks: int
    typical_sell_checks: int
    slow_buy_checks: int
    slow_sell_checks: int
    history_days: int

    @property
    def actions(self):
        # Place a buy order, claim and list the items, then claim the proceeds.
        return 3 * self.planned_cycles

    @property
    def typical_cycle_checks(self):
        return self.typical_buy_checks + self.typical_sell_checks

    @property
    def slow_cycle_checks(self):
        return self.slow_buy_checks + self.slow_sell_checks

    def cycles(self, checks, scenario):
        cycle_checks = self.slow_cycle_checks if scenario == "slow" else self.typical_cycle_checks
        return min(self.planned_cycles, checks // cycle_checks)

    def profit(self, checks, scenario):
        return self.cycles(checks, scenario) * self.profit_per_cycle


def phase_checks(units, buy_flow, sell_flow):
    return math.ceil(units / buy_flow), math.ceil(units / sell_flow)


def best_position(candidate, capital_ticks, actions, session, prioritize_efficiency):
    entry_ticks = round(candidate["buy_order_price"] * 10)
    max_units = min(candidate["units"], capital_ticks // entry_ticks)
    max_cycles = min(actions // 3, session.checks // 2)
    if max_units < 1 or max_cycles < 1:
        return None

    # Instant sellers feed the buy order. Instant buyers feed the sell offer.
    checks_per_week = 7 * 24 * 60 / session.check_minutes
    buy_flow = candidate["instant_sell_volume_7d"] * session.buy_fill_share / checks_per_week
    sell_flow = candidate["instant_buy_volume_7d"] * session.sell_fill_share / checks_per_week
    planning_multiplier = session.slow_multiplier if session.scenario == "slow" else 1
    planned_buy_flow = buy_flow * planning_multiplier
    planned_sell_flow = sell_flow * planning_multiplier
    profit_per_unit = (
        candidate["sell_offer_price"] * (1 - session.tax_rate) - candidate["buy_order_price"]
    )

    best_units = best_cycles = 0
    best_score = (0, 0)
    for cycles in range(1, max_cycles + 1):
        checks_per_cycle = session.checks // cycles
        # Invert the fill-time calculation to find the biggest batch that fits.
        low, high = 0, max_units
        while low < high:
            units = (low + high + 1) // 2
            if sum(phase_checks(units, planned_buy_flow, planned_sell_flow)) <= checks_per_cycle:
                low = units
            else:
                high = units - 1
        traded_units = low * cycles
        score = (cycles if prioritize_efficiency else traded_units, traded_units)
        if low and score > best_score:
            best_units, best_cycles = low, cycles
            best_score = score
    if best_units == 0:
        return None

    typical_buy, typical_sell = phase_checks(best_units, buy_flow, sell_flow)
    slow_buy, slow_sell = phase_checks(best_units, buy_flow * session.slow_multiplier,
                                       sell_flow * session.slow_multiplier)
    return Position(
        product_id=candidate["product_id"], units=best_units,
        buy_order_price=candidate["buy_order_price"],
        sell_offer_price=candidate["sell_offer_price"],
        capital_ticks=best_units * entry_ticks,
        profit_per_cycle=best_units * profit_per_unit,
        planned_cycles=best_cycles,
        typical_buy_checks=typical_buy, typical_sell_checks=typical_sell,
        slow_buy_checks=slow_buy, slow_sell_checks=slow_sell,
        history_days=candidate["history_days"],
    )


def allocate(candidates, capital_ticks, session, prioritize_efficiency):
    available = {candidate["product_id"]: candidate for candidate in candidates}
    remaining_actions = session.max_actions
    positions = []
    for _ in range(session.order_slots):
        best = None
        best_score = None
        for candidate in available.values():
            position = best_position(candidate, capital_ticks, remaining_actions, session,
                                     prioritize_efficiency)
            if position is None:
                continue
            profit = position.profit(session.checks, session.scenario)
            efficiency = profit / position.capital_ticks
            score = (efficiency if prioritize_efficiency else profit, profit, -position.actions)
            if best_score is None or score > best_score:
                best, best_score = position, score
        if best is None:
            break
        positions.append(best)
        capital_ticks -= best.capital_ticks
        remaining_actions -= best.actions
        del available[best.product_id]
    return positions


def plan_session(candidates, capital_ticks, session):
    # Try allocating by total profit and by profit per coin. The total-profit
    # pass starts with the best single-item position under the same constraints.
    profit_first = allocate(candidates, capital_ticks, session, prioritize_efficiency=False)
    if not profit_first:
        return [], None
    efficiency_first = allocate(candidates, capital_ticks, session, prioritize_efficiency=True)
    positions = max(
        (profit_first, efficiency_first),
        key=lambda plan: (
            sum(position.profit(session.checks, session.scenario) for position in plan),
            -sum(position.actions for position in plan),
        ),
    )
    return positions, profit_first[0]
