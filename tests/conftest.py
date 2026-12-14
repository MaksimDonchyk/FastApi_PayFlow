import hashlib
import hmac
import itertools
import json
import os

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
            conn.execute("TRUNCATE events")
        yield test_client


@pytest.fixture
def send(client):
    def _send(event: dict, signature: str | None = None):
        body = json.dumps(event).encode()
        if signature is None:
            secret = os.environ["PAYFLOW_WEBHOOK_SECRET"].encode()
            signature = hmac.new(secret, body, hashlib.sha256).hexdigest()
        return client.post(
            "/webhooks", content=body, headers={"X-PayFlow-Signature": signature}
        )

    return _send


@pytest.fixture
def make_event():
    counter = itertools.count(1)

    def _make(type_: str, amount: str = "10.00", **data):
        return {
            "id": f"evt_{next(counter)}",
            "type": type_,
            "created_at": "2026-10-19T10:00:00Z",
            "data": {"account_id": "acc_1", "amount": amount, "currency": "USD", **data},
        }

    return _make
