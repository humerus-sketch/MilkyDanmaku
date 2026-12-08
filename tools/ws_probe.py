"""Check the same DMJ v1 ready frame and upstream status used by the desktop client."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import DEFAULT_FEED_URL
from app.feeds.dmj_feed import probe_dmj


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?", default=DEFAULT_FEED_URL)
    args = parser.parse_args()
    token = getpass.getpass("DMJ receiver token: ")
    ok, result, online = await probe_dmj(args.url, token)
    if not ok:
        print(f"DMJ connection failed ({result})", file=sys.stderr)
        return 1
    print("DMJ ready. Bilibili upstream is " + ("online." if online else "offline."))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
