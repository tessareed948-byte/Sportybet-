"""SportyBet executor using Playwright.

IMPORTANT: everything under 'SITE-SPECIFIC' was written without access to the live site.
Selectors and URLs are best guesses and MUST be calibrated first (run: python main.py calibrate).
Login is done by you manually once; the session is kept in profile_dir so no password is stored here.
"""
import logging
import re
import unicodedata
from difflib import SequenceMatcher

log = logging.getLogger("betbot.sporty")
BASE = "https://www.sportybet.com/ng/"
NOISE = {"fc", "kv", "rfc", "sc", "cf", "ud", "cd", "koninklijke", "royal", "club", "fk", "ac", "as"}


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    words = [w for w in re.findall(r"[a-z0-9]+", s) if w not in NOISE]
    return " ".join(words)


def similar(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 0.95
    return SequenceMatcher(None, a, b).ratio()


class SportyBet:
    def __init__(self, profile_dir="./sporty_profile", headless=False, min_name_match=0.6):
        self.profile_dir, self.headless, self.min_match = profile_dir, headless, min_name_match

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self.ctx = self._pw.chromium.launch_persistent_context(
            self.profile_dir, headless=self.headless, viewport={"width": 1280, "height": 900})
        self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        self.page.goto(BASE, wait_until="domcontentloaded")
        return self

    def __exit__(self, *exc):
        self.ctx.close()
        self._pw.stop()

    # ---------------- SITE-SPECIFIC (needs calibration) ----------------
    def is_logged_in(self) -> bool:
        # TODO: replace with an element that only exists when logged in (e.g. balance, My Account)
        return self.page.get_by_text(re.compile(r"my account|balance", re.I)).count() > 0

    def balance(self):
        # TODO: point at the balance element; returns naira as float or None
        try:
            txt = self.page.get_by_text(re.compile(r"NGN\s*[\d,]+\.?\d*")).first.inner_text(timeout=3000)
            return float(re.sub(r"[^\d.]", "", txt))
        except Exception:
            return None

    def clear_slip(self):
        # TODO: click the betslip's 'Remove all' control
        loc = self.page.get_by_text(re.compile(r"remove all", re.I))
        if loc.count():
            loc.first.click()

    def _open_event(self, leg) -> bool:
        """Search for the match and open it. Both teams must fuzzy-match."""
        p = self.page
        box = p.get_by_placeholder(re.compile("search", re.I)).first  # TODO verify
        box.click()
        box.fill(norm(leg.home).split()[-1])
        box.press("Enter")
        p.wait_for_timeout(2000)
        # TODO: replace with the real selector for event rows in search results
        for row in p.locator("[class*='event'], [class*='match']").all():
            txt = row.inner_text()
            if similar(leg.home, txt) >= self.min_match and similar(leg.away, txt) >= self.min_match:
                row.click()
                p.wait_for_timeout(1500)
                return True
        return False

    def _click_outcome(self, leg) -> bool:
        """On the event page, click Over/Under <line> -> Over|Under."""
        p = self.page
        # TODO verify market tab text and row layout
        p.get_by_text(re.compile(r"over/under", re.I)).first.click()
        row = p.locator("[class*='market'] >> text=" + str(leg.line)).first
        buttons = row.locator("xpath=ancestor::*[self::tr or contains(@class,'row')][1]").locator("button, [class*='outcome']")
        idx = 0 if leg.side == "over" else 1
        buttons.nth(idx).click()
        return True

    def total_odds(self):
        # TODO: selector of the betslip's total odds
        txt = self.page.locator("[class*='total'][class*='odds']").first.inner_text(timeout=5000)
        return float(re.search(r"\d+\.\d+", txt).group())

    def _click_place(self, stake: float) -> bool:
        p = self.page
        # TODO verify stake input and button labels
        p.get_by_placeholder(re.compile("stake|amount", re.I)).first.fill(str(int(stake)))
        p.get_by_role("button", name=re.compile(r"place bet", re.I)).first.click()
        p.get_by_role("button", name=re.compile(r"confirm", re.I)).first.click(timeout=5000)
        p.wait_for_timeout(2500)
        return p.get_by_text(re.compile(r"success|submitted|bet id", re.I)).count() > 0
    # -------------------------------------------------------------------

    def ensure_logged_in(self, timeout_s=240):
        if self.is_logged_in():
            return
        log.info("Not logged in. Log in manually in the browser window (OTP etc). Waiting...")
        self.page.wait_for_function("true")  # keep page alive
        for _ in range(timeout_s):
            if self.is_logged_in():
                return
            self.page.wait_for_timeout(1000)
        raise RuntimeError("login timed out")

    def build_slip(self, ticket):
        """Adds every leg to the betslip and returns the total odds. Raises if any leg can't be matched."""
        self.clear_slip()
        for leg in ticket.legs:
            if not self._open_event(leg):
                raise RuntimeError(f"match not found on SportyBet: {leg.home} vs {leg.away}")
            if not self._click_outcome(leg):
                raise RuntimeError(f"market not available: {leg.side} {leg.line} for {leg.home} vs {leg.away}")
        return self.total_odds()

    def place(self, stake: float) -> bool:
        return self._click_place(stake)

    def calibrate(self):
        """Opens the Playwright inspector so you can pick selectors on the live site."""
        self.page.pause()
