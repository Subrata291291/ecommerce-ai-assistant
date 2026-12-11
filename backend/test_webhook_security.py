
import asyncio

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.webhook_api import (
    MAX_WEBHOOK_BODY_BYTES,
    read_limited_body,
)


client = TestClient(app)


class FakeRequest:
    """Minimal request object for testing streamed payloads."""

    def __init__(self, chunks, content_length=None):
        self.headers = {}

        if content_length is not None:
            self.headers["content-length"] = content_length

        self.chunks = chunks

    async def stream(self):
        for chunk in self.chunks:
            yield chunk


# 1. Valid payload

def test_read_limited_body_success():
    request = FakeRequest(
        chunks=[b'{"id":', b'123}'],
        content_length="9",
    )

    body = asyncio.run(read_limited_body(request))

    assert body == b'{"id":123}'


# 2. Reject oversized Content-Length

def test_read_limited_body_rejects_large_content_length():
    request = FakeRequest(
        chunks=[],
        content_length=str(MAX_WEBHOOK_BODY_BYTES + 1),
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(read_limited_body(request))

    assert exc.value.status_code == 413


# 3. Reject oversized streamed payload

def test_read_limited_body_rejects_large_stream():
    request = FakeRequest(
        chunks=[
            b"a" * MAX_WEBHOOK_BODY_BYTES,
            b"b",
        ],
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(read_limited_body(request))

    assert exc.value.status_code == 413


# 4. Reject invalid Content-Length

def test_read_limited_body_rejects_invalid_content_length():
    request = FakeRequest(
        chunks=[],
        content_length="invalid",
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(read_limited_body(request))

    assert exc.value.status_code == 400


# 5. Invalid webhook signature

def test_webhook_rejects_invalid_signature():
    response = client.post(
        "/api/webhooks/woocommerce",
        content=b'{"id":123}',
        headers={
            "X-WC-Webhook-Signature": "invalid",
            "X-WC-Webhook-Topic": "product.updated",
        },
    )

    assert response.status_code == 401


# 6. Unsupported webhook topic

def test_webhook_rejects_unsupported_topic(monkeypatch):
    monkeypatch.setattr(
        "app.webhook_api.verify_webhook_signature",
        lambda payload, signature: True,
    )

    response = client.post(
        "/api/webhooks/woocommerce",
        json={"id": 123},
        headers={
            "X-WC-Webhook-Signature": "valid-test-signature",
            "X-WC-Webhook-Topic": "order.created",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Unsupported WooCommerce webhook topic."
    )
