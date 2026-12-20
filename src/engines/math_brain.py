import math
import numpy as np
from src.config import settings
from src.schemas import MarketEdge, MathReport, OddsSnapshot, TeamStats


def _poisson_pmf(k: int, lam: float) -> float:
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def compute_math_report(
    home_stats: TeamStats,
    away_stats: TeamStats,
    odds: OddsSnapshot,
    bankroll: float,
    period_spent_pct: float = 0.0,
) -> MathReport:
    trap_flags: list[str] = []

    if (
        not home_stats.data_available
        or not away_stats.data_available
        or home_stats.xg_for_avg is None
        or away_stats.xg_for_avg is None
    ):
        trap_flags.append("MISSING_STATS: Cannot compute calibrated probabilities without live stats.")
        return MathReport(
            home_win=0.0, draw=0.0, away_win=0.0,
            double_chance_1x=0.0, double_chance_x2=0.0, double_chance_12=0.0,
            over_15=0.0, over_25=0.0, over_35=0.0, under_25=0.0, under_35=0.0,
            btts_yes=0.0, dnb_home=0.0, dnb_away=0.0,
            trap_flags=trap_flags,
            recommended_stake=0.0,
            confidence_tier="NO_DATA",
        )

    lam_h = max(0.25, min(4.0, (home_stats.xg_for_avg + (away_stats.xg_against_avg or home_stats.xg_for_avg)) / 2 * 1.05))
    lam_a = max(0.25, min(4.0, (away_stats.xg_for_avg + (home_stats.xg_against_avg or away_stats.xg_for_avg)) / 2 * 0.95))

    max_goals = 8
    mat = np.outer(
        [_poisson_pmf(i, lam_h) for i in range(max_goals + 1)],
        [_poisson_pmf(j, lam_a) for j in range(max_goals + 1)],
    )
    mat = mat / mat.sum()

    home_win = float(np.tril(mat, -1).sum())
    draw = float(np.trace(mat))
    away_win = float(np.triu(mat, 1).sum())

    over_15 = float(sum(mat[i, j] for i in range(max_goals + 1) for j in range(max_goals + 1) if i + j >= 2))
    over_25 = float(sum(mat[i, j] for i in range(max_goals + 1) for j in range(max_goals + 1) if i + j >= 3))
    over_35 = float(sum(mat[i, j] for i in range(max_goals + 1) for j in range(max_goals + 1) if i + j >= 4))
    btts_yes = float(mat[1:, 1:].sum())

    dnb_denom = max(1e-9, home_win + away_win)
    dnb_home, dnb_away = home_win / dnb_denom, away_win / dnb_denom

    margin: float | None = None
    no_vig: dict[str, float] = {}
    if odds.home_odds and odds.draw_odds and odds.away_odds:
        inv = [1 / odds.home_odds, 1 / odds.draw_odds, 1 / odds.away_odds]
        total_inv = sum(inv)
        margin = total_inv - 1.0
        no_vig = {"1": inv[0] / total_inv, "X": inv[1] / total_inv, "2": inv[2] / total_inv}
        if margin > 0.09:
            trap_flags.append(f"HIGH_VIG: Margin is {margin:.1%}.")

    edges: list[MarketEdge] = []
    candidates = [
        ("Home Win (1)", home_win, odds.home_odds, no_vig.get("1")),
        ("Draw (X)", draw, odds.draw_odds, no_vig.get("X")),
        ("Away Win (2)", away_win, odds.away_odds, no_vig.get("2")),
        ("Over 2.5", over_25, odds.over_25_odds, None),
        ("Under 2.5", 1.0 - over_25, odds.under_25_odds, None),
    ]
    best_edge: MarketEdge | None = None
    for label, p, dec_odds, nv in candidates:
        ev = (p * dec_odds - 1.0) if dec_odds and dec_odds > 1.0 else None
        is_val = bool(ev is not None and ev >= 0.04 and (dec_odds or 0) >= 1.35)
        edge = MarketEdge(market=label, model_prob=p, implied_prob_no_vig=nv, decimal_odds=dec_odds, ev=ev, is_value=is_val)
        edges.append(edge)
        if is_val and (best_edge is None or (edge.ev or 0) > (best_edge.ev or 0)):
            best_edge = edge

    if odds.home_odds and odds.home_odds < 1.25 and home_win < 0.72:
        trap_flags.append("SHORT_ODDS_TRAP: Heavy favorite not backed by model.")

    stake = 0.0
    remaining_cap = max(0.0, settings.daily_limit_pct - period_spent_pct)
    if best_edge and best_edge.decimal_odds and best_edge.ev and remaining_cap > 0 and not trap_flags:
        b = best_edge.decimal_odds - 1.0
        q = 1.0 - best_edge.model_prob
        full_kelly = max(0.0, (b * best_edge.model_prob - q) / b)
        stake_pct = min(full_kelly * settings.kelly_fraction, settings.max_stake_pct, remaining_cap)
        stake = round(bankroll * stake_pct, 2)

    tier = "VALUE" if stake > 0 else ("TRAP" if trap_flags else "PASS")
    return MathReport(
        home_win=home_win, draw=draw, away_win=away_win,
        double_chance_1x=home_win + draw,
        double_chance_x2=away_win + draw,
        double_chance_12=home_win + away_win,
        over_15=over_15, over_25=over_25, over_35=over_35,
        under_25=1.0 - over_25, under_35=1.0 - over_35,
        btts_yes=btts_yes, dnb_home=dnb_home, dnb_away=dnb_away,
        bookmaker_margin=margin, edges=edges, trap_flags=trap_flags,
        recommended_stake=stake, confidence_tier=tier,
    )
