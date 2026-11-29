"""Decides whether to bet and how much. Pure logic, no browser."""
from dataclasses import dataclass, field
from datetime import timedelta


@dataclass
class Decision:
    place: bool
    stake: float = 0.0
    ev: float | None = None
    reasons: list = field(default_factory=list)


def evaluate(t, cfg, db, now, bankroll, offered_odds=None) -> Decision:
    """Pass 1 (offered_odds=None): cheap checks before opening the browser.
    Pass 2: full check with the odds SportyBet actually offers."""
    f, lim, st, mode = cfg["filters"], cfg["limits"], cfg["stake"], cfg["mode"]
    why = []

    first = min(l.kickoff for l in t.legs)
    if first - now < timedelta(minutes=f["kickoff_buffer_min"]):
        why.append("first kickoff too close or already started")
    if len(t.legs) > f["max_legs"]:
        why.append(f"{len(t.legs)} legs > max {f['max_legs']}")
    weakest = min(l.confidence for l in t.legs)
    if weakest < f["min_leg_confidence"]:
        why.append(f"weakest leg {weakest:.0%} < {f['min_leg_confidence']:.0%}")
    if t.win_chance < f["min_win_chance"]:
        why.append(f"win chance {t.win_chance:.0%} < {f['min_win_chance']:.0%}")

    if db.open_count(mode) >= lim["max_open_tickets"]:
        why.append("max open tickets reached")
    if db.consecutive_losses(mode) >= lim["max_consecutive_losses"]:
        why.append("loss streak limit hit - bot paused, review before resuming")
    if db.pnl_today(mode, now.date().isoformat()) <= -bankroll * lim["daily_loss_limit_pct"] / 100:
        why.append("daily loss limit hit")

    if offered_odds is None:
        return Decision(not why, reasons=why)

    # Shrink the model's stated probability: such numbers are usually overconfident.
    p = t.win_chance * (1 - f["probability_haircut"])
    ev = p * offered_odds - 1
    if offered_odds < f["min_odds"]:
        why.append(f"odds {offered_odds:.2f} < min {f['min_odds']:.2f}")
    if ev < f["min_ev"]:
        why.append(f"EV {ev:+.1%} < {f['min_ev']:.0%} (need odds >= {(1 + f['min_ev']) / p:.2f})")

    cap = st["percent_of_bankroll"] / 100
    if st["method"] == "kelly" and offered_odds > 1:
        kelly = (p * offered_odds - 1) / (offered_odds - 1)
        frac = min(max(kelly, 0) * st["kelly_fraction"], cap)
    else:
        frac = cap
    stake = min(round(bankroll * frac), st["max_stake"])
    if stake < st["min_stake"]:
        why.append(f"stake {stake} below min {st['min_stake']}")
    if stake > bankroll:
        why.append("stake exceeds bankroll")
    return Decision(not why, stake, ev, why)
