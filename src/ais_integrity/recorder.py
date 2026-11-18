#!/usr/bin/env python3
"""
Record live AIS data from aisstream.io to JSON Lines files.

Usage examples (load the key from the git-ignored .env; never type it on the command line,
where it would be saved to shell history):
    set -a; source .env; set +a
    ais-record --area manila --minutes 30          # coverage check
    ais-record --area ph                           # run until Ctrl+C
    ais-record --bbox 13.4 120.6 13.9 121.3        # custom box: LAT_MIN LON_MIN LAT_MAX LON_MAX

Output: one .jsonl file per UTC hour in ./data/raw/, one JSON message per line, plus
connections.jsonl recording when the feed connection was up (see connections.py).
Receive-only. This script never transmits anything over RF.
"""

from __future__ import annotations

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
    sys.exit('Missing dependency. Run:  pip install -e ".[dev]"')

from ais_integrity.connections import LOG_NAME, ConnectionLog

STREAM_URL = "wss://stream.aisstream.io/v0/stream"

# Bounding boxes: [[lat_min, lon_min], [lat_max, lon_max]]  (latitude first)
AREAS = {
    "manila": [[14.3, 120.5], [14.9, 121.0]],     # Manila Bay
    "batangas": [[13.4, 120.6], [13.9, 121.3]],   # Batangas Bay / Verde Island Passage
    "cebu": [[10.1, 123.7], [10.5, 124.1]],       # Cebu port approaches
    "ph": [[4.5, 116.0], [21.5, 127.0]],          # Whole archipelago (rough)
}

# Seconds to wait for the websocket handshake. The free service sometimes takes ~15 s to
# answer the upgrade request (measured 2026-11-19), so 10 s caused every attempt to fail.
DEFAULT_OPEN_TIMEOUT = 30

DEFAULT_TYPES = ["PositionReport", "ShipStaticData",
                 "StandardClassBPositionReport", "ExtendedClassBPositionReport"]


def validate_bbox(bbox: list[list[float]]) -> list[list[float]]:
    """Check [[lat_min, lon_min], [lat_max, lon_max]]. Raises ValueError with a readable reason.

    Catches the easy mistake of swapping latitude and longitude: aisstream.io puts latitude
    first, unlike GeoJSON and most GIS tools.
    """
    (lat_min, lon_min), (lat_max, lon_max) = bbox
    for lat in (lat_min, lat_max):
        if not -90 <= lat <= 90:
            raise ValueError(f"latitude {lat} is outside -90..90 (latitude comes first)")
    for lon in (lon_min, lon_max):
        if not -180 <= lon <= 180:
            raise ValueError(f"longitude {lon} is outside -180..180")
    if lat_min >= lat_max or lon_min >= lon_max:
        raise ValueError("box must be LAT_MIN LON_MIN LAT_MAX LON_MAX with min < max")
    return bbox


def build_subscription(api_key: str, bbox: list[list[float]], types: list[str]) -> dict:
    """Subscription message for aisstream.io. Contains the API key: never log or print it."""
    subscription = {"APIKey": api_key, "BoundingBoxes": [bbox]}
    if types:  # omit the filter entirely to receive every message type
        subscription["FilterMessageTypes"] = types
    return subscription


def parse_frame(raw: str | bytes) -> dict | None:
    """Decode one server frame. Returns None for anything that isn't a JSON object.

    The server sends binary frames containing UTF-8 JSON. A single malformed frame should be
    skipped and counted, not crash a multi-hour recording.
    """
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        msg = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return msg if isinstance(msg, dict) else None


class Stats:
    def __init__(self):
        self.start = time.time()
        self.total = 0
        self.by_type = {}
        self.mmsis = set()
        self.bad_frames = 0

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
                f"{len(self.mmsis):5d} unique vessels | {rate:6.1f} msgs/min"
                f"{f' | {self.bad_frames} bad frames' if self.bad_frames else ''}")

    def summary(self):
        lines = ["", "=== Session summary ===", self.line(), "Messages by type:"]
        for t, n in sorted(self.by_type.items(), key=lambda x: -x[1]):
            lines.append(f"  {t:32s} {n}")
        return "\n".join(lines)


def out_path(out_dir: Path) -> Path:
    hour = datetime.now(timezone.utc).strftime("%Y%m%d_%H")
    return out_dir / f"ais_{hour}UTC.jsonl"


async def record(api_key, bbox, types, out_dir, minutes, stop_event,
                 open_timeout=DEFAULT_OPEN_TIMEOUT):
    stats = Stats()
    out_dir.mkdir(parents=True, exist_ok=True)
    conn_log = ConnectionLog(out_dir / LOG_NAME)
    conn_log.event("session_start", bbox=bbox, types=types or "all",
                   minutes=minutes, open_timeout=open_timeout)
    deadline = time.time() + minutes * 60 if minutes else None
    backoff = 2
    connected = False

    subscription = build_subscription(api_key, bbox, types)

    try:
        while not stop_event.is_set():
            try:
                # websockets negotiates permessage-deflate compression by default.
                async with websockets.connect(STREAM_URL, open_timeout=open_timeout) as ws:
                    # Must send the subscription within 3 seconds of connecting.
                    await ws.send(json.dumps(subscription))
                    connected = True
                    conn_log.event("connected")
                    print(f"Connected. Subscribed to box {bbox}. Writing to {out_dir}/")
                    backoff = 2
                    last_report = time.time()
                    stop_reason = "stopped"  # Ctrl+C / SIGTERM unless set otherwise below

                    while not stop_event.is_set():
                        if deadline and time.time() >= deadline:
                            stop_reason = "deadline"
                            stop_event.set()
                            break
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=5)
                        except asyncio.TimeoutError:
                            pass
                        else:
                            msg = parse_frame(raw)
                            if msg is None:
                                stats.bad_frames += 1
                            elif "error" in msg:
                                print(f"Server error: {msg['error']}")
                                stop_reason = f"server_error: {msg['error']}"
                                stop_event.set()
                                break
                            elif msg.get("MessageType") == "SubscriptionConfirmation":
                                print("Subscription confirmed by server.")
                            elif msg.get("MessageType"):
                                msg["_received_utc"] = datetime.now(timezone.utc).isoformat()
                                with open(out_path(out_dir), "a", encoding="utf-8") as f:
                                    f.write(json.dumps(msg) + "\n")
                                stats.add(msg)

                        if time.time() - last_report >= 60:
                            print(stats.line())
                            last_report = time.time()

                conn_log.event("disconnected", reason=stop_reason, expected=True)
                connected = False

            except (OSError, websockets.exceptions.WebSocketException) as e:
                if connected:
                    conn_log.event("disconnected", reason=repr(e), expected=False)
                    connected = False
                else:
                    conn_log.event("connect_failed", reason=repr(e))
                if stop_event.is_set():
                    break
                print(f"Connection problem: {e!r}. Reconnecting in {backoff}s...")
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60)
    finally:
        # Runs even on an unexpected crash, so the log always shows where the session ended.
        if connected:
            conn_log.event("disconnected", reason="session_end", expected=True)
        conn_log.event("session_end", messages=stats.total, bad_frames=stats.bad_frames)

    print(stats.summary())


def non_negative_float(text: str) -> float:
    value = float(text)
    if value < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return value


def positive_float(text: str) -> float:
    value = float(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be more than 0")
    return value


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Record live AIS from aisstream.io")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--area", choices=AREAS.keys(), default="manila",
                   help="Preset area (default: manila)")
    g.add_argument("--bbox", nargs=4, type=float,
                   metavar=("LAT_MIN", "LON_MIN", "LAT_MAX", "LON_MAX"),
                   help="Custom bounding box")
    p.add_argument("--minutes", type=non_negative_float, default=0,
                   help="Stop after N minutes (0 = run until Ctrl+C)")
    p.add_argument("--out", default="data/raw", help="Output folder")
    p.add_argument("--open-timeout", type=positive_float, default=DEFAULT_OPEN_TIMEOUT,
                   help=f"Seconds to wait for the server handshake (default: {DEFAULT_OPEN_TIMEOUT})")
    p.add_argument("--all-types", action="store_true",
                   help="Record every message type, not just positions + static data")
    args = p.parse_args(argv)

    if args.bbox:
        la1, lo1, la2, lo2 = args.bbox
        bbox = [[la1, lo1], [la2, lo2]]
    else:
        bbox = AREAS[args.area]
    try:
        validate_bbox(bbox)
    except ValueError as e:
        p.error(f"invalid bounding box: {e}")

    api_key = os.environ.get("AISSTREAM_API_KEY", "").strip()
    if not api_key:
        sys.exit("AISSTREAM_API_KEY is not set. Load it from .env:  set -a; source .env; set +a")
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
                   args.minutes, stop_event, open_timeout=args.open_timeout))
    except KeyboardInterrupt:
        pass
    finally:
        loop.close()


if __name__ == "__main__":
    main()
