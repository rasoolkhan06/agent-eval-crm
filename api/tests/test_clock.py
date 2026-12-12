from datetime import UTC, datetime, timedelta

from app import clock


def test_now_is_utc_regardless_of_server_zone(monkeypatch):
    monkeypatch.delenv("SANDBOX_FROZEN_TIME", raising=False)
    monkeypatch.setenv("TZ", "Asia/Kolkata")  # server zone must not leak into stored times
    got = clock.now()
    assert got.tzinfo is None
    assert abs(got - datetime.now(UTC).replace(tzinfo=None)) < timedelta(seconds=5)


def test_frozen_time_is_read_as_utc(monkeypatch):
    monkeypatch.setenv("SANDBOX_FROZEN_TIME", "2026-11-20T09:00:00")
    assert clock.now() == datetime(2026, 11, 20, 9, 0)
    monkeypatch.setenv("SANDBOX_FROZEN_TIME", "2026-11-20T14:30:00+05:30")
    assert clock.now() == datetime(2026, 11, 20, 9, 0)
