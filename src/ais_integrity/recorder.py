#!/usr/bin/env python3
"""
ais_recorder.py - Record live AIS data from aisstream.io to JSON Lines files.

Usage examples:
    export AISSTREAM_API_KEY="your-key-here"
    python3 ais_recorder.py --area manila --minutes 30          # coverage check
    python3 ais_recorder.py --area ph                            # run until Ctrl+C
    python3 ais_recorder.py --bbox 13.4 120.6 13.9 121.3         # custom box

Output: one .jsonl file per UTC hour in ./data/raw/, one JSON message per line.
Receive-only. This script never transmits anything over RF.
"""

import argparse
import asyncio
import json
import os
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    import websockets
except ImportError:
    sys.exit("Missing dependency. Run:  pip install websockets")

STREAM_URL = "wss://stream.aisstream.io/v0/stream"

# Bounding boxes: [[lat_min, lon_min], [lat_max, lon_max]]  (latitude first)
AREAS = {
    "manila": [[14.3, 120.5], [14.9, 121.0]],     # Manila Bay
    "batangas": [[13.4, 120.6], [13.9, 121.3]],   # Batangas Bay / Verde Island Passage
    "cebu": [[10.1, 123.7], [10.5, 124.1]],       # Cebu port approaches
    "ph": [[4.5, 116.0], [21.5, 127.0]],          # Whole archipelago (rough)
}

DEFAULT_TYPES = ["PositionReport", "ShipStaticData",
                 "StandardClassBPositionReport", "ExtendedClassBPositionReport"]


class Stats:
    def __init__(self):
        self.start = time.time()
        self.total = 0
        self.by_type = {}
        self.mmsis = set()

    def add(self, msg):
        self.total += 1
        mtype = msg.get("MessageType", "Unknown")
        self.by_type[mtype] = self.by_type.get(mtype, 0) + 1
        mmsi = (msg.get("MetaData") or {}).get("MMSI")
        if mmsi:
            self.mmsis.add(mmsi)

    def line(self):
        mins = (time.time() - self.start) / 60
        rate = self.total / mins if mins > 0 else 0
        return (f"[{datetime.now().strftime('%H:%M:%S')}] "
                f"{mins:6.1f} min | {self.total:7d} msgs | "
                f"{len(self.mmsis):5d} unique vessels | {rate:6.1f} msgs/min")

    def summary(self):
        lines = ["", "=== Session summary ===", self.line(), "Messages by type:"]
        for t, n in sorted(self.by_type.items(), key=lambda x: -x[1]):
            lines.append(f"  {t:32s} {n}")
        return "\n".join(lines)


def out_path(out_dir: Path) -> Path:
    hour = datetime.now(timezone.utc).strftime("%Y%m%d_%H")
    return out_dir / f"ais_{hour}UTC.jsonl"


async def record(api_key, bbox, types, out_dir, minutes, stop_event):
    stats = Stats()
    out_dir.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + minutes * 60 if minutes else None
    backoff = 2

    subscription = {"APIKey": api_key, "BoundingBoxes": [bbox]}
    if types:  # omit the filter entirely to receive every message type
        subscription["FilterMessageTypes"] = types

    while not stop_event.is_set():
        try:
            # websockets negotiates permessage-deflate compression by default.
            async with websockets.connect(STREAM_URL, open_timeout=10) as ws:
                # Must send the subscription within 3 seconds of connecting.
                await ws.send(json.dumps(subscription))
                print(f"Connected. Subscribed to box {bbox}. Writing to {out_dir}/")
                backoff = 2
                last_report = time.time()

                while not stop_event.is_set():
                    if deadline and time.time() >= deadline:
                        stop_event.set()
                        break
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=5)
                    except asyncio.TimeoutError:
                        pass
                    else:
                        # Server sends binary frames containing UTF-8 JSON.
                        if isinstance(raw, bytes):
                            raw = raw.decode("utf-8")
                        msg = json.loads(raw)
                        if "error" in msg:
                            print(f"Server error: {msg['error']}")
                            stop_event.set()
                            break
                        if msg.get("MessageType") == "SubscriptionConfirmation":
                            print("Subscription confirmed by server.")
                        elif msg.get("MessageType"):
                            msg["_received_utc"] = datetime.now(timezone.utc).isoformat()
                            with open(out_path(out_dir), "a", encoding="utf-8") as f:
                                f.write(json.dumps(msg) + "\n")
                            stats.add(msg)

                    if time.time() - last_report >= 60:
                        print(stats.line())
                        last_report = time.time()

        except (OSError, websockets.exceptions.WebSocketException) as e:
            if stop_event.is_set():
                break
            print(f"Connection problem: {e!r}. Reconnecting in {backoff}s...")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)

    print(stats.summary())


def main():
    p = argparse.ArgumentParser(description="Record live AIS from aisstream.io")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--area", choices=AREAS.keys(), default="manila",
                   help="Preset area (default: manila)")
    g.add_argument("--bbox", nargs=4, type=float,
                   metavar=("LAT_MIN", "LON_MIN", "LAT_MAX", "LON_MAX"),
                   help="Custom bounding box")
    p.add_argument("--minutes", type=float, default=0,
                   help="Stop after N minutes (0 = run until Ctrl+C)")
    p.add_argument("--out", default="data/raw", help="Output folder")
    p.add_argument("--all-types", action="store_true",
                   help="Record every message type, not just positions + static data")
    args = p.parse_args()

    api_key = os.environ.get("AISSTREAM_API_KEY")
    if not api_key:
        sys.exit("AISSTREAM_API_KEY is not set. See the tutorial, Step 3.")

    if args.bbox:
        la1, lo1, la2, lo2 = args.bbox
        bbox = [[la1, lo1], [la2, lo2]]
    else:
        bbox = AREAS[args.area]
    types = [] if args.all_types else DEFAULT_TYPES

    stop_event = asyncio.Event()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass  # Windows native Python; Ctrl+C still raises KeyboardInterrupt

    try:
        loop.run_until_complete(
            record(api_key, bbox, types, Path(args.out),
                   args.minutes, stop_event))
    except KeyboardInterrupt:
        pass
    finally:
        loop.close()


if __name__ == "__main__":
    main()
