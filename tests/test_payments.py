import json
import time

import pytest
from sqlalchemy import select

import app.api.v1.routers.payments as payments_module
from app.core.config import get_settings
from app.models.order import Order, OrderStatus
from app.models.ticket import Ticket
from app.models.ticket_category import TicketCategory
from app.services.geniuspay_client import GeniusPayClientError, compute_webhook_signature, verify_webhook_signature


class FakeGeniusPayClient:
    """Remplace l'API GeniusPay v2 : aucun test n'appelle le vrai service."""

    def __init__(self, should_fail=False, remote_status="pending_checkout", read_fails=False):
        self.should_fail = should_fail
        self.remote_status = remote_status
        self.read_fails = read_fails
        self.initiated = []
        self.read = []

    async def initiate_payment(self, **kwargs):
        if self.should_fail:
            raise GeniusPayClientError("Erreur simulée GeniusPay")
        self.initiated.append(kwargs)
        return {
            "transaction_id": f"txn_{kwargs['reference']}",
            "reference": kwargs["reference"],
            "public_reference": "GPS-TEST",
            "status": "pending_checkout",
            "amount": kwargs["amount"],
            "currency": kwargs["currency"],
            "fee_amount": 100,
            "net_amount": kwargs["amount"] - 100,
            "checkout_url": f"https://pay.geniuspay.ci/checkout/{kwargs['reference']}",
            "environment": "sandbox",
        }

    async def get_payment(self, reference):
        self.read.append(reference)
        if self.read_fails:
            raise GeniusPayClientError("GeniusPay injoignable")
        return {"transaction_id": f"txn_{reference}", "reference": reference, "status": self.remote_status}


@pytest.fixture
def geniuspay(monkeypatch):
    fake = FakeGeniusPayClient()
    monkeypatch.setattr(payments_module, "get_geniuspay_client", lambda: fake)
    return fake


@pytest.fixture
def sent_emails(monkeypatch):
    from app.services import ticket_pdf

    sent = []
    monkeypatch.setattr(ticket_pdf, "send_notification_email", lambda *a, **kw: sent.append(kw))
    return sent


async def _create_ticket_category(db_session, quota=10, price=15000):
    category = TicketCategory(name="Standard", price=price, currency="XOF", quota=quota)
    db_session.add(category)
    await db_session.commit()
    await db_session.refresh(category)
    return category


async def _create_order(db_session, category, quantity=1):
    order = Order(
        user_id=None,
        customer_name="Client Test",
        customer_email="client@test.com",
        customer_phone="+225000000",
        ticket_category_id=category.id,
        quantity=quantity,
        total_amount=float(category.price * quantity),
    )
    db_session.add(order)
    await db_session.commit()
    await db_session.refresh(order)
    return order


async def _start_payment(client, order):
    response = await client.post(
        "/payments",
        json={
            "order_id": order.id,
            "success_url": "https://pycon.ci/paiement/succes",
            "cancel_url": "https://pycon.ci/paiement/echec",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _signed_headers(body: bytes, event: str, timestamp: int | None = None):
    t = str(timestamp or int(time.time()))
    signature = compute_webhook_signature(get_settings().geniuspay_webhook_secret, t, body)
    return {
        "Content-Type": "application/json",
        "X-GeniusPay-Signature": f"t={t},v1={signature}",
        "X-GeniusPay-Timestamp": t,
        "X-GeniusPay-Event": event,
    }


async def _send_live_webhook(client, reference, new_status="completed"):
    body = json.dumps(
        {"event_type": f"transaction.{new_status}", "transaction_ref": reference, "new_status": new_status}
    ).encode()
    return await client.post(
        "/payments/webhook/geniuspay", content=body, headers=_signed_headers(body, f"transaction.{new_status}")
    )


async def _tickets_of(db_session, order):
    return (await db_session.execute(select(Ticket).where(Ticket.order_id == order.id))).scalars().all()


# --- Signature ---------------------------------------------------------------------------


def test_signature_matches_official_test_vector():
    # Exemple donné par la documentation GeniusPay.
    body = b'{"event_type":"transaction.completed","transaction_ref":"CMD-1","new_status":"completed","amount":5000,"currency":"XOF"}'
    header = "t=1764943200,v1=b95bdc61fef3f3f415ae15674f452968613af5f794b51baa556c84bd7ba7ba7e"
    assert verify_webhook_signature("whsec_test_secret", body, header, "1764943200", now=1764943200)
    assert not verify_webhook_signature("autre_secret", body, header, "1764943200", now=1764943200)
    assert not verify_webhook_signature("whsec_test_secret", body + b" ", header, "1764943200", now=1764943200)
    # Trop vieux (plus de 5 minutes), ou horodatages incohérents.
    assert not verify_webhook_signature("whsec_test_secret", body, header, "1764943200", now=1764943200 + 301)
    assert not verify_webhook_signature("whsec_test_secret", body, header, "1764943201", now=1764943200)
    assert not verify_webhook_signature("whsec_test_secret", body, None)
    assert not verify_webhook_signature("whsec_test_secret", body, "n'importe quoi")


# --- Commandes ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_order_success(client, db_session):
    category = await _create_ticket_category(db_session)

    response = await client.post(
        "/orders",
        json={
            "ticket_category_id": category.id,
            "quantity": 2,
            "customer_name": "Jean Test",
            "customer_email": "jean@test.com",
            "customer_phone": "+225010101",
            "user_id": None,
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["quantity"] == 2
    assert data["total_amount"] == category.price * 2


@pytest.mark.asyncio
async def test_create_order_exceeds_quota(client, db_session):
    category = await _create_ticket_category(db_session, quota=1)

    response = await client.post(
        "/orders",
        json={
            "ticket_category_id": category.id,
            "quantity": 5,
            "customer_name": "Jean Test",
            "customer_email": "jean@test.com",
            "customer_phone": "+225010101",
            "user_id": None,
        },
    )

    assert response.status_code == 400


# --- Création du paiement ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_payment_success(client, db_session, geniuspay):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category, quantity=2)

    data = await _start_payment(client, order)

    assert data["checkout_url"].startswith("https://pay.geniuspay.ci/checkout/")
    assert data["status"] == "pending"
    assert data["order_id"] == order.id
    reference = data["reference"]
    assert reference.startswith(f"PYCONCI-{order.id}-")

    [sent] = geniuspay.initiated
    assert sent["reference"] == reference
    assert sent["amount"] == 30000
    assert sent["currency"] == "XOF"
    assert sent["country_code"] == "CI"
    assert sent["customer_email"] == "client@test.com"
    # GeniusPay n'ajoute rien aux URL de retour : le backend y met la référence.
    assert sent["success_url"] == f"https://pycon.ci/paiement/succes?reference={reference}"
    assert sent["cancel_url"] == f"https://pycon.ci/paiement/echec?reference={reference}"


@pytest.mark.asyncio
async def test_create_payment_accepts_legacy_error_url(client, db_session, geniuspay):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)

    response = await client.post(
        "/payments",
        json={"order_id": order.id, "success_url": "https://pycon.ci/ok", "error_url": "https://pycon.ci/ko?lang=fr"},
    )

    assert response.status_code == 200
    assert geniuspay.initiated[0]["cancel_url"].startswith("https://pycon.ci/ko?lang=fr&reference=PYCONCI-")


@pytest.mark.asyncio
async def test_create_payment_requires_cancel_url(client, db_session, geniuspay):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)

    response = await client.post("/payments", json={"order_id": order.id, "success_url": "https://pycon.ci/ok"})

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_create_payment_geniuspay_error(client, db_session, monkeypatch):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    monkeypatch.setattr(payments_module, "get_geniuspay_client", lambda: FakeGeniusPayClient(should_fail=True))

    response = await client.post(
        "/payments",
        json={"order_id": order.id, "success_url": "https://pycon.ci/ok", "cancel_url": "https://pycon.ci/ko"},
    )

    assert response.status_code == 502


# --- Webhook -----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_webhook_without_signature_is_rejected(client):
    response = await client.post("/payments/webhook/geniuspay", json={"transaction_ref": "X"})
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_webhook_with_bad_signature_is_rejected(client, db_session, geniuspay):
    body = b'{"event_type":"transaction.completed","transaction_ref":"X","new_status":"completed"}'
    headers = _signed_headers(body, "transaction.completed")
    headers["X-GeniusPay-Signature"] = headers["X-GeniusPay-Signature"][:-4] + "0000"

    response = await client.post("/payments/webhook/geniuspay", content=body, headers=headers)

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_live_webhook_success_flow(client, db_session, geniuspay, sent_emails):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category, quantity=2)
    reference = (await _start_payment(client, order))["reference"]

    geniuspay.remote_status = "completed"
    response = await _send_live_webhook(client, reference)
    assert response.status_code == 200
    assert response.json()["event"] == "transaction.completed"
    # Le statut a été relu chez GeniusPay avant d'être appliqué.
    assert geniuspay.read == [reference]

    # Un seul email, avec un PDF d'une page par billet.
    assert len(sent_emails) == 1
    assert sent_emails[0]["recipient"] == order.customer_email
    [attachment] = sent_emails[0]["attachments"]
    assert attachment["filename"].endswith(".pdf")
    assert attachment["content"].startswith(b"%PDF")
    assert attachment["content"].count(b"/Type /Page\n") == 2

    # Webhook rejoué, puis échec arrivé en retard : rien ne change.
    assert (await _send_live_webhook(client, reference)).json()["already_processed"] is True
    assert (await _send_live_webhook(client, reference, "failed")).json()["already_processed"] is True
    assert len(sent_emails) == 1
    assert len(await _tickets_of(db_session, order)) == 2
    await db_session.refresh(order)
    assert order.status == OrderStatus.paid


@pytest.mark.asyncio
async def test_sandbox_webhook_format_is_understood(client, db_session, geniuspay, sent_emails):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    reference = (await _start_payment(client, order))["reference"]

    geniuspay.remote_status = "completed"
    body = json.dumps(
        {"event": "payment.success", "environment": "sandbox", "data": {"reference": reference, "status": "success"}}
    ).encode()
    response = await client.post(
        "/payments/webhook/geniuspay", content=body, headers=_signed_headers(body, "payment.success")
    )

    assert response.status_code == 200
    await db_session.refresh(order)
    assert order.status == OrderStatus.paid
    assert len(sent_emails) == 1


@pytest.mark.asyncio
async def test_webhook_trusts_geniuspay_not_the_body(client, db_session, geniuspay, sent_emails):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    reference = (await _start_payment(client, order))["reference"]

    # Le corps annonce un succès, mais GeniusPay dit que le paiement est encore en attente.
    geniuspay.remote_status = "pending"
    response = await _send_live_webhook(client, reference)

    assert response.status_code == 200
    await db_session.refresh(order)
    assert order.status == OrderStatus.pending
    assert sent_emails == []


@pytest.mark.asyncio
async def test_webhook_failure_marks_order_failed(client, db_session, geniuspay, sent_emails):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    reference = (await _start_payment(client, order))["reference"]

    geniuspay.remote_status = "failed"
    assert (await _send_live_webhook(client, reference, "failed")).status_code == 200

    await db_session.refresh(order)
    assert order.status == OrderStatus.failed
    assert sent_emails == []


@pytest.mark.asyncio
async def test_webhook_asks_for_retry_when_geniuspay_is_unreachable(client, db_session, geniuspay):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    reference = (await _start_payment(client, order))["reference"]

    geniuspay.read_fails = True
    response = await _send_live_webhook(client, reference)

    # 5xx : GeniusPay renverra le webhook plus tard (un 4xx serait définitif).
    assert response.status_code == 503


@pytest.mark.asyncio
async def test_webhook_for_unknown_payment_is_ignored(client, geniuspay):
    response = await _send_live_webhook(client, "PYCONCI-999-INCONNU")
    assert response.status_code == 200
    assert response.json()["ignored"] is True


# --- Relance et suivi du statut ----------------------------------------------------------


@pytest.mark.asyncio
async def test_payment_can_be_retried_and_old_attempt_does_not_fail_the_order(
    client, db_session, geniuspay, sent_emails
):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    first = (await _start_payment(client, order))["reference"]
    second = (await _start_payment(client, order))["reference"]
    assert first != second

    # Le premier lien a expiré pendant que le client payait avec le second.
    geniuspay.remote_status = "expired"
    await _send_live_webhook(client, first, "cancelled")
    await db_session.refresh(order)
    assert order.status == OrderStatus.pending

    geniuspay.remote_status = "completed"
    assert (await _send_live_webhook(client, second)).status_code == 200
    await db_session.refresh(order)
    assert order.status == OrderStatus.paid
    assert order.payment_reference == second
    assert len(await _tickets_of(db_session, order)) == 1


@pytest.mark.asyncio
async def test_get_status_polls_geniuspay_while_pending(client, db_session, geniuspay, sent_emails):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    reference = (await _start_payment(client, order))["reference"]

    data = (await client.get(f"/payments/{reference}")).json()
    assert data["status"] == "pending"
    assert data["order_status"] == OrderStatus.pending.value

    # Le webhook n'est pas encore arrivé, mais GeniusPay confirme le paiement.
    geniuspay.remote_status = "completed"
    data = (await client.get(f"/payments/{reference}")).json()
    assert data["status"] == "completed"
    assert data["order_status"] == OrderStatus.paid.value
    assert len(sent_emails) == 1

    # Paiement terminé : plus d'appel à GeniusPay.
    calls = len(geniuspay.read)
    await client.get(f"/payments/{reference}")
    assert len(geniuspay.read) == calls

    # Le webhook arrivé ensuite n'émet pas de seconds billets.
    assert (await _send_live_webhook(client, reference)).json()["already_processed"] is True
    assert len(await _tickets_of(db_session, order)) == 1


@pytest.mark.asyncio
async def test_get_status_falls_back_to_last_known_status(client, db_session, geniuspay):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    reference = (await _start_payment(client, order))["reference"]

    geniuspay.read_fails = True
    response = await client.get(f"/payments/{reference}")

    assert response.status_code == 200
    assert response.json()["status"] == "pending"


@pytest.mark.asyncio
async def test_get_status_unknown_reference(client, geniuspay):
    assert (await client.get("/payments/INCONNU")).status_code == 404
