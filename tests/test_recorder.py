"""Tests for the recorder. No network: the websocket is replaced by an in-memory fake, and
conftest.py blocks real sockets as a backstop. The API key used here is a dummy string."""

import asyncio
import json

import pytest

from ais_integrity import recorder
from ais_integrity.recorder import (
    AREAS,
    build_subscription,
    parse_frame,
    validate_bbox,
)

DUMMY_KEY = "test-key-not-real"


# --- validate_bbox ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", sorted(AREAS))
def test_every_preset_area_is_valid(name):
    validate_bbox(AREAS[name])


@pytest.mark.parametrize("bbox, reason", [
    ([[120.5, 14.3], [121.0, 14.9]], "latitude"),   # lon/lat swapped: 120 is not a latitude
    ([[14.3, 120.5], [14.9, 181.0]], "longitude"),
    ([[14.9, 120.5], [14.3, 121.0]], "min < max"),  # corners reversed
])
def test_invalid_boxes_are_rejected(bbox, reason):
    with pytest.raises(ValueError, match=reason):
        validate_bbox(bbox)


# --- build_subscription ----------------------------------------------------------------------

def test_subscription_puts_latitude_first_and_filters_types():
    sub = build_subscription(DUMMY_KEY, AREAS["manila"], ["PositionReport"])
    assert sub == {
        "APIKey": DUMMY_KEY,
        "BoundingBoxes": [[[14.3, 120.5], [14.9, 121.0]]],
        "FilterMessageTypes": ["PositionReport"],
    }


def test_subscription_omits_filter_when_all_types_requested():
    assert "FilterMessageTypes" not in build_subscription(DUMMY_KEY, AREAS["manila"], [])


# --- parse_frame -----------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    (b'{"MessageType": "PositionReport"}', {"MessageType": "PositionReport"}),
    ('{"MessageType": "PositionReport"}', {"MessageType": "PositionReport"}),
    (b"{truncated", None),
    (b"\xff\xfe", None),       # not UTF-8
    ("[1, 2, 3]", None),       # valid JSON but not an object
])
def test_parse_frame(raw, expected):
    assert parse_frame(raw) == expected


# --- main: argument and key handling ---------------------------------------------------------

def test_missing_api_key_exits_before_connecting(monkeypatch):
    monkeypatch.delenv("AISSTREAM_API_KEY", raising=False)
    with pytest.raises(SystemExit) as exc:
        recorder.main(["--area", "manila", "--minutes", "1"])
    assert "AISSTREAM_API_KEY is not set" in str(exc.value.code)


def test_swapped_bbox_is_rejected_on_the_command_line(capsys):
    with pytest.raises(SystemExit) as exc:
        recorder.main(["--bbox", "120.5", "14.3", "121.0", "14.9"])
    assert exc.value.code == 2
    assert "latitude" in capsys.readouterr().err


def test_negative_minutes_rejected():
    with pytest.raises(SystemExit) as exc:
        recorder.main(["--minutes", "-5"])
    assert exc.value.code == 2


# --- record(): full loop against a fake websocket --------------------------------------------

class FakeWebSocket:
    def __init__(self, frames):
        self.frames = list(frames)
        self.sent = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def send(self, data):
        self.sent.append(json.loads(data))

    async def recv(self):
        if self.frames:
            return self.frames.pop(0)
        await asyncio.sleep(3600)  # behave like a quiet stream


def run_record(monkeypatch, tmp_path, frames):
    ws = FakeWebSocket(frames)
    ws.connect_kwargs = None

    def fake_connect(*args, **kwargs):
        ws.connect_kwargs = kwargs
        return ws

    monkeypatch.setattr(recorder.websockets, "connect", fake_connect)
    asyncio.run(recorder.record(DUMMY_KEY, AREAS["manila"], recorder.DEFAULT_TYPES,
                                tmp_path, minutes=0, stop_event=asyncio.Event()))
    lines = [json.loads(l) for f in sorted(tmp_path.glob("ais_*.jsonl")) for l in f.read_text().splitlines()]
    return ws, lines


def read_events(tmp_path):
    return [json.loads(l) for l in (tmp_path / "connections.jsonl").read_text().splitlines()]


def test_record_saves_messages_skips_confirmation_and_survives_bad_frames(monkeypatch, tmp_path, capsys):
    frames = [
        b'{"MessageType": "SubscriptionConfirmation"}',
        b'{"MessageType": "PositionReport", "MetaData": {"MMSI": 999000001}}',
        b"{not json",
        b'{"MessageType": "ShipStaticData", "MetaData": {"MMSI": 999000002}}',
        b'{"error": "stop the test"}',  # server error ends the run
    ]
    ws, lines = run_record(monkeypatch, tmp_path, frames)

    assert ws.sent[0]["APIKey"] == DUMMY_KEY          # subscription sent first
    assert [l["MessageType"] for l in lines] == ["PositionReport", "ShipStaticData"]
    assert all("_received_utc" in l for l in lines)
    out = capsys.readouterr().out
    assert "1 bad frames" in out
    assert DUMMY_KEY not in out                         # key never printed


def test_record_uses_the_default_handshake_timeout(monkeypatch, tmp_path):
    ws, _ = run_record(monkeypatch, tmp_path, [b'{"error": "stop"}'])
    assert ws.connect_kwargs["open_timeout"] == recorder.DEFAULT_OPEN_TIMEOUT


@pytest.mark.parametrize("value", ["0", "-1"])
def test_non_positive_open_timeout_rejected(value):
    with pytest.raises(SystemExit) as exc:
        recorder.main(["--open-timeout", value])
    assert exc.value.code == 2


# --- connection log --------------------------------------------------------------------------

def test_connection_log_records_a_clean_session(monkeypatch, tmp_path):
    run_record(monkeypatch, tmp_path, [b'{"error": "stop"}'])
    events = read_events(tmp_path)
    assert [e["event"] for e in events] == ["session_start", "connected", "disconnected", "session_end"]
    assert events[2]["expected"] is True
    assert events[2]["reason"].startswith("server_error")
    assert all("utc" in e for e in events)


def test_connection_log_never_contains_the_api_key(monkeypatch, tmp_path):
    run_record(monkeypatch, tmp_path, [b'{"error": "stop"}'])
    assert DUMMY_KEY not in (tmp_path / "connections.jsonl").read_text()


class DroppingWebSocket(FakeWebSocket):
    """Delivers its frames, then the connection drops like a real network failure."""

    async def recv(self):
        if self.frames:
            return self.frames.pop(0)
        raise recorder.websockets.exceptions.ConnectionClosedError(None, None)


def test_failed_connect_then_drop_then_reconnect_are_all_logged(monkeypatch, tmp_path):
    attempts = iter([
        OSError("handshake timed out"),                                       # 1: fails
        DroppingWebSocket([b'{"MessageType": "PositionReport", "MetaData": {"MMSI": 999000001}}']),
        FakeWebSocket([b'{"error": "stop"}']),                                # 3: clean stop
    ])

    def fake_connect(*args, **kwargs):
        nxt = next(attempts)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt

    async def no_sleep(_):
        return None

    monkeypatch.setattr(recorder.websockets, "connect", fake_connect)
    monkeypatch.setattr(recorder.asyncio, "sleep", no_sleep)
    asyncio.run(recorder.record(DUMMY_KEY, AREAS["manila"], recorder.DEFAULT_TYPES,
                                tmp_path, minutes=0, stop_event=asyncio.Event()))

    events = read_events(tmp_path)
    assert [e["event"] for e in events] == [
        "session_start", "connect_failed",
        "connected", "disconnected",
        "connected", "disconnected", "session_end",
    ]
    assert "handshake timed out" in events[1]["reason"]
    assert events[3]["expected"] is False      # the drop
    assert events[5]["expected"] is True       # the clean stop
