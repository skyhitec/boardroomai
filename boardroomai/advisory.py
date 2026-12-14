"""Executive advice, transparent provenance and an opt-in Groq adapter."""

import json
import os
from dataclasses import asdict, dataclass, field
from operator import add
from pathlib import Path
from typing import Annotated, Protocol, TypedDict

from dotenv import dotenv_values
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field

from boardroomai.prompts import BOARD_VERSION, ROLE_FOCUS, SYNTHESIS, executive_prompt, payload_text
from boardroomai.simulation import LAKH, Decision, Outcome, Scenario, sensitivity, simulate

DEFAULT_MODEL = "openai/gpt-oss-20b"
OFFLINE = "Offline demo · Simulated"
FALLBACK = "Offline fallback · Simulated"
FOCUSES = ("Whole plan", "Demand versus margin", "Service and workforce", "Cash downside")
CHAIR = "Board synthesis"


class Advice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    recommendation: str = Field(min_length=1, max_length=550)
    reasoning: str = Field(min_length=1, max_length=550)
    uncertainty: str = Field(min_length=1, max_length=550)
    assumptions: str = Field(min_length=1, max_length=550)
    limitations: str = Field(min_length=1, max_length=550)


@dataclass(frozen=True)
class Settings:
    live_enabled: bool = False
    api_key: str = field(default="", repr=False)
    model: str = DEFAULT_MODEL

    @property
    def available(self) -> bool:
        return self.live_enabled and bool(self.api_key)


def settings_from_env(secrets: dict | None = None) -> Settings:
    local = dotenv_values(Path(__file__).resolve().parents[1] / ".env", interpolate=False)
    values = {**local, **(secrets or {}), **os.environ}
    return Settings(
        live_enabled=str(values.get("BOARDROOM_ENABLE_LIVE") or "").strip().lower() == "true",
        api_key=(values.get("GROQ_API_KEY") or "").strip(),
        model=(values.get("GROQ_MODEL") or "").strip() or DEFAULT_MODEL,
    )


class Provider(Protocol):
    model: str

    def generate(self, system: str, payload: str) -> Advice: ...


class GroqProvider:
    def __init__(self, settings: Settings):
        if not settings.available:
            raise ValueError("Live advice is disabled.")
        from langchain_groq import ChatGroq

        self.model = settings.model
        self.client = ChatGroq(model=self.model, api_key=settings.api_key, temperature=0.2,
                               timeout=12, max_retries=0, max_tokens=1_400,
                               reasoning_effort="low").with_structured_output(Advice, method="json_schema")

    def generate(self, system: str, payload: str) -> Advice:
        with tracing_context(enabled=False):
            return Advice.model_validate(self.client.invoke([("system", system), ("human", payload)]))


@dataclass(frozen=True)
class Audit:
    role: str
    version: str
    model: str | None
    status: str
    system_message: str
    user_message: str


@dataclass(frozen=True)
class Turn:
    advice: Advice
    audit: Audit


def advisory_turn(role: str, version: str, system: str, payload: dict,
                  fallback: Advice, provider: Provider | None) -> Turn:
    message = payload_text(payload)
    model = provider.model if provider else None
    status = OFFLINE
    advice = fallback
    if provider:
        try:
            advice = Advice.model_validate(provider.generate(system, message))
            status = "Live Groq"
        except Exception:
            # Provider errors can contain request details. Keep them out of the UI and audit.
            status = FALLBACK
    return Turn(advice, Audit(role, version, model, status, system, message))


def audit_json(turns: tuple[Turn, ...]) -> str:
    return json.dumps([asdict(turn.audit) for turn in turns], ensure_ascii=False, indent=2)


@dataclass(frozen=True)
class BoardContext:
    case: Scenario
    draft: Decision
    focus: str
    candidate: Outcome
    benchmark: Outcome
    downside: Outcome

    @classmethod
    def build(cls, case: Scenario, draft: Decision, focus: str):
        if focus not in FOCUSES:
            raise ValueError("Select a supported discussion focus.")
        bands = sensitivity(case, draft)
        return cls(case, draft, focus, bands["Central"], simulate(case, Decision()), bands["Downside"])

    def payload(self) -> dict:
        return {
            "case": asdict(self.case), "ceo_question_focus": self.focus,
            "decision_price_percent_and_spend_in_inr_lakh": asdict(self.draft),
            "python_draft_results_in_inr": self.candidate.as_dict(),
            "python_hold_steady_in_inr": self.benchmark.as_dict(),
            "python_downside_in_inr": self.downside.as_dict(),
            "downside_assumption": "8% lower demand and 6% higher unit cost, with no assigned probability.",
        }


def executive_demo(role: str, context: BoardContext) -> Advice:
    current, base = context.candidate, context.benchmark
    if role == "CFO":
        change = current.operating_profit - base.operating_profit
        sign = "+" if change > 0 else "−" if change < 0 else ""
        return Advice(
            recommendation="Test a smaller commitment and set a closing-cash floor." if change < 0 else
            "Use hold steady as a hurdle and check if the draft's cash buffer survives the downside.",
            reasoning=f"Operating profit changes by {sign}₹{abs(change) / LAKH:,.2f} lakh against hold steady. "
                      f"The downside closes with ₹{context.downside.cash / LAKH:,.2f} lakh cash.",
            uncertainty="A weaker demand response or higher costs could offset the contribution earned on extra units.",
            assumptions="Fixed operating cost is constant and the working-capital adjustment is tied to revenue movement.",
            limitations="The quarter excludes debt, taxes and capital investment. Closing cash does not measure intra-quarter liquidity.",
        )
    if role == "CMO":
        return Advice(
            recommendation="Compare the draft with a small pricing or targeting change and keep track of actual units sold.",
            reasoning=f"Draft demand is {current.demand:,} units versus {base.demand:,} at hold steady. "
                      f"The draft converts this to {current.units_sold:,} sales with its available capacity.",
            uncertainty="Real customers may react differently to price and your competitor may change its offer again.",
            assumptions=f"The case assumes price elasticity of {context.case.elasticity:g} and diminishing returns from higher marketing spend.",
            limitations="One product and aggregate customers stand in for segments, channels and retention effects.",
        )
    if role == "CHRO":
        return Advice(
            recommendation="Treat morale as an objective and compare targeted people investment with the current budget.",
            reasoning=f"The draft's morale index is {current.morale:.1f} versus {base.morale:.1f} at hold steady. "
                      "Training supports both morale and capacity, while high utilization adds workload pressure.",
            uncertainty="Training uptake and the speed of any retention response are uncertain in a real workplace.",
            assumptions="People spending has diminishing returns and plant utilization above 90% reduces modeled morale.",
            limitations="The index is a teaching proxy. It does not measure employee sentiment or forecast turnover.",
        )
    return Advice(
        recommendation="Compare a capacity investment before increasing demand." if current.demand > current.capacity else
        "Check whether the spare capacity justifies further process spending under the downside.",
        reasoning=f"The draft has {current.demand:,} orders and {current.capacity:,} units of capacity, "
                  f"producing a {current.fill_rate:.1f}% order fill rate.",
        uncertainty="The timing of bottleneck recovery and the availability of inputs are unknown outside the case.",
        assumptions="Units sold are capped by capacity and process spending affects throughput and variable cost.",
        limitations="The model omits inventory carry-over, lead times and product mix.",
    )


def synthesis_demo(context: BoardContext) -> Advice:
    test = {
        "Whole plan": "Change one lever and compare operating profit and fill rate with both the draft and hold steady.",
        "Demand versus margin": "Hold the budgets constant, change the price and compare margin, demand and sales.",
        "Service and workforce": "Change people or operations spending in isolation and compare fill rate and morale.",
        "Cash downside": "Set a minimum closing cash balance and test whether a lower-spend alternative remains above it.",
    }[context.focus]
    return Advice(
        recommendation=test,
        reasoning="The CMO wants to protect demand. The CFO wants to protect contribution and cash. The COO asks whether extra orders can actually ship, while the CHRO flags the workload implied by running close to capacity.",
        uncertainty="The preferred policy can change if demand responsiveness, input cost, or the speed of a capacity recovery differs from the case assumptions.",
        assumptions="The recommendations compare single-quarter interventions under the same starting shock.",
        limitations="The board views are classroom advice. The simulation cannot resolve longer-term positioning or employee effects.",
    )


class BoardState(TypedDict, total=False):
    context: BoardContext
    executives: Annotated[list[Turn], add]
    synthesis: Turn


def consult_executive(role: str, context: BoardContext, provider: Provider | None = None) -> Turn:
    return advisory_turn(role, BOARD_VERSION, executive_prompt(role), context.payload(),
                         executive_demo(role, context), provider)


def consult_board(context: BoardContext, provider: Provider | None = None) -> tuple[Turn, ...]:
    graph = StateGraph(BoardState)

    def perspective(role: str):
        def run(state: BoardState) -> dict:
            return {"executives": [consult_executive(role, state["context"], provider)]}

        return run

    def chair(state: BoardState) -> dict:
        context = state["context"]
        claims = {turn.audit.role: turn.advice.model_dump() for turn in state["executives"]}
        turn = advisory_turn(CHAIR, BOARD_VERSION, SYNTHESIS,
                             {**context.payload(), "executive_positions": claims}, synthesis_demo(context), provider)
        return {"synthesis": turn}

    for role in ROLE_FOCUS:
        graph.add_node(role, perspective(role))
        graph.add_edge(START, role)
    graph.add_node("chair", chair)
    graph.add_edge(list(ROLE_FOCUS), "chair")
    graph.add_edge("chair", END)
    with tracing_context(enabled=False):
        result = graph.compile().invoke({"context": context})
    ordered = {turn.audit.role: turn for turn in result["executives"]}
    return (*[ordered[role] for role in ROLE_FOCUS], result["synthesis"])
