import re
from src.schemas import ParsedMatch

SEP_RE = re.compile(r"\s+(?:vs\.?|v|-|@)\s+", re.IGNORECASE)


def scan_matches(text: str) -> list[ParsedMatch]:
    matches: list[ParsedMatch] = []
    for line in text.splitlines():
        cleaned = line.strip()
        if not cleaned or cleaned.startswith("/"):
            continue
        parts = SEP_RE.split(cleaned, maxsplit=1)
        if len(parts) == 2:
            home, away = parts[0].strip(), parts[1].strip()
            if home and away:
                matches.append(ParsedMatch(raw=cleaned, home_team=home, away_team=away))
    return matches
