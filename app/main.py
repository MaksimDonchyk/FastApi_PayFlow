import hashlib
import hmac
import json
import os
from contextlib import asynccontextmanager
from datetime import timezone

from fastapi import FastAPI, Header, HTTPException, Request

from app import db
from app.schemas import parse_event


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.secret = os.environ["PAYFLOW_WEBHOOK_SECRET"].encode()
    app.state.pool = db.create_pool(os.environ["DATABASE_URL"])
    await app.state.pool.open(wait=True)
    await db.init_schema(app.state.pool)
    yield
    await app.state.pool.close()


app = FastAPI(title="Card ledger", lifespan=lifespan)


def signature_is_valid(secret: bytes, body: bytes, signature: str) -> bool:
    expected = hmac.new(secret, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


@app.post("/webhooks")
async def receive_webhook(
    request: Request, x_payflow_signature: str = Header(default="")
):
    body = await request.body()  # підпис рахується від сирих байтів
    if not signature_is_valid(request.app.state.secret, body, x_payflow_signature):
        raise HTTPException(401, "invalid signature")

    try:
        payload = json.loads(body)
        event = parse_event(payload)
    except ValueError:  # ValidationError від pydantic теж є ValueError
        raise HTTPException(422, "invalid event")

    saved = await db.save_event(request.app.state.pool, event, payload)
    return {"status": "ok" if saved else "duplicate"}

@app.get("/accounts/{account_id}/balance")
async def get_balance(account_id: str, request: Request):
    row = await db.fetch_balance(request.app.state.pool, account_id)
    if row is None:
        raise HTTPException(404, "account not found")

    available = row["funded"] - row["pending"] - row["captured"] + row["refunded"]
    return {
        "account_id": account_id,
        "currency": row["currency"],
        "available": f"{available:.2f}",
        "pending": f"{row['pending']:.2f}",
    }


@app.get("/accounts/{account_id}/transactions")
async def get_transactions(account_id: str, request: Request):
    pool = request.app.state.pool
    if await db.fetch_balance(pool, account_id) is None:
        raise HTTPException(404, "account not found")

    items = []
    for row in await db.fetch_transactions(pool, account_id):
        for key in ("authorized_amount", "captured_amount", "refunded_amount"):
            row[key] = f"{row[key]:.2f}"
        created_at = row["created_at"].astimezone(timezone.utc)
        row["created_at"] = created_at.isoformat().replace("+00:00", "Z")
        items.append(row)
    return {"items": items}
