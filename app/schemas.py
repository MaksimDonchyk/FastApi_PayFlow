from decimal import Decimal
from typing import Annotated, Any

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

Text = Annotated[str, StringConstraints(min_length=1)]
Money = Annotated[Decimal, Field(ge=0, max_digits=17, decimal_places=2)]


class Envelope(BaseModel):
    id: Text
    type: Text
    created_at: AwareDatetime
    data: dict[str, Any] = Field(default_factory=dict)


class AccountData(BaseModel):
    account_id: Text
    amount: Money
    currency: Text


class OperationData(AccountData):
    authorization_id: Text


class AuthorizationData(OperationData):
    merchant: Text


class RefundData(OperationData):
    refund_id: Text


DATA_MODELS: dict[str, type[AccountData]] = {
    "account.funded": AccountData,
    "authorization.created": AuthorizationData,
    "authorization.captured": OperationData,
    "authorization.reversed": OperationData,
    "refund.created": RefundData,
}

COLUMNS = (
    "account_id", "authorization_id", "refund_id", "amount", "currency", "merchant",
)


def parse_event(payload: Any) -> dict:
    """Перевіряє подію та перетворює її на рядок таблиці events."""
    envelope = Envelope.model_validate(payload)
    row = dict.fromkeys(COLUMNS)
    row.update(id=envelope.id, type=envelope.type, created_at=envelope.created_at)

    model = DATA_MODELS.get(envelope.type)
    if model is not None:  # невідомий тип просто зберігаємо в payload
        row.update(model.model_validate(envelope.data).model_dump())
    return row
