"""Assumptions the calculations use. Phase 3 shows these on the workbook's Settings tab."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    # Bazaar limits (Hypixel SkyBlock wiki, December 2026, with the free Bazaar Flipper level)
    tax_rate: float = 0.01125
    order_slots: int = 21
    sell_offer_cap_coins: float = 1_000_000_000
    max_units_per_buy_order: int = 71_680

    # Forge: HotM Quick Forge. The mayor's reduction is read from the election data.
    quick_forge: float = 0.30

    # Inventory handling
    stack_size: int = 64                 # unstackable items count as 1
    free_inventory_slots: int = 27
    claims_go_to_sacks: bool = False
    minutes_per_inventory_trip: float = 1.0

    # Reading the order book: listings that this many minutes of instant trades
    # would use up don't set the realistic price.
    thin_top_minutes: float = 10.0

    # History
    spike_sigmas: float = 2.0            # flag moves this many daily volatilities from the 7-day level
    spike_min_pct: float = 3.0           # ...and at least this large, so calm items aren't flagged for noise
    volatility_days: int = 30
