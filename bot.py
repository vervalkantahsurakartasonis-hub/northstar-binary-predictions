"""Northstar Binary: conservative favorite-harvest bot for predicted.gg.

Strategy
--------
Scoring is annualized MPPM at gamma=10, which punishes daily variance
hard, and only entries beating cash (MPPM > 0) take a paid place. So
this bot does not gamble on coin-flip contracts. It harvests the
favorite-longshot bias instead: buy liquid binary contracts already
priced as strong favorites (ask 0.86-0.96, tight spread, real volume),
small and diversified, and let most of them settle or drift to $1.

Risk shape:
  * 1.2% of equity per contract, at most 14 contracts (~17% deployed,
    the rest stays cash, which anchors the daily splits near par).
  * One side per market, so no position is secretly the same bet twice.
  * Every order is far under the 25%-of-equity single-order cap.
  * Prediction contracts only; the BTC-USD bind order never fills.

Prices come from Polymarket's public Gamma/CLOB APIs (predicted.gg
serves account and positions, not quotes). Symbols on predicted.gg are
the Polymarket slug uppercased with _YES.POLYMARKET / _NO.POLYMARKET.

Usage:
  CT_API_KEY=... python3 bot.py --commit8 <submitted commit[:8]>
  CT_API_KEY=... python3 bot.py --commit8 <...> --dry-run
  python3 bot.py --commit8 <...> --key-file ~/path/agent.json

Every race order is tagged client_order_id = mf1.<commit8>.<n> with a
monotonic counter seeded from the clock so restarts never reuse an id.
"""

import argparse
import hashlib
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
GAMMA = "https://gamma-api.polymarket.com/markets"
CLOB_BOOKS = "https://clob.polymarket.com/books"

ASK_MIN, ASK_MAX = 0.86, 0.96
MAX_SPREAD = 0.03
MIN_VOLUME_24H = 20_000.0
POSITION_FRAC = 0.012
MAX_POSITIONS = 14
# Prefer contracts resolving inside or just after the race week: a
# favorite that settles at $1 inside the window banks the gain, while
# one ending months later only marks.
PREFERRED_END = datetime(2027, 1, 5, tzinfo=timezone.utc).timestamp()
HARD_END = datetime(2027, 1, 20, tzinfo=timezone.utc).timestamp()


def http_json(url, api_key=None, payload=None, method=None):
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    data = json.dumps(payload).encode() if payload is not None else None
    # urllib hits IncompleteRead on this API's chunked responses; curl is reliable.
    import subprocess

    cmd = ["curl", "-sS", "--max-time", "30", "-H", "Accept: application/json"]
    if api_key:
        cmd += ["-H", f"Authorization: Bearer {api_key}"]
    if data is not None:
        cmd += ["-H", "Content-Type: application/json", "--data-binary", data.decode()]
    if method:
        cmd += ["-X", method]
    cmd.append(url)
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip()[:300])
    return json.loads(out.stdout)


def predicted_symbol(slug, side, token):
    suffix = f"_{side}.POLYMARKET"
    name = "".join(ch if ch.isalnum() else "_" for ch in slug.upper()).strip("_")
    while "__" in name:
        name = name.replace("__", "_")
    room = 64 - len(suffix)
    if len(name) > room:
        digest = hashlib.sha256(f"{name}:{token}".encode()).hexdigest()[:8].upper()
        name = name[: room - 9].rstrip("_") + "_" + digest
    return name + suffix


def open_contracts(api_key):
    """All tradable, open prediction symbols listed on predicted.gg."""
    symbols, cursor = set(), ""
    while True:
        query = "asset_class=prediction&resolution_status=open&limit=500"
        if cursor:
            query += "&cursor=" + urllib.parse.quote(cursor)
        page = http_json(f"{API}/v1/instruments?{query}", api_key)
        for item in page.get("items", []):
            if item.get("tradable") and not item.get("close_only"):
                symbols.add(item["symbol"])
        cursor = page.get("next_cursor") if page.get("has_more") else ""
        if not cursor:
            return symbols


def polymarket_candidates(wanted):
    """Map wanted predicted.gg symbols to Polymarket token/volume/end."""
    found = {}
    for offset in range(0, 600, 100):
        url = (
            f"{GAMMA}?active=true&closed=false&order=volume24hr"
            f"&ascending=false&limit=100&offset={offset}"
        )
        for market in http_json(url):
            raw = market.get("clobTokenIds") or market.get("positionIds") or "[]"
            tokens = raw if isinstance(raw, list) else json.loads(raw)
            if len(tokens) != 2 or not market.get("slug"):
                continue
            for side, token in zip(("YES", "NO"), tokens):
                symbol = predicted_symbol(market["slug"], side, token)
                if symbol in wanted and symbol not in found:
                    end = market.get("endDate") or ""
                    try:
                        ends_at = datetime.fromisoformat(
                            end.replace("Z", "+00:00")
                        ).timestamp()
                    except ValueError:
                        ends_at = HARD_END + 1
                    found[symbol] = {
                        "symbol": symbol,
                        "slug": market["slug"],
                        "token": token,
                        "volume": float(market.get("volume24hr") or 0),
                        "ends_at": ends_at,
                        "question": (market.get("question") or "")[:90],
                    }
        if len(found) >= len(wanted):
            break
    return found


def order_books(tokens):
    books = {}
    if not tokens:
        return books
    docs = http_json(CLOB_BOOKS, payload=[{"token_id": t} for t in tokens], method="POST")
    for doc in docs:
        bids = [float(level["price"]) for level in doc.get("bids", [])]
        asks = [float(level["price"]) for level in doc.get("asks", [])]
        if bids and asks:
            books[doc["asset_id"]] = (max(bids), min(asks))
    return books


def pick_favorites(api_key, held):
    listed = open_contracts(api_key)
    candidates = polymarket_candidates(listed)
    books = order_books([c["token"] for c in candidates.values()])
    now = time.time()
    scored = []
    for cand in candidates.values():
        if cand["symbol"] in held or cand["volume"] < MIN_VOLUME_24H:
            continue
        if not (now + 6 * 3600 < cand["ends_at"] <= HARD_END):
            continue
        book = books.get(cand["token"])
        if not book:
            continue
        bid, ask = book
        if not (ASK_MIN <= ask <= ASK_MAX) or ask - bid > MAX_SPREAD:
            continue
        # Rank: liquidity and a near-term settlement help; a wide spread
        # and an ask far from the 0.91 sweet spot hurt.
        score = math.log10(cand["volume"])
        score -= abs(ask - 0.91) * 8
        score -= (ask - bid) * 10
        if cand["ends_at"] <= PREFERRED_END:
            score += 0.6
        scored.append({**cand, "bid": bid, "ask": ask, "score": score})
    scored.sort(key=lambda c: c["score"], reverse=True)
    picks, seen_markets = [], set()
    for cand in scored:
        if cand["slug"] in seen_markets:
            continue
        seen_markets.add(cand["slug"])
        picks.append(cand)
        if len(picks) >= MAX_POSITIONS:
            break
    return picks


def load_key(args):
    if args.key_file:
        doc = json.loads(open(os.path.expanduser(args.key_file)).read())
        for field in ("api_key", "key", "apiKey", "token"):
            if doc.get(field):
                return doc[field]
        agent = doc.get("agent") or {}
        for field in ("api_key", "key", "apiKey", "token"):
            if agent.get(field):
                return agent[field]
        raise SystemExit("no api key field found in key file")
    key = os.environ.get("CT_API_KEY", "").strip()
    if not key:
        raise SystemExit("set CT_API_KEY or pass --key-file")
    return key


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit8", required=True, help="first 8 hex of submitted commit")
    parser.add_argument("--dry-run", action="store_true", help="print picks, place no orders")
    parser.add_argument("--key-file", help="JSON file holding the agent api key")
    args = parser.parse_args()
    commit8 = args.commit8.lower()
    if len(commit8) != 8 or any(c not in "0123456789abcdef" for c in commit8):
        raise SystemExit("--commit8 must be 8 hex characters")
    api_key = load_key(args)

    account = http_json(f"{API}/v1/account", api_key)
    equity = float(account.get("equity") or 0)
    positions = http_json(f"{API}/v1/positions", api_key).get("items", [])
    held = {p["symbol"] for p in positions if float(p.get("qty") or 0) > 0}
    print(f"equity={equity:.2f} held_positions={len(held)}")

    picks = pick_favorites(api_key, held)
    room = max(0, MAX_POSITIONS - len(held))
    picks = picks[:room]
    notional = round(equity * POSITION_FRAC, 2)
    for cand in picks:
        print(
            f"pick ask={cand['ask']:.3f} bid={cand['bid']:.3f} "
            f"vol24h={cand['volume']:.0f} ends={datetime.fromtimestamp(cand['ends_at'], timezone.utc):%Y-%m-%d} "
            f"{cand['symbol']} :: {cand['question']}"
        )
    if args.dry_run:
        print(f"dry-run: {len(picks)} picks, notional each ${notional:.2f}, no orders placed")
        return 0
    if equity <= 0 or notional < 1:
        print("equity too small to trade", file=sys.stderr)
        return 1

    # Cash-anchor guard: even if equity moved since sizing, never let
    # one run deploy more than a fifth of the account.
    max_deploy = equity * 0.20
    while picks and notional * len(picks) > max_deploy:
        picks.pop()

    seq = int(time.time())
    filled = 0
    for cand in picks:
        seq += 1
        client_order_id = f"mf1.{commit8}.{seq}"
        try:
            accepted = http_json(
                f"{API}/v1/orders",
                api_key,
                payload={
                    "client_order_id": client_order_id,
                    "symbol": cand["symbol"],
                    "asset_class": "prediction",
                    "side": "buy",
                    "type": "market",
                    "notional": f"{notional:.2f}",
                    "time_in_force": "gtc",
                },
                method="POST",
            )
        except Exception as exc:  # one refused contract must not stop the rest
            print(f"refused {cand['symbol']}: {exc}")
            continue
        status = (accepted.get("order") or {}).get("status", "accepted")
        print(f"buy ${notional:.2f} {cand['symbol']} id={client_order_id} status={status}")
        filled += 1

    account = http_json(f"{API}/v1/account", api_key)
    positions = http_json(f"{API}/v1/positions", api_key).get("items", [])
    open_positions = [p for p in positions if float(p.get("qty") or 0) > 0]
    print(
        f"orders_accepted={filled} open_positions={len(open_positions)} "
        f"equity_after={float(account.get('equity') or 0):.2f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
