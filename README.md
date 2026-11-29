# Sportybet auto-bettor

Reads "BEST TICKET" predictions from a Telegram channel, applies stake and risk rules, and places the bet on SportyBet (Nigeria) with browser automation (Playwright).

**Default mode is paper**: everything runs except the final "Place bet" click. Switch `mode: live` in `config.yaml` only after weeks of paper results.

## Setup

```
pip install -r requirements.txt
playwright install chromium
```

## Commands

```
python main.py run sample_ticket.txt --odds 2.1   # test the rules with fake odds, no browser
python main.py calibrate                          # open SportyBet with the Playwright inspector
python main.py listen                             # watch the Telegram channel
python main.py settle BP1129-BEST3 won            # record a result (won | lost | void)
python main.py stats                              # P&L summary
```

## Files

- `ticket_parser.py` turns the ticket message into legs, kickoff times and probabilities
- `rules.py` filters, kill switches, EV check and stake sizing
- `store.py` SQLite log of every ticket and result
- `sportybet.py` browser executor. **Selectors are uncalibrated** and must be checked on the live site
- `main.py` runner and CLI
- `config.yaml` all rules and stakes

## Warnings

- Automated betting likely breaks SportyBet's terms; accounts can be limited or frozen. Use a small account.
- Never commit `config.yaml` with real Telegram keys, `sporty_profile/`, `betbot.db` or `betbot_session.session`.
