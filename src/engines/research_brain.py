import json
import logging
from datetime import datetime, timezone
import httpx
from openai import AsyncOpenAI
from src.config import settings
from src.schemas import OddsSnapshot, ParsedMatch, ResearchReport, TeamStats

logger = logging.getLogger(__name__)

API_FOOTBALL_BASE = "https://v3.football.api-sports.io"
ODDS_API_BASE = "https://api.the-odds-api.com/v4"

LEAGUE_TO_ODDS_SPORT = {
    39: "soccer_epl",
    140: "soccer_spain_la_liga",
    78: "soccer_germany_bundesliga",
    135: "soccer_italy_serie_a",
    61: "soccer_france_ligue_one",
    2: "soccer_uefa_champs_league",
    3: "soccer_uefa_europa_league",
}


class ResearchBrain:
    def __init__(self) -> None:
        self.openai = AsyncOpenAI(api_key=settings.openai_api_key) if settings.openai_api_key else None

    async def _find_team(self, client: httpx.AsyncClient, name: str) -> tuple[int | None, str]:
        resp = await client.get(f"{API_FOOTBALL_BASE}/teams", params={"search": name})
        resp.raise_for_status()
        items = resp.json().get("response") or []
        if not items:
            return None, name
        team = items[0]["team"]
        return team.get("id"), team.get("name", name)

    async def _fetch_team_stats(
        self, client: httpx.AsyncClient, team_id: int, team_name: str, league_id: int, season: int
    ) -> TeamStats:
        stats_resp = await client.get(
            f"{API_FOOTBALL_BASE}/teams/statistics",
            params={"team": team_id, "league": league_id, "season": season},
        )
        stats_resp.raise_for_status()
        data = stats_resp.json().get("response") or {}
        goals = data.get("goals") or {}
        gf_avg_raw = ((goals.get("for") or {}).get("average") or {}).get("total")
        ga_avg_raw = ((goals.get("against") or {}).get("average") or {}).get("total")

        gf_avg = float(gf_avg_raw) if gf_avg_raw is not None else None
        ga_avg = float(ga_avg_raw) if ga_avg_raw is not None else None

        return TeamStats(
            team=team_name,
            team_id=team_id,
            league_id=league_id,
            season=season,
            goals_for_avg=gf_avg,
            goals_against_avg=ga_avg,
            xg_for_avg=gf_avg,
            xg_against_avg=ga_avg,
            data_available=(gf_avg is not None and ga_avg is not None),
        )

    async def _fetch_odds(
        self, client: httpx.AsyncClient, home_name: str, away_name: str, league_id: int | None
    ) -> OddsSnapshot:
        if not settings.odds_api_key:
            return OddsSnapshot()
        sport_key = LEAGUE_TO_ODDS_SPORT.get(league_id or -1, "upcoming")
        resp = await client.get(
            f"{ODDS_API_BASE}/sports/{sport_key}/odds/",
            params={
                "apiKey": settings.odds_api_key,
                "regions": "eu",
                "markets": "h2h,totals",
                "oddsFormat": "decimal",
            },
        )
        if resp.status_code != 200:
            logger.warning("Odds API returned %s: %s", resp.status_code, resp.text[:200])
            return OddsSnapshot()

        events = resp.json() if isinstance(resp.json(), list) else []
        h_low, a_low = home_name.lower(), away_name.lower()
        target = None
        for ev in events:
            eh = (ev.get("home_team") or "").lower()
            ea = (ev.get("away_team") or "").lower()
            if (h_low in eh or eh in h_low) and (a_low in ea or ea in a_low):
                target = ev
                break
        if not target or not target.get("bookmakers"):
            return OddsSnapshot()

        bm = target["bookmakers"][0]
        snap = OddsSnapshot(bookmaker=bm.get("title"))
        for mkt in bm.get("markets") or []:
            key = mkt.get("key")
            outcomes = mkt.get("outcomes") or []
            if key == "h2h":
                for o in outcomes:
                    oname = (o.get("name") or "").lower()
                    if oname == "draw":
                        snap.draw_odds = o.get("price")
                    elif h_low in oname or oname in h_low:
                        snap.home_odds = o.get("price")
                    elif a_low in oname or oname in a_low:
                        snap.away_odds = o.get("price")
            elif key == "totals":
                for o in outcomes:
                    if o.get("point") == 2.5:
                        if o.get("name") == "Over":
                            snap.over_25_odds = o.get("price")
                        elif o.get("name") == "Under":
                            snap.under_25_odds = o.get("price")
        return snap

    async def fetch_inputs(self, match: ParsedMatch) -> tuple[TeamStats, TeamStats, OddsSnapshot]:
        home_stats = TeamStats(team=match.home_team, data_available=False)
        away_stats = TeamStats(team=match.away_team, data_available=False)
        odds = OddsSnapshot()

        if not settings.football_api_key:
            return home_stats, away_stats, odds

        headers = {"x-apisports-key": settings.football_api_key}
        async with httpx.AsyncClient(timeout=20.0, headers=headers) as client:
            try:
                h_id, h_name = await self._find_team(client, match.home_team)
                a_id, a_name = await self._find_team(client, match.away_team)
                home_stats.team, away_stats.team = h_name, a_name
                if not h_id or not a_id:
                    return home_stats, away_stats, odds

                h2h_resp = await client.get(
                    f"{API_FOOTBALL_BASE}/fixtures/headtohead",
                    params={"h2h": f"{h_id}-{a_id}", "last": 5},
                )
                h2h_resp.raise_for_status()
                h2h_list = h2h_resp.json().get("response") or []
                now_year = datetime.now(timezone.utc).year
                league_id = None
                season = now_year if datetime.now(timezone.utc).month >= 7 else now_year - 1
                if h2h_list:
                    lg = h2h_list[0].get("league") or {}
                    league_id = lg.get("id")
                    season = lg.get("season") or season

                if league_id:
                    home_stats = await self._fetch_team_stats(client, h_id, h_name, league_id, season)
                    away_stats = await self._fetch_team_stats(client, a_id, a_name, league_id, season)

                async with httpx.AsyncClient(timeout=20.0) as odds_client:
                    odds = await self._fetch_odds(odds_client, h_name, a_name, league_id)

            except Exception as exc:
                logger.exception("Error fetching live data for %s: %s", match.raw, exc)

        return home_stats, away_stats, odds

    async def synthesize(
        self,
        match: ParsedMatch,
        home_stats: TeamStats,
        away_stats: TeamStats,
        odds: OddsSnapshot,
    ) -> ResearchReport:
        if not self.openai:
            if not home_stats.data_available or not away_stats.data_available:
                summary = "Live stats unavailable for one or both teams (no OpenAI key set)."
            else:
                summary = (
                    f"{home_stats.team} ({home_stats.goals_for_avg:.2f} GF / {home_stats.goals_against_avg:.2f} GA per gm) "
                    f"vs {away_stats.team} ({away_stats.goals_for_avg:.2f} GF / {away_stats.goals_against_avg:.2f} GA per gm). "
                    f"Bookmaker: {odds.bookmaker or 'Not available'}."
                )
            return ResearchReport(
                summary=summary,
                sources_used=["API-Football v3", "The Odds API v4"] if home_stats.data_available else [],
            )

        payload = {
            "match": match.model_dump(mode="json"),
            "home_stats": home_stats.model_dump(),
            "away_stats": away_stats.model_dump(),
            "odds": odds.model_dump(),
        }
        prompt = (
            "You are Brain One (Research Intelligence) for PROJECT LEGENDARY AI. "
            "Strictly do NOT invent statistics, injuries, lineups, or odds not present in the input. "
            "Return JSON matching keys: summary, injuries_and_suspensions, tactical_notes, "
            "override_requested, override_justification, sources_used."
        )
        resp = await self.openai.chat.completions.create(
            model=settings.openai_model,
            response_format={"type": "json_object"},
            temperature=0.2,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(payload)},
            ],
        )
        data = json.loads(resp.choices[0].message.content or "{}")
        return ResearchReport(**data)
