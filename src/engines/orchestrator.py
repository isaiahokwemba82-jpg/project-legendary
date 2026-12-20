import json
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from src.config import settings
from src.db.models import MatchCache
from src.db.session import SessionLocal
from src.engines.math_brain import compute_math_report
from src.engines.research_brain import ResearchBrain
from src.schemas import MathReport, ParsedMatch, ResearchReport


class TwoBrainOrchestrator:
    def __init__(self) -> None:
        self.research = ResearchBrain()

    async def evaluate_match(self, match: ParsedMatch, bankroll: float) -> tuple[ResearchReport, MathReport, bool]:
        cache_key = f"{match.home_team.lower().strip()}__vs__{match.away_team.lower().strip()}"
        cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.cache_ttl_hours)

        async with SessionLocal() as session:
            row = (await session.execute(select(MatchCache).where(MatchCache.cache_key == cache_key))).scalar_one_or_none()
            if row and row.updated_at and row.updated_at >= cutoff:
                blob = json.loads(row.payload_json)
                return ResearchReport(**blob["research"]), MathReport(**blob["math"]), True

        home_stats, away_stats, odds = await self.research.fetch_inputs(match)
        research_report = await self.research.synthesize(match, home_stats, away_stats, odds)
        math_report = compute_math_report(home_stats, away_stats, odds, bankroll=bankroll)

        if research_report.override_requested and not research_report.override_justification:
            math_report.trap_flags.append("UNJUSTIFIED_OVERRIDE: Research override rejected.")
            math_report.recommended_stake = 0.0
            math_report.confidence_tier = "PASS"

        payload = json.dumps({"research": research_report.model_dump(), "math": math_report.model_dump()})
        async with SessionLocal() as session:
            row = (await session.execute(select(MatchCache).where(MatchCache.cache_key == cache_key))).scalar_one_or_none()
            if row:
                row.payload_json = payload
            else:
                session.add(
                    MatchCache(
                        cache_key=cache_key,
                        home_team=match.home_team,
                        away_team=match.away_team,
                        payload_json=payload,
                    )
                )
            await session.commit()

        return research_report, math_report, False
