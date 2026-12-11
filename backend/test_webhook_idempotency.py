
import hashlib
import uuid

import pytest
from sqlalchemy import text

from app.services.database import engine
from app.services.database_sync import (
    claim_webhook_event,
    mark_webhook_failed,
    mark_webhook_processed,
)


def generate_test_ids():
    """Generate unique IDs for synthetic webhook tests."""
    webhook_id = uuid.uuid4().int % 9_000_000_000_000_000
    delivery_id = uuid.uuid4().int % 9_000_000_000_000_000

    return webhook_id, delivery_id


def cleanup_webhook_event(webhook_id, delivery_id):
    """Delete only the synthetic webhook event created by this test."""
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                DELETE FROM public.webhook_events
                WHERE webhook_id = :webhook_id
                  AND delivery_id = :delivery_id
                """
            ),
            {
                "webhook_id": webhook_id,
                "delivery_id": delivery_id,
            },
        )


# 1. Webhook idempotency lifecycle:
# new -> duplicate -> failed -> retry -> processed -> duplicate

def test_webhook_idempotency_lifecycle():
    webhook_id, delivery_id = generate_test_ids()

    product_id = 999999999
    topic = "product.updated"

    payload_hash = hashlib.sha256(
        b"synthetic-webhook-test"
    ).hexdigest()

    try:
        # First delivery: should claim successfully.
        first = claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=payload_hash,
        )

        assert first["claimed"] is True
        assert first["status"] == "processing"
        assert first["attempt_count"] == 1
        assert first["claim_token"]

        event_id = first["event_id"]
        first_token = first["claim_token"]

        # Duplicate while processing: should not claim again.
        duplicate = claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=payload_hash,
        )

        assert duplicate["claimed"] is False
        assert duplicate["status"] == "processing"

        # Mark first attempt as failed.
        mark_webhook_failed(
            event_id,
            "Synthetic test failure",
            first_token,
        )

        # Same delivery ID with different payload must be rejected.
        different_payload_hash = hashlib.sha256(
            b"different-synthetic-payload"
        ).hexdigest()

        different_payload = claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=different_payload_hash,
        )

        assert different_payload["claimed"] is False
        assert different_payload["payload_matches"] is False

        # Retry with the original payload.
        retry = claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=payload_hash,
        )

        assert retry["claimed"] is True
        assert retry["status"] == "processing"
        assert retry["attempt_count"] == 2
        assert retry["claim_token"]

        retry_token = retry["claim_token"]

        # Each successful claim must have a different token.
        assert retry_token != first_token

        # Mark retry as processed.
        mark_webhook_processed(
            event_id,
            retry_token,
        )

        # A processed delivery must never be claimed again.
        processed_duplicate = claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=payload_hash,
        )

        assert processed_duplicate["claimed"] is False
        assert processed_duplicate["status"] == "processed"

    finally:
        cleanup_webhook_event(webhook_id, delivery_id)


# 2. Stale processing recovery and old-token rejection

def test_webhook_stale_processing_recovery():
    webhook_id, delivery_id = generate_test_ids()

    product_id = 999999998
    topic = "product.updated"

    payload_hash = hashlib.sha256(
        b"synthetic-stale-webhook-test"
    ).hexdigest()

    try:
        # First worker claims the event.
        first = claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=payload_hash,
            stale_after_seconds=1,
        )

        assert first["claimed"] is True
        assert first["status"] == "processing"
        assert first["attempt_count"] == 1

        event_id = first["event_id"]
        first_token = first["claim_token"]

        # Another worker attempts to claim immediately.
        # The current processing lease is still valid.
        duplicate = claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=payload_hash,
            stale_after_seconds=300,
        )

        assert duplicate["claimed"] is False
        assert duplicate["status"] == "processing"

        # Simulate a crashed worker by making updated_at stale.
        with engine.begin() as connection:
            result = connection.execute(
                text(
                    """
                    UPDATE public.webhook_events
                    SET updated_at = NOW() - INTERVAL '2 seconds'
                    WHERE id = :event_id
                      AND status = 'processing'
                    """
                ),
                {"event_id": event_id},
            )

            assert result.rowcount == 1

        # A new worker should now be able to reclaim the event.
        recovered = claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=payload_hash,
            stale_after_seconds=1,
        )

        assert recovered["claimed"] is True
        assert recovered["status"] == "processing"
        assert recovered["attempt_count"] == 2
        assert recovered["claim_token"]

        recovered_token = recovered["claim_token"]

        # Recovery must generate a new ownership token.
        assert recovered_token != first_token

        # The previous worker must not be able to mark
        # the event as processed using its old token.
        with pytest.raises(RuntimeError):
            mark_webhook_processed(
                event_id,
                first_token,
            )

        # The previous worker must not be able to mark
        # the recovered event as failed either.
        with pytest.raises(RuntimeError):
            mark_webhook_failed(
                event_id,
                "Old worker failure",
                first_token,
            )

        # The new owner can successfully mark it processed.
        mark_webhook_processed(
            event_id,
            recovered_token,
        )

        # Verify that the event is now processed.
        final_duplicate = claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=payload_hash,
            stale_after_seconds=1,
        )

        assert final_duplicate["claimed"] is False
        assert final_duplicate["status"] == "processed"

    finally:
        cleanup_webhook_event(webhook_id, delivery_id)


# 3. Stale processing event at maximum attempts
# must transition to failed.

def test_webhook_stale_processing_at_max_attempts_becomes_failed():
    webhook_id, delivery_id = generate_test_ids()

    product_id = 999999997
    topic = "product.updated"

    payload_hash = hashlib.sha256(
        b"synthetic-max-attempts-test"
    ).hexdigest()

    try:
        first = claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=payload_hash,
        )

        assert first["claimed"] is True

        event_id = first["event_id"]

        # Simulate a crashed worker at the maximum attempt count.
        with engine.begin() as connection:
            result = connection.execute(
                text(
                    """
                    UPDATE public.webhook_events
                    SET
                        attempt_count = 5,
                        updated_at = NOW() - INTERVAL '10 minutes'
                    WHERE id = :event_id
                      AND status = 'processing'
                    """
                ),
                {"event_id": event_id},
            )

            assert result.rowcount == 1

        result = claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=payload_hash,
            max_attempts=5,
            stale_after_seconds=300,
        )

        assert result["claimed"] is False
        assert result["status"] == "failed"
        assert result["attempt_count"] == 5

        # Verify terminal state and ownership cleanup.
        with engine.begin() as connection:
            event = connection.execute(
                text(
                    """
                    SELECT status, attempt_count, claim_token
                    FROM public.webhook_events
                    WHERE id = :event_id
                    """
                ),
                {"event_id": event_id},
            ).mappings().one()

        assert event["status"] == "failed"
        assert event["attempt_count"] == 5
        assert event["claim_token"] is None

    finally:
        cleanup_webhook_event(webhook_id, delivery_id)


# 4. Payload mismatch must not modify the original event,
# even when the processing lease has expired.

def test_webhook_stale_max_attempts_payload_mismatch_not_terminalized():
    webhook_id, delivery_id = generate_test_ids()

    product_id = 999999996
    topic = "product.updated"

    original_hash = hashlib.sha256(
        b"original-webhook-payload"
    ).hexdigest()

    different_hash = hashlib.sha256(
        b"different-webhook-payload"
    ).hexdigest()

    try:
        first = claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=original_hash,
        )

        assert first["claimed"] is True

        event_id = first["event_id"]

        with engine.begin() as connection:
            result = connection.execute(
                text(
                    """
                    UPDATE public.webhook_events
                    SET
                        attempt_count = 5,
                        updated_at = NOW() - INTERVAL '10 minutes'
                    WHERE id = :event_id
                      AND status = 'processing'
                    """
                ),
                {"event_id": event_id},
            )

            assert result.rowcount == 1

        result = claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=different_hash,
            max_attempts=5,
            stale_after_seconds=300,
        )

        assert result["claimed"] is False
        assert result["payload_matches"] is False

        # Original event must remain unchanged.
        with engine.begin() as connection:
            event = connection.execute(
                text(
                    """
                    SELECT status, attempt_count, payload_hash
                    FROM public.webhook_events
                    WHERE id = :event_id
                    """
                ),
                {"event_id": event_id},
            ).mappings().one()

        assert event["status"] == "processing"
        assert event["attempt_count"] == 5
        assert event["payload_hash"] == original_hash

    finally:
        cleanup_webhook_event(webhook_id, delivery_id)



# 5. Concurrent workers must not claim the same delivery twice.

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


def test_concurrent_webhook_claim_only_one_worker_succeeds():
    webhook_id, delivery_id = generate_test_ids()

    product_id = 999999995
    topic = "product.updated"

    payload_hash = hashlib.sha256(
        b"concurrent-webhook-test"
    ).hexdigest()

    worker_barrier = Barrier(2)

    def claim_from_worker():
        worker_barrier.wait(timeout=10)

        return claim_webhook_event(
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=payload_hash,
        )

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(claim_from_worker)
                for _ in range(2)
            ]

            results = [
                future.result(timeout=30)
                for future in futures
            ]

        successful_claims = [
            result for result in results
            if result["claimed"] is True
        ]

        rejected_claims = [
            result for result in results
            if result["claimed"] is False
        ]

        assert len(successful_claims) == 1
        assert len(rejected_claims) == 1

        assert successful_claims[0]["attempt_count"] == 1
        assert rejected_claims[0]["status"] == "processing"

        assert (
            successful_claims[0]["claim_token"]
            is not None
        )

    finally:
        cleanup_webhook_event(webhook_id, delivery_id)
