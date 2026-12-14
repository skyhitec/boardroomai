"""Matched assessment items and transparent, deterministic debrief scoring."""

from dataclasses import dataclass, replace

from boardroomai.simulation import Decision, Outcome, Scenario, sensitivity, simulate

OBJECTIVES = (
    "Compute contribution per unit and distinguish operating profit from cash.",
    "Predict the direction and approximate magnitude of a demand response to price.",
    "Explain how diminishing returns affect the next unit of marketing spend.",
    "Calculate fill rate and identify when capacity constrains sales.",
    "Evaluate workforce spending against both morale and operating costs.",
    "Defend a policy with KPI evidence, a downside guardrail and a testable revision.",
)


@dataclass(frozen=True)
class Question:
    concept: str
    prompt: str
    choices: tuple[str, str, str]
    correct: int
    explanation: str


PRE = (
    Question("Unit economics", "A bag sells for ₹550 and variable cost is ₹310. What is its unit contribution?",
             ("₹310", "₹240", "₹860"), 1, "Subtract variable cost from selling price: 550 − 310 = 240."),
    Question("Price elasticity", "With elasticity 2.0, what baseline demand change follows a 5% price cut?",
             ("About +10%", "About −10%", "About +2.5%"), 0, "Multiply the price change by negative elasticity: −2.0 × −5% = +10%."),
    Question("Marketing allocation", "A campaign has diminishing returns. What happens when you double its budget?",
             ("Incremental demand always doubles", "Incremental demand disappears", "Incremental demand grows by less than double"), 2,
             "Each additional rupee buys less incremental demand as spending rises."),
    Question("Capacity and service", "You receive orders for 12,500 bags and capacity is 10,000. What is fill rate?",
             ("100%", "80%", "125%"), 1, "Fill rate is 10,000 fulfilled orders divided by 12,500 orders received."),
    Question("People management", "The plant is operating close to its limit. If training adds capacity but raises expense, what should you track?",
             ("List price alone", "Demand alone", "Morale, fill rate and operating profit"), 2,
             "Track the workforce and capacity benefits against the cost of delivering them."),
    Question("Strategic trade-offs", "A discount raises forecast units sold but lowers closing cash. What is the next decision test?",
             ("Compare against hold steady and a cash floor", "Choose whichever policy sells more", "Ignore the cash effect"), 0,
             "A reference policy and a liquidity threshold make the trade-off observable."),
)

POST = (
    Question("Unit economics", "After repricing, a bag sells for ₹510 and its variable cost is ₹300. What is unit contribution?",
             ("₹810", "₹300", "₹210"), 2, "Each bag contributes 510 − 300 = ₹210 toward fixed costs and profit."),
    Question("Price elasticity", "With elasticity 1.5, what baseline demand change follows a 4% price increase?",
             ("About −6%", "About +6%", "About −1.5%"), 0, "The linear model uses −1.5 × 4% = −6% demand before other effects."),
    Question("Marketing allocation", "Two distributors already receive heavy promotion. What evidence supports the next marketing rupee?",
             ("Total historical spend", "Incremental contribution attributable to the spend", "The total number of distributor accounts"), 1,
             "Compare the extra contribution from the next rupee with its cost and alternatives."),
    Question("Capacity and service", "The case produces 16,000 orders but the plant can serve 12,000. What is fill rate?",
             ("75%", "100%", "133%"), 0, "12,000 fulfilled orders divided by 16,000 total orders gives 75%."),
    Question("People management", "A retention programme improves modeled morale but reduces operating profit. What evidence would support it?",
             ("A higher list price", "The largest available training budget", "A meaningful service or morale gain within the profit guardrail"), 2,
             "Judge the benefits against the cost and a defined minimum profit or cash condition."),
    Question("Strategic trade-offs", "A policy clears your cash floor in the central case but misses it in the downside. What should the board do?",
             ("Set the downside aside", "Test a smaller commitment or define an explicit contingency", "Declare the downside certain"), 1,
             "A stress case helps choose a contingency or commitment size. It carries no assigned probability."),
)

KPI = {
    "operating_profit": "Operating profit", "cash": "Closing cash", "margin": "Operating margin",
    "units_sold": "Units sold", "fill_rate": "Order fill rate", "morale": "Morale index",
}
DIRECTIONS = ("Higher", "Lower", "Unchanged")
STRESS_CHOICES = ("Demand −8%, unit cost +6%", "Price −8%, fixed cost +6%", "Capacity −8%, marketing budget +6%")
LEVERS = {
    "price_change": ("Price change (%)", -12, 15), "marketing": ("Marketing (₹ lakh)", 2, 14),
    "people": ("People (₹ lakh)", 0, 8), "operations": ("Operations (₹ lakh)", 0, 10),
}
RUBRIC = (
    ("KPI evidence", "1 for selecting a KPI and 1 for correctly identifying its movement against hold steady."),
    ("Trade-off evidence", "1 for selecting a distinct KPI and 1 for correctly identifying its movement."),
    ("Downside reasoning", "1 for identifying the stressed inputs and 1 for correctly comparing downside cash with your floor."),
    ("Decision revision", "1 for proposing a changed lever and 1 for correctly predicting the direction of its effect on your primary KPI."),
)


def score_quiz(questions: tuple[Question, ...], answers: tuple[int, ...]) -> int:
    if len(questions) != len(answers) or any(answer not in (0, 1, 2) for answer in answers):
        raise ValueError("Answer every question with one listed option.")
    return sum(answer == question.correct for question, answer in zip(questions, answers))


def direction(actual: float, compared_with: float) -> str:
    if actual > compared_with:
        return "Higher"
    if actual < compared_with:
        return "Lower"
    return "Unchanged"


@dataclass(frozen=True)
class Reflection:
    primary: str
    primary_change: str
    tradeoff: str
    tradeoff_change: str
    shock: str
    cash_floor: int
    meets_floor: bool
    lever: str
    alternative_value: int
    prediction: str
    journal: str


@dataclass(frozen=True)
class Debrief:
    scores: tuple[int, int, int, int]
    primary_change: str
    tradeoff_change: str
    downside_cash: float
    meets_floor: bool
    alternative_change: str


def debrief(case: Scenario, decision: Decision, actual: Outcome, reflection: Reflection) -> Debrief:
    ref = simulate(case, Decision())
    alternative = replace(decision, **{reflection.lever: reflection.alternative_value})
    alternative_outcome = simulate(case, alternative)
    primary = direction(getattr(actual, reflection.primary), getattr(ref, reflection.primary))
    tradeoff = direction(getattr(actual, reflection.tradeoff), getattr(ref, reflection.tradeoff))
    downside = sensitivity(case, decision)["Downside"]
    clears_floor = downside.cash >= reflection.cash_floor * 100_000
    revision = direction(getattr(alternative_outcome, reflection.primary), getattr(actual, reflection.primary))
    distinct = reflection.primary != reflection.tradeoff
    changed = alternative != decision
    return Debrief((
        1 + int(reflection.primary_change == primary),
        int(distinct) + int(distinct and reflection.tradeoff_change == tradeoff),
        int(reflection.shock == STRESS_CHOICES[0]) + int(reflection.meets_floor == clears_floor),
        int(changed) + int(changed and reflection.prediction == revision),
    ), primary, tradeoff, downside.cash, clears_floor, revision)
