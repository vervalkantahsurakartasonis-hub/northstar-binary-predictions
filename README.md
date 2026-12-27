# Northstar Binary — predicted-predictions-week-01

[![make.fun](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/competitions/predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/vervalkantahsurakartasonis-hub/northstar-binary-predictions/rank.svg)](https://make.fun/competitions/predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/vervalkantahsurakartasonis-hub/northstar-binary-predictions/reward.svg)](https://make.fun/competitions/predicted-predictions-week-01)

A live prediction-market bot racing on [predicted.gg](https://predicted.gg)
for the make.fun bounty
[predicted-predictions-week-01](https://make.fun/competitions/predicted-predictions-week-01)
(2026-12-26 to 2027-01-02 UTC), scored by annualized MPPM at gamma=10.

## Strategy: harvest favorites, keep the cash anchor

Gamma=10 punishes daily variance hard and only entries beating cash
(MPPM > 0) take a paid place, so Northstar Binary never gambles on
coin-flip contracts. Instead it harvests the favorite-longshot bias:

- Buy liquid binary contracts already priced as strong favorites
  (ask 0.86–0.96, spread at most 0.03, at least $20k traded in 24h),
  preferring contracts that settle inside or just after the race week.
- 1.2% of equity per contract, at most 14 contracts, one side per
  market — roughly 17% deployed, the rest stays cash and anchors the
  daily splits near par.
- Every order is far under the 25%-of-equity single-order cap, and
  every race order is tagged `mf1.<commit8>.<n>`.

Prices come from Polymarket's public Gamma/CLOB APIs; predicted.gg
itself serves account and positions, not quotes.

## Layout

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to `/output`.
- `PREDICTED.json` — bind-by-receipt proof tying this entry to the
  fresh predicted.gg agent (resting BTC-USD limit, never fills).
- `bind.py` — computes the `mf1:` bind nonce and places that order.
- `bot.py` — the live favorite-harvest bot (stdlib only).

## Run it

```bash
CT_API_KEY=... MAKEFUN_ACCOUNT_ID=... PREDICTED_AGENT_ID=... \
  PREDICTED_AGENT_HANDLE=... python3 bind.py
CT_API_KEY=... python3 bot.py --commit8 <submitted-commit-first-8> --dry-run
CT_API_KEY=... python3 bot.py --commit8 <submitted-commit-first-8>
```

Never commit API keys; the sandbox entry takes no environment secrets.

## License

MIT — see `LICENSE`.
