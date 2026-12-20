from datetime import datetime
from pydantic import BaseModel, Field


class ParsedMatch(BaseModel):
    raw: str
    home_team: str
    away_team: str
    competition: str | None = None
    kickoff_utc: datetime | None = None


class TeamStats(BaseModel):
    team: str
    team_id: int | None = None
    league_id: int | None = None
    season: int | None = None
    goals_for_avg: float | None = None
    goals_against_avg: float | None = None
    xg_for_avg: float | None = None
    xg_against_avg: float | None = None
    key_absences: list[str] = Field(default_factory=list)
    data_available: bool = False


class OddsSnapshot(BaseModel):
    bookmaker: str | None = None
    home_odds: float | None = None
    draw_odds: float | None = None
    away_odds: float | None = None
    over_25_odds: float | None = None
    under_25_odds: float | None = None


class MarketEdge(BaseModel):
    market: str
    model_prob: float
    implied_prob_no_vig: float | None = None
    decimal_odds: float | None = None
    ev: float | None = None
    is_value: bool = False


class MathReport(BaseModel):
    home_win: float
    draw: float
    away_win: float
    double_chance_1x: float
    double_chance_x2: float
    double_chance_12: float
    over_15: float
    over_25: float
    over_35: float
    under_25: float
    under_35: float
    btts_yes: float
    dnb_home: float
    dnb_away: float
    bookmaker_margin: float | None = None
    edges: list[MarketEdge] = Field(default_factory=list)
    trap_flags: list[str] = Field(default_factory=list)
    recommended_stake: float = 0.0
    confidence_tier: str = "NO_DATA"


class ResearchReport(BaseModel):
    summary: str
    injuries_and_suspensions: list[str] = Field(default_factory=list)
    tactical_notes: list[str] = Field(default_factory=list)
    override_requested: bool = False
    override_justification: str | None = None
    sources_used: list[str] = Field(default_factory=list)
