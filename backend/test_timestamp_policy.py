
from datetime import datetime, timezone, timedelta

from app.services.database_sync import (
    compare_source_timestamp,
    should_apply_snapshot,
)


def test_newer_timestamp_is_accepted():
    old = datetime(2026, 12, 10, tzinfo=timezone.utc)
    new = old + timedelta(hours=1)

    assert compare_source_timestamp(new, old, True) == "new"


def test_older_timestamp_is_rejected():
    old = datetime(2026, 12, 10, tzinfo=timezone.utc)
    new = old - timedelta(hours=1)

    assert compare_source_timestamp(new, old, True) == "older"


def test_equal_timestamp_is_unchanged():
    timestamp = datetime(2026, 12, 10, tzinfo=timezone.utc)

    assert compare_source_timestamp(
        timestamp,
        timestamp,
        True,
    ) == "equal"


def test_missing_incoming_timestamp_is_rejected():
    existing = datetime(2026, 12, 10, tzinfo=timezone.utc)

    assert compare_source_timestamp(
        None,
        existing,
        True,
    ) == "missing"


def test_new_record_without_timestamp_is_allowed():
    assert compare_source_timestamp(
        None,
        None,
        False,
    ) == "new"


def test_existing_record_with_both_timestamps_missing():
    assert compare_source_timestamp(
        None,
        None,
        True,
    ) == "equal"


def test_incoming_timestamp_when_existing_is_missing():
    incoming = datetime(2026, 12, 10, tzinfo=timezone.utc)

    assert compare_source_timestamp(
        incoming,
        None,
        True,
    ) == "new"


def test_should_apply_snapshot_boolean():
    old = datetime(2026, 12, 10, tzinfo=timezone.utc)
    new = old + timedelta(hours=1)

    assert should_apply_snapshot(new, old, True) is True
    assert should_apply_snapshot(old, old, True) is False
    assert should_apply_snapshot(old - timedelta(hours=1), old, True) is False
