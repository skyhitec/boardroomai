"""Deterministic quarterly operating model for a fictional coffee roaster."""

from dataclasses import asdict, dataclass
from functools import lru_cache
from math import isfinite, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
LAKH = 100_000
BASE_PRICE = 549
BASE_DEMAND = 16_000
BASE_CAPACITY = 15_500
BASE_UNIT_COST = 295
OPENING_CASH = 33 * LAKH
FIXED_COST = 19 * LAKH
PRIOR_REVENUE = 15_500 * BASE_PRICE


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    category: str
    brief: str
    mandate: str
    demand_factor: float
    elasticity: float
    cost_factor: float
    capacity_factor: float
    morale_shift: int


@lru_cache(maxsize=1)
def scenarios() -> tuple[Scenario, ...]:
    rows = pd.read_csv(DATA_DIR / "scenarios.csv").to_dict(orient="records")
    return tuple(Scenario(**row) for row in rows)


def history() -> pd.DataFrame:
    return pd.read_csv(DATA_DIR / "history.csv")


@dataclass(frozen=True)
class Decision:
    price_change: float = 0
    marketing: float = 6
    people: float = 2
    operations: float = 2

    def __post_init__(self) -> None:
        for name, lower, upper in (
            ("price_change", -12, 15), ("marketing", 2, 14),
            ("people", 0, 8), ("operations", 0, 10),
        ):
            number = getattr(self, name)
            if not isfinite(number) or not lower <= number <= upper:
                raise ValueError(f"{name} must be between {lower} and {upper}.")


@dataclass(frozen=True)
class Outcome:
    price: float
    demand: int
    capacity: int
    units_sold: int
    revenue: float
    unit_cost: float
    cost_of_goods: float
    gross_profit: float
    operating_expenses: float
    operating_profit: float
    margin: float
    working_capital_change: float
    cash: float
    fill_rate: float
    morale: float

    def as_dict(self) -> dict:
        return asdict(self)


def simulate(scenario: Scenario, decision: Decision, *,
             demand_factor: float = 1.0, cost_factor: float = 1.0) -> Outcome:
    """Calculate one quarter. Optional factors are labeled sensitivity assumptions."""
    if any(not isfinite(factor) or factor <= 0 for factor in (demand_factor, cost_factor)):
        raise ValueError("Sensitivity factors must be finite and positive.")

    price_fraction = decision.price_change / 100
    price = round(BASE_PRICE * (1 + price_fraction), 2)
    reach = 0.055 * (sqrt(decision.marketing) - sqrt(6))
    demand = max(1, round(BASE_DEMAND * demand_factor * (
        scenario.demand_factor * (1 - scenario.elasticity * price_fraction) + reach
    )))
    people_effect = sqrt(decision.people) - sqrt(2)
    operations_effect = sqrt(decision.operations) - sqrt(2)
    capacity = max(1, round(
        BASE_CAPACITY * scenario.capacity_factor + 380 * people_effect + 920 * operations_effect
    ))
    units_sold = min(demand, capacity)
    fill_rate = round(100 * units_sold / demand, 2)
    utilization = units_sold / capacity
    morale = round(float(np.clip(
        76 + scenario.morale_shift + 4 * people_effect + 1.8 * operations_effect
        - 22 * max(0, utilization - 0.90), 0, 100
    )), 2)

    unit_cost = round((BASE_UNIT_COST * scenario.cost_factor - 7 * operations_effect) * cost_factor, 2)
    revenue = round(units_sold * price, 2)
    cost_of_goods = round(units_sold * unit_cost, 2)
    gross_profit = round(revenue - cost_of_goods, 2)
    operating_expenses = round(FIXED_COST + LAKH * (decision.marketing + decision.people + decision.operations), 2)
    operating_profit = round(gross_profit - operating_expenses, 2)
    margin = round(100 * operating_profit / revenue, 2)
    working_capital_change = round(0.08 * (revenue - PRIOR_REVENUE), 2)
    cash = round(OPENING_CASH + operating_profit - working_capital_change, 2)
    return Outcome(price, demand, capacity, units_sold, revenue, unit_cost,
                   cost_of_goods, gross_profit, operating_expenses, operating_profit,
                   margin, working_capital_change, cash, fill_rate, morale)


def sensitivity(scenario: Scenario, decision: Decision) -> dict[str, Outcome]:
    return {
        "Downside": simulate(scenario, decision, demand_factor=0.92, cost_factor=1.06),
        "Central": simulate(scenario, decision),
        "Upside": simulate(scenario, decision, demand_factor=1.08, cost_factor=0.94),
    }
