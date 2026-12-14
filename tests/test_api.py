import itertools
import random
from concurrent.futures import ThreadPoolExecutor


def balance(client):
    body = client.get("/accounts/acc_1/balance").json()
    return body["available"], body["pending"]


def lifecycle(make_event):
    return [
        make_event("account.funded", "1000.00"),
        make_event("authorization.created", "100.00", authorization_id="a1", merchant="AWS"),
        make_event("authorization.captured", "120.00", authorization_id="a1"),
        make_event("refund.created", "20.00", authorization_id="a1", refund_id="r1"),
        make_event("refund.created", "5.00", authorization_id="a1", refund_id="r2"),
        make_event("authorization.created", "40.00", authorization_id="a2", merchant="Uber"),
        make_event("authorization.reversed", "40.00", authorization_id="a2"),
        make_event("authorization.created", "15.00", authorization_id="a3", merchant="Slack"),
    ]


def test_lifecycle(client, send, make_event):
    for event in lifecycle(make_event):
        assert send(event).status_code == 200

    assert balance(client) == ("890.00", "15.00")
    items = client.get("/accounts/acc_1/transactions").json()["items"]
    assert {i["authorization_id"]: i["status"] for i in items} == {
        "a1": "captured", "a2": "reversed", "a3": "pending",
    }


def test_any_order_with_duplicates(client, send, make_event):
    events = lifecycle(make_event) * 2
    for seed in itertools.islice(itertools.count(), 5):
        random.Random(seed).shuffle(events)
        for event in events:
            assert send(event).status_code == 200
        assert balance(client) == ("890.00", "15.00")


def test_parallel_duplicates(client, send, make_event):
    event = make_event("account.funded", "50.00")
    with ThreadPoolExecutor(10) as executor:
        responses = list(executor.map(send, [event] * 20))

    assert all(r.status_code == 200 for r in responses)
    assert balance(client) == ("50.00", "0.00")


def test_capture_before_created(client, send, make_event):
    send(make_event("account.funded", "100.00"))
    send(make_event("authorization.captured", "30.00", authorization_id="a1"))
    assert balance(client) == ("70.00", "0.00")

    send(make_event("authorization.created", "25.00", authorization_id="a1", merchant="X"))
    assert balance(client) == ("70.00", "0.00")


def test_invalid_signature_changes_nothing(client, send, make_event):
    response = send(make_event("account.funded"), signature="bad")

    assert response.status_code == 401
    assert client.get("/accounts/acc_1/balance").status_code == 404


def test_unknown_event_type_is_accepted(send, make_event):
    assert send(make_event("card.blocked")).status_code == 200


def test_invalid_data_is_rejected(send, make_event):
    assert send(make_event("account.funded", "1.234")).status_code == 422


def test_unknown_account(client):
    assert client.get("/accounts/nope/balance").status_code == 404
    assert client.get("/accounts/nope/transactions").status_code == 404
