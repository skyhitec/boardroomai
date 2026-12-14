"""Coach one case attempt using scored evidence and Python outcomes."""

from dataclasses import asdict

from boardroomai.advisory import Advice, Provider, Turn, advisory_turn
from boardroomai.assessment import KPI, LEVERS, RUBRIC, Debrief, Reflection
from boardroomai.prompts import GROUNDING
from boardroomai.simulation import LAKH, Decision, Outcome, Scenario, simulate

VERSION = "professor-v1"
SYSTEM = (
    "You are a management professor debriefing a student CEO. Start with the most actionable rubric gap, "
    "connect it to the committed policy and hold-steady result, and end with one testable follow-up. "
    "The rubric scores are final structured formative checks. Do not grade free text or infer learning gains. "
    + GROUNDING
)


def coach(case: Scenario, decision: Decision, actual: Outcome, reflection: Reflection,
          scored: Debrief, provider: Provider | None = None) -> Turn:
    primary = KPI[reflection.primary]
    weakest = min(range(4), key=scored.scores.__getitem__)
    next_steps = (
        f"Trace {primary.lower()} from the decision lever to the outcome. Compare it with hold steady before proposing the next policy.",
        f"Contrast {primary.lower()} with a distinct KPI. Explain who benefits and who carries the cost.",
        "Check the downside cash balance against your floor before making a commitment. Write a contingency if it falls short.",
        f"Change only {LEVERS[reflection.lever][0].lower()} and explain why you expect {primary.lower()} to move in the predicted direction.",
    )
    recommendation = next_steps[weakest] if min(scored.scores) < 2 else (
        "Repeat the experiment with a second crisis and explain which part of your original logic transfers."
    )
    fallback = Advice(
        recommendation=recommendation,
        reasoning=f"{primary} was {scored.primary_change.lower()} than the hold-steady reference. "
                  f"The downside leaves INR {scored.downside_cash / LAKH:,.2f} lakh, "
                  f"which {'meets' if scored.meets_floor else 'misses'} your INR {reflection.cash_floor} lakh cash floor.",
        uncertainty="The revised policy depends on the case's demand and cost assumptions. Stress outcomes carry no assigned probabilities.",
        assumptions="The feedback uses the committed quarter, the matched hold-steady benchmark and the structured reflection checks.",
        limitations="A faculty member can review your written reasoning. This formative feedback cannot establish learning gains.",
    )
    structured = asdict(reflection)
    structured.pop("journal")
    payload = {
        "case": asdict(case), "committed_decision": asdict(decision), "structured_reflection": structured,
        "python_outcome": actual.as_dict(), "python_hold_steady": simulate(case, Decision()).as_dict(),
        "python_verified_debrief": asdict(scored), "rubric": dict(RUBRIC),
    }
    return advisory_turn("AI Professor", VERSION, SYSTEM, payload, fallback, provider)
