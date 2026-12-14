"""Self-contained, printable learning report. All dynamic text is escaped."""

from html import escape

from boardroomai.advisory import Turn
from boardroomai.assessment import KPI, LEVERS, RUBRIC, Debrief, Reflection
from boardroomai.simulation import LAKH, Decision, Outcome, Scenario, simulate


def learning_report(case: Scenario, attempt: int, decision: Decision, actual: Outcome,
                    reflection: Reflection, scored: Debrief, pre_summary: str,
                    post_summary: str, professor: Turn | None) -> str:
    base = simulate(case, Decision())
    rows = []
    for value, label in {"revenue": "Revenue", **KPI}.items():
        left, right = getattr(base, value), getattr(actual, value)
        if value in ("revenue", "operating_profit", "cash"):
            before, after = f"₹{left / LAKH:,.2f} lakh", f"₹{right / LAKH:,.2f} lakh"
        elif value in ("margin", "fill_rate"):
            before, after = f"{left:.2f}%", f"{right:.2f}%"
        else:
            before, after = f"{left:,}", f"{right:,}"
        rows.append(f'<tr><th scope="row">{label}</th><td>{before}</td><td>{after}</td></tr>')
    rubric = "".join(f"<li>{label}: {score}/2. {rule}</li>" for (label, rule), score in zip(RUBRIC, scored.scores))
    feedback = "<p>Professor feedback has not been requested.</p>"
    if professor:
        model = f" · {professor.audit.model}" if professor.audit.model else ""
        feedback = f"<p>{escape(professor.audit.status + model)}</p>" + "".join(
            f"<p><strong>{key.title()}</strong> {escape(value)}</p>" for key, value in professor.advice.model_dump().items()
        )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>BoardroomAI learning report</title>
<style>
body{{font: 16px/1.55 system-ui,sans-serif;color:#142921;max-width:51rem;margin:2rem auto;padding:0 1rem}}
h1,h2{{line-height:1.15}} h2{{border-top:1px solid #aabcb4;padding-top:1rem}}
table{{width:100%;border-collapse:collapse}} th,td{{text-align:left;padding:.35rem .6rem;border-bottom:1px solid #d4ddd8}}
.journal{{white-space:pre-wrap;overflow-wrap:anywhere}} @media print{{body{{margin:0}} h2{{break-after:avoid}}}}
</style></head><body><main><p>BoardroomAI · Meridian Roasters</p><h1>Learning report</h1>
<p>{escape(case.title)} · Attempt {attempt} · Fictional single-quarter simulation</p>
<h2>CEO decision and outcomes</h2>
<p>Price {decision.price_change:+g}% · Marketing ₹{decision.marketing:g} lakh · People ₹{decision.people:g} lakh · Operations ₹{decision.operations:g} lakh</p>
<table><thead><tr><th scope="col">KPI</th><th scope="col">Hold steady</th><th scope="col">CEO policy</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<h2>Assessment and reflection</h2><p>Pre-test {escape(pre_summary)} · Post-test {escape(post_summary)}</p>
<p>Structured debrief {sum(scored.scores)}/8</p><ul>{rubric}</ul>
<p>{KPI[reflection.primary]} moved <strong>{scored.primary_change.lower()}</strong> and {KPI[reflection.tradeoff].lower()} moved <strong>{scored.tradeoff_change.lower()}</strong> relative to hold steady.</p>
<p>Downside closing cash was ₹{scored.downside_cash / LAKH:,.2f} lakh against a ₹{reflection.cash_floor} lakh floor. Changing {LEVERS[reflection.lever][0].lower()} to {reflection.alternative_value} makes {KPI[reflection.primary].lower()} {scored.alternative_change.lower()} than the committed attempt.</p>
<h3>Student journal</h3><p class="journal">{escape(reflection.journal) or 'No journal text entered.'}</p>
<h2>Professor feedback</h2>{feedback}
<p>Formative results from synthetic cases and a simplified model. The journal is available for instructor review.</p>
</main></body></html>"""
