#!/usr/bin/env python3
"""Generate a daily or weekly report from /Users/Shared/TradingDashboard/data.json.

Usage: generate_report.py daily | weekly
"""
import json
import os
import sys
import subprocess
from datetime import datetime, timedelta, date

DIR = "/Users/Shared/TradingDashboard"
DATA = os.path.join(DIR, "data.json")
REPORTS = os.path.join(DIR, "reports")
os.makedirs(REPORTS, exist_ok=True)


def load_state():
    if not os.path.exists(DATA):
        return {}
    with open(DATA) as f:
        return json.load(f)


def fmt_money(n):
    sign = "-" if n < 0 else ""
    return f"{sign}${abs(n):,.2f}"


def fmt_r(n):
    return f"{'+' if n >= 0 else ''}{n:.2f}R"


def trade_pnl(t):
    try:
        return float(t.get("pnl") or 0)
    except (TypeError, ValueError):
        return 0


def trade_r(t):
    try:
        return float(t.get("rMultiple") or 0)
    except (TypeError, ValueError):
        return 0


def setup_name(state, sid):
    for p in state.get("patterns", []):
        if p["id"] == sid:
            return p["name"]
    return "Unspecified"


def rule_text(state, rid):
    for r in state.get("rules", []):
        if r["id"] == rid:
            return r["text"]
    return "(deleted rule)"


def date_iter(start, end):
    d = start
    while d <= end:
        yield d.isoformat()
        d += timedelta(days=1)


def collect_trades(state, start_date, end_date):
    out = []
    for d in date_iter(start_date, end_date):
        day = state.get("days", {}).get(d, {})
        for t in day.get("trades", []) or []:
            out.append((d, t))
    return out


def collect_opps(state, start_date, end_date):
    out = []
    for d in date_iter(start_date, end_date):
        day = state.get("days", {}).get(d, {})
        for o in day.get("bestOpps", []) or []:
            out.append((d, o))
    return out


def daily_report(state, target_date):
    d = target_date.isoformat()
    day = state.get("days", {}).get(d, {})
    trades = day.get("trades", []) or []
    opps = day.get("bestOpps", []) or []

    pnl = sum(trade_pnl(t) for t in trades)
    total_r = sum(trade_r(t) for t in trades)
    wins = [t for t in trades if trade_pnl(t) > 0]
    losses = [t for t in trades if trade_pnl(t) < 0]
    win_rate = (len(wins) / len(trades) * 100) if trades else 0

    grades = {"A": 0, "B": 0, "C": 0}
    grade_pnl = {"A": 0.0, "B": 0.0, "C": 0.0}
    for t in trades:
        g = t.get("grade")
        if g in grades:
            grades[g] += 1
            grade_pnl[g] += trade_pnl(t)

    violations = []
    for t in trades:
        for v in (t.get("ruleViolations") or []):
            violations.append((t.get("ticker", "?"), rule_text(state, v)))

    taken = [o for o in opps if o.get("taken")]
    missed = [o for o in opps if not o.get("taken")]
    missed_r = sum(float(o.get("hypotheticalR") or 0) for o in missed)

    lines = []
    lines.append(f"# Daily Report — {d}")
    lines.append(f"_Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}_\n")

    if not trades and not opps:
        lines.append(f"No trades or opportunities logged for {d}. Nothing to report.")
        lines.append("\n_Tip:_ if you traded but didn't log, hop into the Daily Journal.")
        return "\n".join(lines)

    lines.append("## Headline")
    lines.append(f"- **PnL:** {fmt_money(pnl)} on {len(trades)} trade{'s' if len(trades)!=1 else ''}")
    lines.append(f"- **R:** {fmt_r(total_r)}")
    lines.append(f"- **Win rate:** {win_rate:.0f}% ({len(wins)}W / {len(losses)}L)")
    if violations:
        lines.append(f"- **Rule breaks:** {len(violations)} ⚠")
    lines.append("")

    if any(grades.values()):
        lines.append("## Grade Distribution")
        for g in ("A", "B", "C"):
            if grades[g]:
                lines.append(f"- **Grade {g}:** {grades[g]} trade{'s' if grades[g]!=1 else ''} · {fmt_money(grade_pnl[g])}")
        lines.append("")

    if violations:
        lines.append("## Rule Violations")
        for tk, rule in violations:
            lines.append(f"- **{tk}** — {rule}")
        lines.append("")

    if opps:
        lines.append("## Best Opps Review")
        lines.append(f"- Logged {len(opps)} ({len(taken)} taken, {len(missed)} missed)")
        if missed:
            lines.append(f"- Missed-trade R left on table: **{fmt_r(missed_r)}**")
            for o in missed[:5]:
                why = o.get("missReason") or "(no reason logged)"
                lines.append(f"  - {o.get('ticker','?')} ({setup_name(state, o.get('setupId'))}) — {fmt_r(float(o.get('hypotheticalR') or 0))} · _{why}_")
        lines.append("")

    lines.append("## Tip for Today")
    lines.append(f"_{pick_tip(trades, violations, missed, grade_pnl)}_\n")

    setup_breakdown = {}
    for t in trades:
        s = setup_name(state, t.get("setupId"))
        setup_breakdown.setdefault(s, {"count": 0, "pnl": 0.0})
        setup_breakdown[s]["count"] += 1
        setup_breakdown[s]["pnl"] += trade_pnl(t)
    if setup_breakdown:
        lines.append("## By Setup")
        for s, v in sorted(setup_breakdown.items(), key=lambda x: -x[1]["pnl"]):
            lines.append(f"- **{s}:** {v['count']} · {fmt_money(v['pnl'])}")
        lines.append("")

    return "\n".join(lines)


def pick_tip(trades, violations, missed, grade_pnl):
    if violations:
        from collections import Counter
        c = Counter([r for _, r in violations])
        top, n = c.most_common(1)[0]
        return f"Yesterday you broke a rule {n}× — most often: \"{top}\". Front-load that rule on today's checklist before you take the first trade."
    if grade_pnl.get("C", 0) < 0 and abs(grade_pnl["C"]) > grade_pnl.get("A", 0):
        return "Your C-grade trades cost you more than your A-grades made. Today: only take a trade if you can articulate why it's an A."
    if missed and len(missed) > len([t for t in trades if trade_pnl(t) > 0]):
        return f"You watched more good setups than you took yesterday ({len(missed)} missed). Today: pre-commit to pulling the trigger when your A-setup checklist is met."
    if trades and sum(trade_pnl(t) for t in trades) < 0:
        return "Yesterday was red. Today's first trade must be A-only. Don't try to make it back — make a clean trade."
    if not trades:
        return "No trades logged. Either it was a no-op day (good discipline) or trades didn't get logged. Check before pre-market."
    return "Steady. Repeat what worked. Don't introduce new variables today."


def weekly_report(state, week_start, week_end):
    trades_with_dates = collect_trades(state, week_start, week_end)
    trades = [t for _, t in trades_with_dates]

    pnl = sum(trade_pnl(t) for t in trades)
    total_r = sum(trade_r(t) for t in trades)
    wins = [t for t in trades if trade_pnl(t) > 0]
    win_rate = (len(wins) / len(trades) * 100) if trades else 0

    setup_stats = {}
    for t in trades:
        s = setup_name(state, t.get("setupId"))
        setup_stats.setdefault(s, {"count": 0, "pnl": 0.0, "wins": 0, "r": 0.0})
        setup_stats[s]["count"] += 1
        setup_stats[s]["pnl"] += trade_pnl(t)
        setup_stats[s]["r"] += trade_r(t)
        if trade_pnl(t) > 0:
            setup_stats[s]["wins"] += 1

    mistake_counts = {}
    for t in trades:
        m = (t.get("mistake") or "").strip()
        if m:
            mistake_counts[m] = mistake_counts.get(m, 0) + 1

    viol_counts = {}
    for t in trades:
        for v in (t.get("ruleViolations") or []):
            r = rule_text(state, v)
            viol_counts[r] = viol_counts.get(r, 0) + 1

    dow_pnl = {}
    for d, t in trades_with_dates:
        dt = date.fromisoformat(d)
        dow = dt.strftime("%A")
        dow_pnl.setdefault(dow, 0.0)
        dow_pnl[dow] += trade_pnl(t)

    hour_pnl = {}
    for t in trades:
        et = (t.get("entryTime") or "")
        if ":" in et:
            h = et.split(":")[0]
            hour_pnl.setdefault(h, 0.0)
            hour_pnl[h] += trade_pnl(t)

    rule_break_trades = sum(1 for t in trades if (t.get("ruleViolations") or []))
    adherence = ((len(trades) - rule_break_trades) / len(trades) * 100) if trades else 100

    lines = []
    lines.append(f"# Weekly Pattern Review — {week_start.isoformat()} → {week_end.isoformat()}")
    lines.append(f"_Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}_\n")

    if not trades:
        lines.append("No trades logged this week.")
        return "\n".join(lines)

    lines.append("## Headline")
    lines.append(f"- **Weekly PnL:** {fmt_money(pnl)}")
    lines.append(f"- **R:** {fmt_r(total_r)}")
    lines.append(f"- **Trades:** {len(trades)} · **Win rate:** {win_rate:.0f}%")
    lines.append(f"- **Rule adherence:** {adherence:.0f}%\n")

    sorted_setups = sorted(setup_stats.items(), key=lambda x: -x[1]["pnl"])
    lines.append("## Setups That Worked")
    for s, v in sorted_setups[:3]:
        avg_r = v["r"] / v["count"] if v["count"] else 0
        wr = v["wins"] / v["count"] * 100 if v["count"] else 0
        lines.append(f"- **{s}:** {v['count']} trades · {fmt_money(v['pnl'])} · {wr:.0f}% WR · avg {fmt_r(avg_r)}")

    lines.append("\n## Setups That Cost You")
    losers = [s for s in sorted_setups if s[1]["pnl"] < 0]
    if losers:
        for s, v in losers:
            wr = v["wins"] / v["count"] * 100 if v["count"] else 0
            lines.append(f"- **{s}:** {v['count']} trades · {fmt_money(v['pnl'])} · {wr:.0f}% WR")
    else:
        lines.append("- None — every setup ended the week green.")

    if mistake_counts:
        lines.append("\n## Recurring Mistakes")
        for m, c in sorted(mistake_counts.items(), key=lambda x: -x[1]):
            lines.append(f"- **{m}** — {c}×")
    else:
        lines.append("\n## Recurring Mistakes\n- None tagged this week. ✓")

    if viol_counts:
        lines.append("\n## Rule Violations")
        for r, c in sorted(viol_counts.items(), key=lambda x: -x[1]):
            lines.append(f"- {r} — {c}×")

    if dow_pnl:
        lines.append("\n## By Day of Week")
        for d_name in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]:
            if d_name in dow_pnl:
                lines.append(f"- **{d_name}:** {fmt_money(dow_pnl[d_name])}")

    if trades:
        best = max(trades, key=trade_pnl)
        worst = min(trades, key=trade_pnl)
        lines.append("\n## Trade of the Week")
        lines.append(f"- **Best:** {best.get('ticker','?')} · {fmt_money(trade_pnl(best))} · {fmt_r(trade_r(best))} · _{best.get('lesson','') or '(no lesson logged)'}_")
        lines.append(f"- **Worst:** {worst.get('ticker','?')} · {fmt_money(trade_pnl(worst))} · {fmt_r(trade_r(worst))} · _{worst.get('lesson','') or '(no lesson logged)'}_")

    lines.append("\n## What to Watch")
    insights = []
    if rule_break_trades >= max(2, len(trades) // 4):
        insights.append(f"Rule breaks on {rule_break_trades}/{len(trades)} trades — adherence is slipping.")
    if mistake_counts:
        top_m, top_c = max(mistake_counts.items(), key=lambda x: x[1])
        if top_c >= 2:
            insights.append(f"\"{top_m}\" showed up {top_c}× — that's a pattern, not a one-off.")
    grade_a_pnl = sum(trade_pnl(t) for t in trades if t.get("grade") == "A")
    grade_c_pnl = sum(trade_pnl(t) for t in trades if t.get("grade") == "C")
    if grade_c_pnl < 0 and abs(grade_c_pnl) > grade_a_pnl:
        insights.append(f"C-grade trades drained more ({fmt_money(grade_c_pnl)}) than A-grades produced ({fmt_money(grade_a_pnl)}). Cutting C-trades alone would change your week.")
    if hour_pnl:
        worst_hr = min(hour_pnl.items(), key=lambda x: x[1])
        if worst_hr[1] < 0 and abs(worst_hr[1]) > abs(pnl) * 0.3:
            insights.append(f"The {worst_hr[0]}:00 hour cost you {fmt_money(worst_hr[1])} — disproportionate to other hours. Consider sitting it out.")
    if not insights:
        insights.append("No new concerning patterns. The boring weeks are the good ones.")
    for ins in insights:
        lines.append(f"- {ins}")

    lines.append("\n---\n_For a deeper AI-driven write-up, ask Claude — type /weekly-report in Claude Code._")
    return "\n".join(lines)


def notify(title, body):
    try:
        msg = body.replace('"', "'")[:200]
        ttl = title.replace('"', "'")
        subprocess.run(["osascript", "-e", f'display notification "{msg}" with title "{ttl}"'], check=False, timeout=5)
    except Exception:
        pass


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("daily", "weekly"):
        print("usage: generate_report.py daily | weekly", file=sys.stderr)
        sys.exit(1)

    mode = sys.argv[1]
    state = load_state()
    today = date.today()

    if mode == "daily":
        target = today - timedelta(days=1)
        if target.weekday() == 6:
            target -= timedelta(days=2)
        elif target.weekday() == 5:
            target -= timedelta(days=1)
        body = daily_report(state, target)
        out = os.path.join(REPORTS, f"daily-{target.isoformat()}.md")
        with open(out, "w") as f:
            f.write(body)
        notify("Daily Trading Report", f"Ready for {target.isoformat()}")
        print(out)
    else:
        end = today - timedelta(days=1) if today.weekday() == 6 else today
        start = end - timedelta(days=end.weekday())
        body = weekly_report(state, start, end)
        out = os.path.join(REPORTS, f"weekly-{start.isoformat()}_to_{end.isoformat()}.md")
        with open(out, "w") as f:
            f.write(body)
        notify("Weekly Pattern Review", f"Week {start.isoformat()} → {end.isoformat()} ready")
        print(out)


if __name__ == "__main__":
    main()
