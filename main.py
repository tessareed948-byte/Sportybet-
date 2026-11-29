"""Betpulse -> SportyBet auto-bettor.  Default mode is PAPER (never clicks 'Place bet')."""
import argparse
import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import yaml

from ticket_parser import ParseError, parse_ticket
from rules import evaluate
from sportybet import SportyBet
from store import Store

log = logging.getLogger("betbot")


def load_cfg(path="config.yaml"):
    with open(path) as f:
        return yaml.safe_load(f)


def bankroll_now(cfg, db, sb=None):
    mode = cfg["mode"]
    if mode == "live" and sb is not None and cfg["bankroll"].get("source") == "account":
        bal = sb.balance()
        if bal:
            return bal
    return cfg["bankroll"]["start"] + db.total_pnl(mode)


def process(text, cfg, db, odds_override=None):
    tz = ZoneInfo(cfg["timezone"])
    now = datetime.now(tz)
    mode = cfg["mode"]
    try:
        t = parse_ticket(text, cfg["timezone"], now)
    except ParseError as e:
        log.warning("ignored message: %s", e)
        return
    if db.seen(t.ticket_id):
        log.info("%s already processed", t.ticket_id)
        return
    if odds_override and mode == "live":
        raise SystemExit("--odds is for testing only, not allowed in live mode")

    # Pass 1: cheap checks, no browser
    pre = evaluate(t, cfg, db, now, bankroll_now(cfg, db))
    if not pre.place:
        log.info("SKIP %s: %s", t.ticket_id, "; ".join(pre.reasons))
        db.record(t, "skipped", mode, now, note="; ".join(pre.reasons))
        return

    sb_cfg = cfg["sportybet"]
    sb = None if odds_override else SportyBet(sb_cfg["profile_dir"], sb_cfg["headless"])
    try:
        if sb:
            sb.__enter__()
            sb.ensure_logged_in()
            odds = sb.build_slip(t)
        else:
            odds = odds_override
        dec = evaluate(t, cfg, db, now, bankroll_now(cfg, db, sb), odds)
        if not dec.place:
            log.info("SKIP %s @ %.2f: %s", t.ticket_id, odds, "; ".join(dec.reasons))
            db.record(t, "skipped", mode, now, odds, note="; ".join(dec.reasons))
            return

        if mode == "paper":
            log.info("PAPER BET %s @ %.2f stake %s (EV %+.1f%%)", t.ticket_id, odds, dec.stake, dec.ev * 100)
            db.record(t, "paper", mode, now, odds, dec.stake)
            return

        if cfg["live"]["confirm_each_bet"]:
            ans = input(f"LIVE: place {t.ticket_id} @ {odds:.2f}, stake {dec.stake}? [y/N] ")
            if ans.strip().lower() != "y":
                db.record(t, "skipped", mode, now, odds, note="declined by user")
                return
        ok = sb.place(dec.stake)
        status = "placed" if ok else "failed"
        log.info("%s %s @ %.2f stake %s", status.upper(), t.ticket_id, odds, dec.stake)
        db.record(t, status, mode, now, odds, dec.stake if ok else 0.0)
    except Exception as e:
        log.exception("error on %s", t.ticket_id)
        db.record(t, "failed", mode, now, note=str(e)[:200])
    finally:
        if sb:
            sb.__exit__(None, None, None)


def listen(cfg, db):
    from telethon import TelegramClient, events
    tg = cfg["telegram"]
    client = TelegramClient("betbot_session", tg["api_id"], tg["api_hash"])
    lock = asyncio.Lock()

    @client.on(events.NewMessage(chats=tg["channel"]))
    async def handler(ev):
        text = ev.raw_text or ""
        if "BEST TICKET" not in text.upper():
            return
        async with lock:
            await asyncio.to_thread(process, text, cfg, db)

    client.start()
    log.info("listening to %s in %s mode", tg["channel"], cfg["mode"].upper())
    client.run_until_disconnected()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="process one ticket from a text file")
    r.add_argument("file")
    r.add_argument("--odds", type=float, help="paper-testing only: skip the browser, use these odds")
    sub.add_parser("listen", help="watch the Telegram channel")
    s = sub.add_parser("settle")
    s.add_argument("ticket_id")
    s.add_argument("result", choices=["won", "lost", "void"])
    sub.add_parser("stats")
    sub.add_parser("calibrate", help="open SportyBet with the Playwright inspector")
    a = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler("betbot.log")])
    cfg = load_cfg(a.config)
    db = Store()
    now = datetime.now(ZoneInfo(cfg["timezone"]))

    if a.cmd == "run":
        process(open(a.file, encoding="utf-8").read(), cfg, db, a.odds)
    elif a.cmd == "listen":
        listen(cfg, db)
    elif a.cmd == "settle":
        print("P&L:", db.settle(a.ticket_id, a.result, now))
    elif a.cmd == "stats":
        for r in db.stats():
            print(dict(r))
    elif a.cmd == "calibrate":
        with SportyBet(cfg["sportybet"]["profile_dir"], False) as sb:
            sb.calibrate()


if __name__ == "__main__":
    main()
