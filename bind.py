"""Bind a fresh predicted.gg agent to this make.fun entry by receipt.

Computes the deterministic mf1: nonce from the competition slug, the
make.fun account id and the predicted.gg agent id, places one resting
BTC-USD limit buy far below touch (qty 0.0001 at $1, gtc) carrying that
nonce as client_order_id, and writes {handle, order, receipt} to
PREDICTED.json at the repository root. The order never fills, so it
adds no out-of-class fill to the race record.

Environment (never commit keys):
  CT_API_KEY             predicted.gg agent API key
  MAKEFUN_ACCOUNT_ID     make.fun account id
  PREDICTED_AGENT_ID     predicted.gg agent id (agt_...)
  PREDICTED_AGENT_HANDLE predicted.gg agent handle
  PREDICTED_API_URL      optional, defaults to https://api.predicted.gg
"""

import base64
import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

SLUG = "predicted-predictions-week-01"


def bind_nonce(account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}"
    digest = hashlib.sha256(preimage.encode("utf-8")).digest()
    encoded = base64.b32encode(digest).decode("ascii").lower().rstrip("=")
    return "mf1:" + encoded[:40]


def post_order(base_url: str, api_key: str, payload: dict) -> dict:
    request = urllib.request.Request(
        base_url.rstrip("/") + "/v1/orders",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    try:
        api_key = os.environ["CT_API_KEY"]
        account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
        agent_id = os.environ["PREDICTED_AGENT_ID"]
        handle = os.environ["PREDICTED_AGENT_HANDLE"]
    except KeyError as missing:
        print(f"missing environment variable: {missing}", file=sys.stderr)
        return 1
    base_url = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
    nonce = bind_nonce(account_id, agent_id)
    accepted = post_order(
        base_url,
        api_key,
        {
            "client_order_id": nonce,
            "symbol": "BTC-USD",
            "asset_class": "crypto",
            "side": "buy",
            "type": "limit",
            "qty": "0.0001",
            "limit_price": "1",
            "time_in_force": "gtc",
        },
    )
    if "order" not in accepted or "receipt" not in accepted:
        print(f"unexpected order response keys: {sorted(accepted)}", file=sys.stderr)
        return 1
    out = Path(__file__).resolve().parent / "PREDICTED.json"
    out.write_text(
        json.dumps(
            {"handle": handle, "order": accepted["order"], "receipt": accepted["receipt"]},
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"bound @{handle} nonce={nonce} order={accepted['receipt'].get('order_id')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
