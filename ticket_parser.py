"""Parse a Betpulse 'BEST TICKET' message into a Ticket."""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


class ParseError(Exception):
    pass


@dataclass
class Leg:
    home: str
    away: str
    kickoff: datetime
    league: str
    side: str          # "over" | "under"
    line: float        # e.g. 1.5
    confidence: float  # 0..1


@dataclass
class Ticket:
    ticket_id: str
    legs: list
    win_chance: float  # 0..1
    fair_odds: float
    raw: str


ID_RE = re.compile(r"\b([A-Z]{2,}\d{3,}-[A-Z0-9]+)\b")
MATCH_RE = re.compile(r"^\s*\d{1,2}\S{0,2}\s*(.+?)\s+vs\.?\s+(.+?)\s*$", re.I)
TIME_RE = re.compile(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*,?\s+(\d{1,2}):(\d{2})\s*(?:[•·|]\s*(.*))?$")
PICK_RE = re.compile(r"(Over|Under)\s+(\d+(?:\.\d+)?)\s+Goals?\s*[—–-]+\s*(\d{1,3})\s*%", re.I)
WIN_RE = re.compile(r"Win chance:?\s*(\d{1,3}(?:\.\d+)?)\s*%", re.I)
FAIR_RE = re.compile(r"Fair odds:?\s*(\d+(?:\.\d+)?)", re.I)
ARROWS = "➜➔→➡>"


def parse_ticket(text: str, tz: str = "Africa/Lagos", now: datetime | None = None) -> Ticket:
    zone = ZoneInfo(tz)
    now = now or datetime.now(zone)
    m = ID_RE.search(text)
    if not m:
        raise ParseError("no ticket id found")

    legs, cur = [], None
    for line in (l.strip() for l in text.splitlines() if l.strip()):
        mm = MATCH_RE.match(line)
        if mm:
            cur = {"home": mm.group(1), "away": mm.group(2), "kickoff": None, "league": ""}
            continue
        if cur is None:
            continue
        tm = TIME_RE.search(line)
        if tm and cur["kickoff"] is None:
            day, mon, hh, mi, league = tm.groups()
            year = now.year
            ko = datetime.strptime(f"{day} {mon} {year} {hh}:{mi}", "%d %b %Y %H:%M").replace(tzinfo=zone)
            if ko < now - timedelta(days=180):
                ko = ko.replace(year=year + 1)
            cur["kickoff"], cur["league"] = ko, (league or "").strip()
            continue
        pm = PICK_RE.search(line)
        if pm:
            if cur["kickoff"] is None:
                raise ParseError(f"no kickoff for {cur['home']} vs {cur['away']}")
            legs.append(Leg(cur["home"], cur["away"], cur["kickoff"], cur["league"],
                            pm.group(1).lower(), float(pm.group(2)), int(pm.group(3)) / 100))
            cur = None
            continue
        if line[0] in ARROWS:
            raise ParseError(f"unsupported pick: {line}")

    if not legs:
        raise ParseError("no legs found")

    prod = 1.0
    for l in legs:
        prod *= l.confidence
    wm, fm = WIN_RE.search(text), FAIR_RE.search(text)
    win = float(wm.group(1)) / 100 if wm else prod
    fair = float(fm.group(1)) if fm else 1 / win
    return Ticket(m.group(1), legs, win, fair, text)
