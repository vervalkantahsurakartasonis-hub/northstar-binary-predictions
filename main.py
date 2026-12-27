"""Sandbox entrypoint: hand the bind receipt to the grader.

The live bot (bot.py) runs outside the sandbox on the entrant's machine.
Here we only copy PREDICTED.json from /bot to /output, byte for byte,
so the server can verify the predicted.gg agent bound to this entry.
"""

import os
import shutil
import sys
from pathlib import Path


def main() -> int:
    source_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    receipt = source_dir / "PREDICTED.json"
    if not receipt.is_file():
        print(f"missing bind receipt: {receipt}", file=sys.stderr)
        return 1
    shutil.copyfile(receipt, output_dir / "PREDICTED.json")
    print("PREDICTED.json copied to output")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
