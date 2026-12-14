"""Streamlit session and views for the CEO experience."""

from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from boardroomai.advisory import (
    CHAIR, FOCUSES, OFFLINE, ROLE_FOCUS, BoardContext, GroqProvider,
    audit_json, consult_board, consult_executive, settings_from_env,
)
from boardroomai.learning_ui import FACULTY, LEARNING, faculty_view, learning_view, show_turn
from boardroomai.simulation import (
    BASE_PRICE, LAKH, OPENING_CASH, Decision, Outcome, Scenario,
    history, scenarios, sensitivity, simulate,
)

HOME = "Overview"
DASH = "CEO dashboard"
BOARD = "Boardroom"
RESULTS = "Quarter results"
GREEN = "#0b735b"
SLATE = "#566f67"
ASSUMPTIONS = """The model covers a single quarter in a fictional, single-product business.
Meridian opens with ₹33 lakh cash, a ₹549 list price and ₹19 lakh fixed operating cost.

- **Demand** uses a linear price response and diminishing marketing returns. The case sets the starting demand multiplier and price elasticity.
- **Supply** starts at 15,500 units before the case shock. People and operations spend add capacity with diminishing returns. Units sold are the lower of demand and capacity.
- **People** spend supports morale. High plant utilization reduces it. The 0–100 index is a classroom proxy.
- **Cash** is opening cash plus operating profit minus an 8% working-capital change on the revenue movement from last quarter. Taxes, financing and capital investment are excluded.
- **Sensitivity** changes underlying demand by ±8% and unit cost by ∓6%. These are teaching what-ifs without assigned probabilities.
"""


@dataclass(frozen=True)
class Round:
    number: int
    decision: Decision
    outcome: Outcome


@dataclass(frozen=True)
class Metric:
    field: str
    label: str
    units: str

    def display(self, value: float, *, delta: bool = False) -> str:
        sign = "+" if delta and value > 0 else "-" if value < 0 else ""
        if self.units == "money":
            return f"{sign}₹{abs(value) / LAKH:,.2f}L"
        if self.units == "units":
            return f"{sign}{abs(value):,.0f}"
        suffix = " pp" if delta and self.units == "%" else self.units
        return f"{sign}{abs(value):.1f}{suffix}"


METRICS = (
    Metric("revenue", "Revenue", "money"), Metric("operating_profit", "Operating profit", "money"),
    Metric("cash", "Closing cash", "money"), Metric("fill_rate", "Order fill rate", "%"),
    Metric("margin", "Operating margin", "%"), Metric("units_sold", "Units sold", "units"),
    Metric("morale", "Morale index", ""),
)


def navigate(page: str, case_id: str | None = None) -> None:
    st.session_state.nav = page
    if case_id:
        st.session_state.case_id = case_id


def open_learning(stage: str, case_id: str | None = None, number: int | None = None) -> None:
    st.session_state.learning_stage = stage
    if case_id and number:
        st.session_state[f"learning_round_{case_id}"] = number
    navigate(LEARNING)


def get_draft(case: Scenario) -> Decision:
    return st.session_state.drafts.get(case.id, Decision())


def update_draft(case: Scenario, field: str, key: str) -> None:
    data = asdict(get_draft(case))
    data[field] = st.session_state[key]
    st.session_state.drafts[case.id] = Decision(**data)


def commit(case: Scenario) -> None:
    rounds = st.session_state.rounds.setdefault(case.id, [])
    decision = get_draft(case)
    item = Round(len(rounds) + 1, decision, simulate(case, decision))
    rounds.append(item)
    st.session_state[f"view_round_{case.id}"] = item.number
    navigate(RESULTS)


def section(label: str, title: str, description: str = "") -> None:
    # Section labels are static application strings or checked-in case metadata.
    st.html(f'<div class="eyebrow">{label}</div>')
    st.title(title, anchor=False)
    if description:
        st.write(description)


def overview(live: bool) -> None:
    flagship = scenarios()[0]
    st.html(f"""
    <section class="hero" aria-label="BoardroomAI introduction">
      <div><div class="eyebrow">BoardroomAI · CEO simulation</div>
        <h1>Learn business<br>by running one.</h1>
        <p>Take the CEO seat at Meridian Roasters. Set company policy, weigh competing priorities and see the consequences of your decisions.</p>
      </div>
      <div class="hero-case"><div class="eyebrow">Featured case</div><strong>{flagship.title}</strong>
        <dl><div><dt>Competitor discount</dt><dd>15%</dd></div>
        <div><dt>Opening cash</dt><dd>₹{OPENING_CASH / LAKH:,.0f} lakh</dd></div>
        <div><dt>Decision horizon</dt><dd>One quarter</dd></div></dl>
      </div>
    </section>""")
    st.caption("Live advisory enabled · Fictional business simulation" if live else OFFLINE)
    with st.container(horizontal=True):
        st.button("Start The Price War", type="primary", on_click=navigate, args=(DASH, flagship.id))
        st.button("Take the pre-test", on_click=open_learning, args=("Pre-test",))
    st.header("Case library", anchor=False)
    for column, case in zip(st.columns(len(scenarios())), scenarios()):
        with column, st.container(border=True):
            st.caption(case.category)
            st.subheader(case.title, anchor=False)
            st.write(case.mandate)
            st.button(f"Open {case.title}", key=f"open_{case.id}", on_click=navigate, args=(DASH, case.id))


def metric_row(outcome: Outcome, reference: Outcome | None = None) -> None:
    for column, metric in zip(st.columns(4), METRICS[:4]):
        value = getattr(outcome, metric.field)
        difference = None if reference is None else metric.display(value - getattr(reference, metric.field), delta=True)
        column.metric(metric.label, metric.display(value), delta=difference, border=True)


def chart(fig: go.Figure, y_title: str, *, key: str) -> None:
    fig.update_layout(
        height=300, margin=dict(l=16, r=12, t=12, b=18), yaxis_title=y_title,
        legend=dict(orientation="h", yanchor="bottom", y=1.02), hovermode="closest",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(fig, width="stretch", key=key, config={"displayModeBar": False})


def case_assumptions(case: Scenario) -> None:
    with st.expander("Model assumptions and units"):
        st.markdown(ASSUMPTIONS)
        st.write(f"{case.title} uses {case.demand_factor:.0%} of normal demand, elasticity {case.elasticity:.1f}, "
                 f"{case.cost_factor:.0%} of unit cost, {case.capacity_factor:.0%} of capacity and "
                 f"a {case.morale_shift:+d}-point morale shock.")
        st.caption("₹1 lakh = ₹100,000. pp = percentage points.")


def controls(case: Scenario) -> None:
    definitions = (
        ("price_change", "List price change (%)", -12, 15, "Against the ₹549 list price."),
        ("marketing", "Marketing budget (₹ lakh)", 2, 14, "Campaigns increase demand with diminishing returns."),
        ("people", "People investment (₹ lakh)", 0, 8, "Training and retention support morale and capacity."),
        ("operations", "Operations investment (₹ lakh)", 0, 10, "Process spending affects capacity and unit cost."),
    )
    for index, (field, label, lower, upper, help_text) in enumerate(definitions):
        if index % 2 == 0:
            columns = st.columns(2)
        key = f"dec_{case.id}_{field}"
        with columns[index % 2]:
            st.slider(label, lower, upper, value=int(getattr(get_draft(case), field)), key=key,
                      help=help_text, on_change=update_draft, args=(case, field, key))


def dashboard(case: Scenario) -> None:
    section("Meridian Roasters · CEO dashboard", case.title, case.brief)
    st.info(f"Board mandate · {case.mandate}")
    st.header("Hold-steady benchmark", anchor=False)
    st.caption("If current policy stays in place this quarter under the same crisis.")
    metric_row(simulate(case, Decision()))
    st.header("Set quarter policy", anchor=False)
    controls(case)
    draft = get_draft(case)
    st.caption(f"New list price ₹{BASE_PRICE * (1 + draft.price_change / 100):,.2f} · "
               f"Discretionary budget ₹{draft.marketing + draft.people + draft.operations:,.0f} lakh")
    main, secondary = st.columns(2)
    main.button("Commit and simulate", type="primary", on_click=commit, args=(case,))
    secondary.button("Consult the board", on_click=navigate, args=(BOARD,))
    with st.expander("Historical operating data"):
        frame = history()
        fig = go.Figure(go.Scatter(x=frame.quarter, y=frame.revenue_inr / LAKH, mode="lines+markers",
                                   line=dict(color=GREEN, width=3), name="Revenue"))
        chart(fig, "Revenue (₹ lakh)", key="history_chart")
        st.dataframe(frame, hide_index=True)
        st.download_button("Download synthetic history", frame.to_csv(index=False),
                           "meridian-synthetic-history.csv", "text/csv")
    case_assumptions(case)


def boardroom(case: Scenario, provider: GroqProvider | None) -> None:
    section("Executive advisory", "Convene the board", f"{case.title} · Review your draft with finance, marketing, people and operations.")
    st.caption(f"Live advisory · {provider.model}" if provider else OFFLINE)
    draft = get_draft(case)
    st.info(f"Draft policy · Price {draft.price_change:+g}% · Marketing ₹{draft.marketing:g}L · "
            f"People ₹{draft.people:g}L · Operations ₹{draft.operations:g}L")
    left, right = st.columns(2)
    focus = left.selectbox("Discussion focus", FOCUSES)
    audience = right.selectbox("Who to consult", ("Full board", *ROLE_FOCUS))
    key = (case.id, draft, focus, audience, provider.model if provider else None)
    if st.button("Run discussion", type="primary"):
        with st.spinner("Preparing the executive views…"):
            context = BoardContext.build(case, draft, focus)
            turns = consult_board(context, provider) if audience == "Full board" else (
                consult_executive(audience, context, provider),
            )
            st.session_state.board_discussions[case.id] = (key, turns)
    record = st.session_state.board_discussions.get(case.id)
    if record and record[0] == key:
        turns = record[1]
        executive_names = {"CFO": "Finance", "CMO": "Marketing", "CHRO": "People", "COO": "Operations"}
        for turn in turns:
            role = turn.audit.role
            with st.container(border=True):
                title = CHAIR if role == CHAIR else f"{role} · {executive_names[role]}"
                st.subheader(title, anchor=False)
                show_turn(turn)
        st.download_button("Download discussion prompt log", audit_json(turns),
                           "boardroom-discussion-prompts.json", "application/json")
    st.button("Return to CEO dashboard", on_click=navigate, args=(DASH,))


def explain_profit(item: Round, reference: Outcome, rounds: list[Round]) -> None:
    actual = item.outcome
    delta = actual.operating_profit - reference.operating_profit
    volume_effect = (actual.units_sold - reference.units_sold) * (reference.price - reference.unit_cost)
    price_effect = actual.units_sold * (actual.price - reference.price)
    cost_effect = actual.units_sold * (reference.unit_cost - actual.unit_cost)
    spend_effect = reference.operating_expenses - actual.operating_expenses
    with st.container(border=True):
        st.subheader("What moved operating profit?", anchor=False)
        st.caption("Against hold steady · Each amount shows the effect on quarterly profit.")
        effects = [("Units sold", volume_effect), ("Selling price", price_effect),
                   ("Unit cost", cost_effect), ("Budget change", spend_effect)]
        for column, (label, value) in zip(st.columns(4), effects):
            column.metric(label, f"{value / LAKH:+.2f}L" if abs(value) >= 0.005 else "0.00L")
        st.write(f"**Net change  {delta / LAKH:+.2f} lakh**  ·  Contribution per bag moved from "
                 f"₹{reference.price - reference.unit_cost:.2f} to ₹{actual.price - actual.unit_cost:.2f}.")
        if price_effect < 0 and volume_effect > 0:
            st.write("The discount applies to every bag sold. Did the extra bags earn enough to cover it?")
        with st.expander("How the calculation works"):
            st.write("Value extra units at the original contribution per bag. Apply the price and unit-cost "
                     "changes to all bags actually sold. Subtract any additional spending. Values round for display.")
    if item.number > 1:
        previous = rounds[item.number - 2]
        st.subheader("Compare your decisions", anchor=False)
        comparison = []
        for label, policy, outcome in (("Hold steady", Decision(), reference),
                                       (f"Attempt {previous.number}", previous.decision, previous.outcome),
                                       (f"Attempt {item.number}", item.decision, actual)):
            comparison.append({"Policy": label, "Price": f"{policy.price_change:+g}%",
                               "Budgets (₹L)": f"{policy.marketing:g} / {policy.people:g} / {policy.operations:g}",
                               "Bags sold": f"{outcome.units_sold:,}", "Profit (₹L)": f"{outcome.operating_profit / LAKH:.2f}",
                               "Fill rate": f"{outcome.fill_rate:.1f}%"})
        st.table(pd.DataFrame(comparison).set_index("Policy"))
        st.caption("Budgets in order of marketing, people and operations. All three policies face the same shock.")


def results(case: Scenario) -> None:
    section("Meridian Roasters · Quarter results", case.title)
    rounds = st.session_state.rounds.get(case.id, [])
    if not rounds:
        st.info("Commit a policy in the CEO dashboard to see the results for this case.")
        st.button("Set quarter policy", on_click=navigate, args=(DASH,))
        return

    number = st.selectbox("Committed attempt", [item.number for item in rounds], index=len(rounds) - 1,
                          format_func=lambda n: f"Attempt {n}", key=f"view_round_{case.id}")
    item = rounds[number - 1]
    actual = item.outcome
    reference = simulate(case, Decision())
    st.caption("Changes shown against the hold-steady policy under the same crisis.")
    metric_row(actual, reference)
    if actual.demand > actual.capacity:
        st.info(f"Capacity constrained sales. The plant could not fill {actual.demand - actual.units_sold:,} orders.")
    else:
        st.caption(f"The plant filled all modelled orders, with {actual.capacity - actual.units_sold:,} units of unused capacity.")
    explain_profit(item, reference, rounds)
    with st.expander("Committed policy"):
        st.write(f"Price {item.decision.price_change:+g}% · Marketing ₹{item.decision.marketing:g} lakh · "
                 f"People ₹{item.decision.people:g} lakh · Operations ₹{item.decision.operations:g} lakh")
    finance, operations = st.columns(2)
    with finance:
        st.header("Financial results", anchor=False)
        measures = ("Revenue", "Gross profit", "Operating profit", "Closing cash")
        fig = go.Figure()
        for label, outcome, color in (("Hold steady", reference, SLATE), ("Your decision", actual, GREEN)):
            fig.add_bar(name=label, x=measures, y=[outcome.revenue / LAKH, outcome.gross_profit / LAKH,
                        outcome.operating_profit / LAKH, outcome.cash / LAKH], marker_color=color)
        chart(fig, "₹ lakh", key="financial_chart")
    with operations:
        st.header("Operational results", anchor=False)
        fig = go.Figure()
        for label, outcome, color in (("Hold steady", reference, SLATE), ("Your decision", actual, GREEN)):
            fig.add_bar(name=label, x=["Demand", "Capacity", "Units sold"],
                        y=[outcome.demand, outcome.capacity, outcome.units_sold], marker_color=color)
        chart(fig, "Units", key="operations_chart")
    st.dataframe(pd.DataFrame([
        {"KPI": metric.label, "Hold steady": metric.display(getattr(reference, metric.field)),
         "Your decision": metric.display(getattr(actual, metric.field)),
         "Change": metric.display(getattr(actual, metric.field) - getattr(reference, metric.field), delta=True)}
        for metric in METRICS
    ]), hide_index=True)
    with st.expander("Sensitivity test"):
        st.caption("Downside: 8% weaker demand and 6% higher unit cost. Upside reverses both changes.")
        st.dataframe(pd.DataFrame([
            {"Assumption": name, "Operating profit (₹ lakh)": round(value.operating_profit / LAKH, 2),
             "Closing cash (₹ lakh)": round(value.cash / LAKH, 2), "Fill rate (%)": value.fill_rate}
            for name, value in sensitivity(case, item.decision).items()
        ]), hide_index=True)
    case_assumptions(case)
    next_step, replay = st.columns(2)
    next_step.button("Debrief this attempt", type="primary", on_click=open_learning,
                     args=("Case debrief", case.id, number))
    replay.button("Try another policy", on_click=navigate, args=(DASH,))


def run() -> None:
    stylesheet = Path(__file__).with_name("style.css").read_text(encoding="utf-8")
    st.html(f"<style>{stylesheet}</style>")
    state = st.session_state
    state.setdefault("case_id", scenarios()[0].id)
    state.setdefault("drafts", {})
    state.setdefault("rounds", {})
    state.setdefault("board_discussions", {})
    try:
        configured = {key: st.secrets[key] for key in ("BOARDROOM_ENABLE_LIVE", "GROQ_API_KEY", "GROQ_MODEL")
                      if key in st.secrets}
    except FileNotFoundError:
        configured = {}
    settings = settings_from_env(configured)
    with st.sidebar:
        st.html('<div class="brand"><span class="brand-mark" aria-hidden="true">B</span>BoardroomAI</div>')
        page = st.radio("Workspace", (HOME, DASH, BOARD, RESULTS, LEARNING, FACULTY), key="nav")
        st.divider()
        live = settings.available and st.toggle("Use live Groq advice", key="live_advice")
        st.caption(f"Live advisory · {settings.model}" if live else OFFLINE)
        st.caption("Meridian Roasters is fictional. Figures are synthetic and in Indian rupees.")
    case = next(item for item in scenarios() if item.id == state.case_id)
    if page == HOME:
        overview(live)
    elif page == DASH:
        dashboard(case)
    elif page == BOARD:
        boardroom(case, GroqProvider(settings) if live else None)
    elif page == LEARNING:
        learning_view(case, GroqProvider(settings) if live else None)
    elif page == FACULTY:
        faculty_view(case)
    else:
        results(case)
