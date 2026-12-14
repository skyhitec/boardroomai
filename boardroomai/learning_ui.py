"""Student learning and faculty facilitation views."""

import pandas as pd
import streamlit as st

from boardroomai.advisory import Provider, Turn, audit_json
from boardroomai.assessment import (
    DIRECTIONS, KPI, LEVERS, OBJECTIVES, POST, PRE, RUBRIC, STRESS_CHOICES,
    Reflection, debrief, score_quiz,
)
from boardroomai.professor import coach
from boardroomai.report import learning_report
from boardroomai.simulation import LAKH, Decision, Scenario, scenarios, simulate

LEARNING = "Learning lab"
FACULTY = "Faculty guide"
STAGES = ("Pre-test", "Post-test", "Case debrief")
AGENDA = (
    ("0–7 min", "Brief the case and administer the pre-test before any simulation."),
    ("7–20 min", "Teams set a draft, consult two opposing executive views and choose a KPI guardrail."),
    ("20–33 min", "Commit, compare with hold steady, then replay with one changed lever."),
    ("33–43 min", "Debrief the risk, decision logic and transfer to another case."),
    ("43–50 min", "Complete the post-test and export a report for faculty review."),
)


def objectives() -> None:
    for item in OBJECTIVES:
        st.markdown(f"- {item}")


def rubric() -> None:
    st.dataframe(pd.DataFrame(RUBRIC, columns=["Criterion", "Scoring · 0–2 points each"]), hide_index=True)
    st.caption("0 points if neither check is met. Open-text reasoning is available for faculty review.")


def show_turn(turn: Turn) -> None:
    label = turn.audit.status
    if label == "Live Groq":
        label = f"{label} · {turn.audit.model}"
    st.caption(label)
    st.text(turn.advice.recommendation)
    with st.expander(f"Reasoning and assumptions · {turn.audit.role}"):
        for element in ("reasoning", "uncertainty", "assumptions", "limitations"):
            st.markdown(f"**{element.capitalize()}**")
            st.text(getattr(turn.advice, element))


def quiz_form(stage: str) -> None:
    state = st.session_state
    pre, post = state.quizzes.get("Pre-test"), state.quizzes.get("Post-test")
    questions = PRE if stage == "Pre-test" else POST
    response = state.quizzes.get(stage)
    if stage == "Post-test" and (not pre or not any(state.rounds.values())):
        st.info("Complete the pre-test and commit a quarter policy to unlock the post-test.")
        return
    if response:
        st.metric(stage, f"{score_quiz(questions, response)}/{len(questions)}")
        if stage == "Pre-test" and state.get("pre_after_attempt"):
            st.caption("Completed after a case attempt. Record this timing when comparing scores.")
        if post:
            if stage == "Post-test":
                st.caption(f"Score change: {score_quiz(POST, post) - score_quiz(PRE, pre):+d} of 6 items. These scores are formative.")
            for question, answer in zip(questions, response):
                with st.expander(question.concept):
                    st.write(f"Your answer · {question.choices[answer]}")
                    st.write(f"Expected answer · {question.choices[question.correct]}")
                    st.write(question.explanation)
        return
    st.caption("Choose one answer per item. Item explanations appear after the post-test.")
    if stage == "Pre-test" and any(state.rounds.values()):
        st.info("You have already run a simulation. The report will record this pre-test as completed after an attempt.")
    with st.form(f"quiz_{stage}"):
        answers = [st.radio(f"{index + 1}. {question.prompt}", [0, 1, 2], index=None,
                            format_func=lambda choice, q=question: q.choices[choice], key=f"quiz_{stage}_{index}")
                   for index, question in enumerate(questions)]
        if st.form_submit_button(f"Submit {stage.lower()}", type="primary"):
            if None in answers:
                st.error("Choose an answer for all six items.")
            else:
                state.quizzes[stage] = tuple(answers)
                if stage == "Pre-test":
                    state.pre_after_attempt = any(state.rounds.values())
                st.rerun()


def new_reflection(case: Scenario, item) -> None:
    state = st.session_state
    prefix = f"reflect_{case.id}_{item.number}"
    st.subheader("Evaluate the decision", anchor=False)
    st.caption("Use the committed results and sensitivity table. Compare directions at model precision.")
    lever = st.selectbox("Which one lever would you change next?", list(LEVERS), key=f"{prefix}_lever",
                         format_func=lambda field: LEVERS[field][0])
    label, lower, upper = LEVERS[lever]
    with st.form(prefix):
        left, right = st.columns(2)
        primary = left.selectbox("Primary KPI", list(KPI), format_func=KPI.__getitem__)
        primary_change = left.radio("Primary KPI versus hold steady", DIRECTIONS, index=None)
        tradeoff = right.selectbox("Other KPI affected", list(KPI), index=4, format_func=KPI.__getitem__)
        tradeoff_change = right.radio("Other KPI versus hold steady", DIRECTIONS, index=None)
        shock = st.selectbox("Which conditions did the downside change?", STRESS_CHOICES, index=None)
        cash_floor = st.number_input("Your minimum closing cash (₹ lakh)", 0, 75, 30)
        clears = st.radio("Does the downside meet your cash floor?", ("Yes", "No"), index=None, horizontal=True)
        next_value = st.number_input(f"Alternative {label.lower()}", lower, upper,
                                     int(getattr(item.decision, lever)), key=f"{prefix}_value_{lever}")
        prediction = st.radio("Primary KPI under the alternative versus your committed decision", DIRECTIONS, index=None)
        journal = st.text_area("What trade-off did you accept? Which assumption would you validate first?",
                               max_chars=1_500, help="Avoid names and personal details. This text stays in the session and your report.")
        if st.form_submit_button("Score reflection", type="primary"):
            if None in (primary_change, tradeoff_change, shock, clears, prediction):
                st.error("Complete the evidence, downside and prediction selections.")
            else:
                state.reflections[(case.id, item.number)] = Reflection(
                    primary, primary_change, tradeoff, tradeoff_change, shock,
                    cash_floor, clears == "Yes", lever, next_value, prediction, journal.strip(),
                )
                st.rerun()


def reflection_view(case: Scenario, provider: Provider | None) -> None:
    state = st.session_state
    rounds = state.rounds.get(case.id, [])
    if not rounds:
        st.info("Commit a decision in the CEO dashboard to reflect on this case.")
        return
    number = st.selectbox("Debrief attempt", [item.number for item in rounds], index=len(rounds) - 1,
                          format_func=lambda n: f"Attempt {n}", key=f"learning_round_{case.id}")
    item = rounds[number - 1]
    with st.expander("Scoring rubric", expanded=False):
        rubric()
    reflection = state.reflections.get((case.id, number))
    if reflection is None:
        new_reflection(case, item)
        return
    scored = debrief(case, item.decision, item.outcome, reflection)
    st.metric("Structured reflection", f"{sum(scored.scores)}/8")
    for (title, _), score in zip(RUBRIC, scored.scores):
        st.write(f"{title} · {score}/2")
    st.write(f"{KPI[reflection.primary]} was {scored.primary_change.lower()} and {KPI[reflection.tradeoff].lower()} "
             f"was {scored.tradeoff_change.lower()} than hold steady. Your alternative makes the primary KPI "
             f"{scored.alternative_change.lower()} than the committed decision.")
    st.write(f"Downside cash · ₹{scored.downside_cash / LAKH:,.2f} lakh against your ₹{reflection.cash_floor} lakh floor.")
    if reflection.journal:
        with st.expander("Your reflection journal"):
            st.text(reflection.journal)
    st.subheader("AI Professor", anchor=False)
    feedback_key = (case.id, number, provider.model if provider else None)
    if st.button("Get professor feedback"):
        with st.spinner("Preparing case feedback…"):
            state.feedback[feedback_key] = coach(case, item.decision, item.outcome, reflection, scored, provider)
    feedback = state.feedback.get(feedback_key)
    if feedback:
        show_turn(feedback)
        st.download_button("Download professor prompt log", audit_json((feedback,)),
                           "boardroom-professor-prompt.json", "application/json")
    pre = state.quizzes.get("Pre-test")
    post = state.quizzes.get("Post-test")
    pre_summary = f"{score_quiz(PRE, pre)}/6" if pre else "pending"
    if pre and state.get("pre_after_attempt"):
        pre_summary += " (after first attempt)"
    post_summary = f"{score_quiz(POST, post)}/6" if post else "pending"
    report = learning_report(case, number, item.decision, item.outcome, reflection, scored, pre_summary, post_summary, feedback)
    st.download_button("Download learning report", report, f"boardroom-{case.id}-attempt-{number}.html", "text/html")


def learning_view(case: Scenario, provider: Provider | None) -> None:
    st.title(LEARNING, anchor=False)
    st.caption(f"{case.title} · Session work is available until this browser session ends. Download a report to keep it.")
    state = st.session_state
    for key in ("quizzes", "reflections", "feedback"):
        state.setdefault(key, {})
    stage = st.radio("Learning activity", STAGES, horizontal=True, key="learning_stage")
    if stage == "Case debrief":
        reflection_view(case, provider)
    else:
        quiz_form(stage)
    with st.expander("Learning objectives"):
        objectives()


def faculty_view(case: Scenario) -> None:
    st.title(FACULTY, anchor=False)
    st.write("Facilitate a 50-minute MBA or BBA case discussion. Teams can share a device or compare their exported reports in class.")
    for span, instruction in AGENDA:
        st.markdown(f"**{span}** · {instruction}")
    with st.expander("Learning objectives and rubric"):
        objectives()
        rubric()
    st.subheader("Compare teaching policies", anchor=False)
    options = {item.id: item for item in scenarios()}
    case_id = st.selectbox("Facilitation case", list(options), index=list(options).index(case.id),
                           format_func=lambda value: options[value].title)
    selected = options[case_id]
    policies = {"Hold steady": Decision(), "Lean spending": Decision(3, 4, 1, 1),
                "Demand recovery": Decision(-8, 9, 2, 3), "Service and people": Decision(0, 5, 5, 8)}
    st.caption("Illustrative policies for discussion. Ask teams to choose their own objective and minimum acceptable KPI.")
    comparison = []
    for name, decision in policies.items():
        result = simulate(selected, decision)
        comparison.append({"Policy": name, "Price change (%)": decision.price_change, "Marketing (₹ lakh)": decision.marketing,
                           "People (₹ lakh)": decision.people, "Operations (₹ lakh)": decision.operations,
                           "Profit (₹ lakh)": round(result.operating_profit / LAKH, 2),
                           "Cash (₹ lakh)": round(result.cash / LAKH, 2), "Fill rate (%)": result.fill_rate,
                           "Morale index": result.morale})
    frame = pd.DataFrame(comparison)
    st.dataframe(frame, hide_index=True)
    st.download_button("Download faculty policy comparison", frame.to_csv(index=False),
                       f"boardroom-faculty-{case_id}.csv", "text/csv")
    with st.expander("Facilitator answer keys"):
        for title, questions in (("Pre-test", PRE), ("Post-test", POST)):
            st.markdown(f"**{title}**")
            for question in questions:
                st.write(f"{question.concept} · {question.choices[question.correct]} · {question.explanation}")
        st.caption("This facilitation view is available to anyone in the app. Administer quizzes separately for proctored use.")
