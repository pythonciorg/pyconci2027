import json
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.models.order import Order, OrderStatus
from app.models.payment import Payment, PaymentStatus
from app.models.ticket import Ticket
from app.models.ticket_category import TicketCategory
from app.services import payment_service, saspay_client
from app.services.saspay_client import (
    SasPayClient,
    SasPayClientError,
    compute_webhook_signature,
    get_saspay_client,
    verify_webhook_signature,
)

WEBHOOK_SECRET = "secret_webhook_de_test"


class FakeSasPayClient:
    """Remplace l'API SasPay : aucun test n'appelle le vrai service."""

    def __init__(self):
        self.create_fails = False
        self.read_fails = False
        self.verify_fails = False
        self.created = []
        self.read = []
        self.cancelled = []
        self.searched = []
        # session_id -> (statut de session, statut de transaction)
        self.sessions = {}

    def set(self, session_id, session="PENDING", transaction=None):
        self.sessions[session_id] = (session, transaction)

    def pay(self, session_id):
        self.set(session_id, "PAID", "SUCCESS")

    async def create_checkout_session(self, **kwargs):
        if self.create_fails:
            raise SasPayClientError("Erreur simulée SasPay")
        self.created.append(kwargs)
        session_id = f"sess-{len(self.created)}"
        self.set(session_id)
        return {
            "id": session_id,
            "status": "PENDING",
            "checkout_url": f"https://sandbox-checkout.saspay.me/checkout/{session_id}",
        }

    async def get_checkout_status(self, session_id):
        self.read.append(session_id)
        if self.read_fails:
            raise SasPayClientError("SasPay injoignable")
        session, transaction = self.sessions[session_id]
        return {
            "id": session_id,
            "status": session,
            "transaction_id": f"tx-{session_id}" if transaction else None,
            "transaction_status": transaction,
        }

    async def cancel_checkout_session(self, session_id):
        self.cancelled.append(session_id)
        self.set(session_id, "CANCELLED")
        return {"id": session_id, "status": "CANCELLED"}

    async def verify_payment(self, transaction_id):
        if self.verify_fails:
            raise SasPayClientError("SasPay injoignable")
        return {"id": transaction_id, "status": "SUCCESS", "client_fee": "300.00", "net_amount": "14700.00"}

    async def find_session_id(self, transaction_id):
        self.searched.append(transaction_id)
        if self.read_fails:
            raise SasPayClientError("SasPay injoignable")
        session_id = transaction_id.removeprefix("tx-")
        return session_id if session_id in self.sessions else None


@pytest.fixture
def saspay(monkeypatch):
    fake = FakeSasPayClient()
    monkeypatch.setattr(payment_service, "get_saspay_client", lambda: fake)
    monkeypatch.setattr(get_settings(), "saspay_webhook_secret", WEBHOOK_SECRET)
    monkeypatch.setattr(get_settings(), "saspay_environment", "sandbox")
    monkeypatch.setattr(get_settings(), "saspay_simulation", False)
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
        "/payments", json={"order_id": order.id, "success_url": "https://pycon.ci/paiement/succes"}
    )
    assert response.status_code == 200, response.text
    return response.json()


def _signed_headers(body: bytes, timestamp: int | None = None):
    t = str(timestamp or int(time.time()))
    return {
        "Content-Type": "application/json",
        "X-Webhook-Signature": compute_webhook_signature(WEBHOOK_SECRET, t, body),
        "X-Webhook-Timestamp": t,
    }


async def _send_webhook(client, session_id, event="transaction.success"):
    body = json.dumps(
        {"event": event, "data": {"id": f"tx-{session_id}", "reference": "TXN-1", "type": "PAIEMENT"}}
    ).encode()
    return await client.post("/payments/webhook/saspay", content=body, headers=_signed_headers(body))


async def _tickets_of(db_session, order):
    return (await db_session.execute(select(Ticket).where(Ticket.order_id == order.id))).scalars().all()


async def _payment_of(db_session, session_id):
    query = select(Payment).filter_by(provider_session_id=session_id).execution_options(populate_existing=True)
    return (await db_session.execute(query)).scalar_one()


async def _make_expired(db_session, session_id):
    payment = await _payment_of(db_session, session_id)
    payment.created_at = datetime.now(timezone.utc) - timedelta(hours=1)
    await db_session.commit()


class _SessionFactory:
    """Fait travailler le rattrapage périodique sur la session de test."""

    def __init__(self, db_session):
        self.db_session = db_session

    def __call__(self):
        return self

    async def __aenter__(self):
        return self.db_session

    async def __aexit__(self, *exc):
        return False


# --- Client et signature -------------------------------------------------------------------


def test_webhook_signature():
    body = b'{"event":"transaction.success","data":{"id":"abc"}}'
    good = compute_webhook_signature("secret", "1764943200", body)
    assert verify_webhook_signature("secret", body, good, "1764943200", now=1764943200)
    assert not verify_webhook_signature("autre", body, good, "1764943200", now=1764943200)
    assert not verify_webhook_signature("secret", body + b" ", good, "1764943200", now=1764943200)
    # Horodatage trop vieux, ou modifié pour paraître récent.
    assert not verify_webhook_signature("secret", body, good, "1764943200", now=1764943200 + 301)
    assert not verify_webhook_signature("secret", body, good, "1764943300", now=1764943300)
    assert not verify_webhook_signature("secret", body, None, "1764943200")
    assert not verify_webhook_signature("secret", body, good, None)
    assert not verify_webhook_signature("secret", body, good, "hier")
    assert not verify_webhook_signature("secret", body, "é", "1764943200", now=1764943200)
    # Secret non configuré : tout est refusé, même une signature faite avec un secret vide.
    empty = compute_webhook_signature("", "1764943200", body)
    assert not verify_webhook_signature("", body, empty, "1764943200", now=1764943200)


@pytest.mark.parametrize(
    "environment, key, base_url",
    [
        ("sandbox", "sk_test_x", "https://sandbox-api.saspay.me/api/v1"),
        ("live", "sk_live_x", "https://api.saspay.me/api/v1"),
        # Une clé de test envoyée à l'URL de production y traiterait de l'argent réel.
        ("live", "sk_test_x", None),
        ("sandbox", "sk_live_x", None),
        ("sandbox", "", None),
    ],
)
def test_key_must_match_environment(monkeypatch, environment, key, base_url):
    settings = get_settings()
    monkeypatch.setattr(settings, "saspay_simulation", False)
    monkeypatch.setattr(settings, "saspay_environment", environment)
    monkeypatch.setattr(settings, "saspay_api_key", key)
    if base_url:
        assert get_saspay_client().base_url == base_url
    else:
        with pytest.raises(SasPayClientError):
            get_saspay_client()


@pytest.fixture
def http(monkeypatch):
    """Vrai SasPayClient, sur un faux réseau : renvoie (client, requêtes reçues, réponse à servir)."""
    requests, reply = [], {}

    def handler(request):
        requests.append(request)
        return httpx.Response(reply["status"], json=reply["json"])

    real = httpx.AsyncClient
    monkeypatch.setattr(
        saspay_client.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    return SasPayClient("sk_test_x", "https://sandbox-api.saspay.me/api/v1"), requests, reply


@pytest.mark.asyncio
async def test_client_sends_decimal_string_and_unwraps_envelope(http):
    client, requests, reply = http
    reply.update(status=201, json={"success": True, "data": {"id": "s1", "checkout_url": "https://x"}, "code": 201})

    session = await client.create_checkout_session(
        amount=Decimal("30000"),
        currency="XOF",
        country="CI",
        description="d",
        customer_email="a@b.ci",
        customer_name="Awa",
        customer_phone="+225",
        return_url="https://pycon.ci",
        expires_at=datetime(2027, 1, 1, tzinfo=timezone.utc),
    )

    assert session["id"] == "s1"
    [request] = requests
    assert str(request.url) == "https://sandbox-api.saspay.me/api/v1/checkout-sessions/"
    assert request.headers["Authorization"] == "Bearer sk_test_x"
    sent = json.loads(request.content)
    assert sent["amount"] == "30000.00"
    # Les frais ne sont jamais ajoutés au prix payé par le client.
    assert sent["fee_charge_mode"] == "DEDUCTED"
    assert sent["expires_at"] == "2027-01-01T00:00:00+00:00"


@pytest.mark.asyncio
async def test_client_finds_session_of_a_transaction(http):
    client, requests, reply = http
    reply.update(status=200, json={"success": True, "data": {"id": "t2", "checkout_session": "s2"}, "code": 200})
    assert await client.find_session_id("t2") == "s2"
    assert str(requests[0].url) == "https://sandbox-api.saspay.me/api/v1/payments/t2/verify/"
    # Transaction créée hors checkout hébergé.
    reply.update(status=200, json={"success": True, "data": {"id": "t3", "checkout_session": None}, "code": 200})
    assert await client.find_session_id("t3") is None


@pytest.mark.asyncio
async def test_client_raises_on_error(http):
    client, _, reply = http
    reply.update(status=422, json={"success": False, "error": {"code": "x"}, "code": 422})
    with pytest.raises(SasPayClientError, match="422"):
        await client.get_checkout_status("s1")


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
async def test_create_payment_success(client, db_session, saspay):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category, quantity=2)

    data = await _start_payment(client, order)

    assert data["checkout_url"] == "https://sandbox-checkout.saspay.me/checkout/sess-1"
    assert data["status"] == "pending"
    assert data["order_id"] == order.id
    reference = data["reference"]
    assert reference.startswith(f"PYCONCI-{order.id}-")

    [sent] = saspay.created
    assert sent["amount"] == Decimal("30000")
    assert sent["currency"] == "XOF"
    assert sent["country"] == "CI"
    assert sent["customer_email"] == "client@test.com"
    assert sent["metadata"] == {"reference": reference, "order_id": order.id}
    # SasPay n'ajoute rien à l'URL de retour : le backend y met la référence.
    assert sent["return_url"] == f"https://pycon.ci/paiement/succes?reference={reference}"
    assert (await _payment_of(db_session, "sess-1")).environment == "sandbox"


@pytest.mark.asyncio
async def test_create_payment_still_accepts_cancel_url(client, db_session, saspay):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)

    response = await client.post(
        "/payments",
        json={"order_id": order.id, "success_url": "https://pycon.ci/ok?lang=fr", "cancel_url": "https://pycon.ci/ko"},
    )

    assert response.status_code == 200
    assert saspay.created[0]["return_url"].startswith("https://pycon.ci/ok?lang=fr&reference=PYCONCI-")


@pytest.mark.asyncio
async def test_create_payment_saspay_error(client, db_session, saspay):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    saspay.create_fails = True

    response = await client.post("/payments", json={"order_id": order.id, "success_url": "https://pycon.ci/ok"})

    assert response.status_code == 502


# --- Webhook -----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_webhook_url_check_gets_200_but_does_nothing(client, db_session, saspay, sent_emails):
    """SasPay vérifie l'adresse avant de donner le secret : ce contrôle ne peut pas être bien signé."""
    url = "/payments/webhook/saspay"
    order = await _create_order(db_session, await _create_ticket_category(db_session))
    await _start_payment(client, order)
    saspay.pay("sess-1")

    assert (await client.get(url)).status_code == 200
    assert (await client.head(url)).status_code == 200
    assert (await client.post(url)).status_code == 200
    test_body = b'{"event":"webhook.test","data":{}}'
    bad_headers = {**_signed_headers(test_body), "X-Webhook-Signature": "0" * 64}
    assert (await client.post(url, content=test_body, headers=bad_headers)).status_code == 200

    # Même une transaction réellement payée n'est pas traitée sans signature.
    response = await client.post(url, json={"event": "transaction.success", "data": {"id": "tx-sess-1"}})
    assert response.json() == {"received": True, "ignored": True}
    assert saspay.read == []
    assert sent_emails == []
    assert await _tickets_of(db_session, order) == []


@pytest.mark.asyncio
async def test_webhook_transaction_with_bad_signature_is_rejected(client, saspay):
    body = b'{"event":"transaction.success","data":{"id":"tx-sess-1"}}'
    headers = _signed_headers(body)
    headers["X-Webhook-Signature"] = "0" * 64
    assert (await client.post("/payments/webhook/saspay", content=body, headers=headers)).status_code == 401
    old = _signed_headers(body, int(time.time()) - 600)
    assert (await client.post("/payments/webhook/saspay", content=body, headers=old)).status_code == 401


@pytest.mark.asyncio
async def test_webhook_success_flow(client, db_session, saspay, sent_emails):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category, quantity=2)
    await _start_payment(client, order)

    saspay.pay("sess-1")
    response = await _send_webhook(client, "sess-1")
    assert response.status_code == 200
    assert response.json() == {"received": True, "event": "transaction.success"}
    # Le statut a été relu chez SasPay avant d'être appliqué.
    assert saspay.read == ["sess-1"]

    # Un seul email, avec un PDF d'une page par billet.
    assert len(sent_emails) == 1
    assert sent_emails[0]["recipient"] == order.customer_email
    [attachment] = sent_emails[0]["attachments"]
    assert attachment["content"].startswith(b"%PDF")
    assert attachment["content"].count(b"/Type /Page\n") == 2

    payment = await _payment_of(db_session, "sess-1")
    assert payment.provider_transaction_id == "tx-sess-1"
    assert (payment.fee, payment.net_amount) == (Decimal("300.00"), Decimal("14700.00"))

    # Webhook rejoué, puis échec arrivé en retard : rien ne change.
    assert (await _send_webhook(client, "sess-1")).json()["already_processed"] is True
    assert (await _send_webhook(client, "sess-1", "transaction.failed")).json()["already_processed"] is True
    assert len(saspay.searched) == 1
    assert len(sent_emails) == 1
    assert len(await _tickets_of(db_session, order)) == 2
    await db_session.refresh(order)
    assert order.status == OrderStatus.paid


@pytest.mark.asyncio
async def test_unreadable_fees_do_not_delay_tickets(client, db_session, saspay, sent_emails):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    await _start_payment(client, order)
    saspay.pay("sess-1")
    saspay.verify_fails = True

    assert (await _send_webhook(client, "sess-1")).status_code == 200

    assert len(sent_emails) == 1
    assert (await _payment_of(db_session, "sess-1")).net_amount is None


@pytest.mark.asyncio
async def test_webhook_trusts_saspay_not_the_body(client, db_session, saspay, sent_emails):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    await _start_payment(client, order)

    # Le corps annonce un succès, mais SasPay dit que le paiement est encore en attente.
    saspay.set("sess-1", "PENDING", "PENDING")
    assert (await _send_webhook(client, "sess-1")).status_code == 200

    await db_session.refresh(order)
    assert order.status == OrderStatus.pending
    assert sent_emails == []


@pytest.mark.asyncio
async def test_failed_transaction_leaves_the_order_open_for_a_retry(client, db_session, saspay, sent_emails):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    reference = (await _start_payment(client, order))["reference"]

    # Solde insuffisant : la page SasPay propose « Réessayer », la session reste ouverte.
    saspay.set("sess-1", "PENDING", "FAILED")
    assert (await _send_webhook(client, "sess-1", "transaction.failed")).status_code == 200
    data = (await client.get(f"/payments/{reference}")).json()
    assert (data["status"], data["order_status"]) == ("pending", OrderStatus.pending.value)

    saspay.pay("sess-1")
    await _send_webhook(client, "sess-1")
    await db_session.refresh(order)
    assert order.status == OrderStatus.paid
    assert len(sent_emails) == 1


@pytest.mark.asyncio
async def test_webhook_asks_for_retry_when_saspay_is_unreachable(client, db_session, saspay):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    await _start_payment(client, order)

    saspay.read_fails = True
    assert (await _send_webhook(client, "sess-1")).status_code == 503


@pytest.mark.asyncio
async def test_unrelated_webhooks_are_ignored(client, db_session, saspay):
    assert (await _send_webhook(client, "inconnue")).json()["ignored"] is True
    for payload in ({"event": "webhook.test", "data": {}}, {"event": "settlement.success", "data": {"id": "x"}}):
        body = json.dumps(payload).encode()
        response = await client.post("/payments/webhook/saspay", content=body, headers=_signed_headers(body))
        assert response.status_code == 200
        assert response.json()["ignored"] is True


# --- Relance et suivi du statut ----------------------------------------------------------


@pytest.mark.asyncio
async def test_payment_can_be_retried_and_old_attempt_does_not_fail_the_order(client, db_session, saspay, sent_emails):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    first = (await _start_payment(client, order))["reference"]
    second = (await _start_payment(client, order))["reference"]
    assert first != second

    # Le premier lien a expiré pendant que le client payait avec le second.
    saspay.set("sess-1", "EXPIRED")
    assert (await client.get(f"/payments/{first}")).json()["status"] == "cancelled"
    await db_session.refresh(order)
    assert order.status == OrderStatus.pending

    saspay.pay("sess-2")
    await _send_webhook(client, "sess-2")
    await db_session.refresh(order)
    assert order.status == OrderStatus.paid
    assert order.payment_reference == second
    assert len(await _tickets_of(db_session, order)) == 1


@pytest.mark.asyncio
async def test_order_paid_twice_gives_tickets_once_and_is_logged(client, db_session, saspay, sent_emails, caplog):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    await _start_payment(client, order)
    await _start_payment(client, order)

    for session_id in ("sess-1", "sess-2"):
        saspay.pay(session_id)
        await _send_webhook(client, session_id)

    assert len(await _tickets_of(db_session, order)) == 1
    assert len(sent_emails) == 1
    assert (await _payment_of(db_session, "sess-2")).status == PaymentStatus.completed
    assert "payée deux fois" in caplog.text


@pytest.mark.asyncio
async def test_get_status_polls_saspay_while_pending(client, db_session, saspay, sent_emails):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    reference = (await _start_payment(client, order))["reference"]

    data = (await client.get(f"/payments/{reference}")).json()
    assert (data["status"], data["order_status"]) == ("pending", OrderStatus.pending.value)

    saspay.set("sess-1", "PENDING", "PENDING")
    assert (await client.get(f"/payments/{reference}")).json()["status"] == "processing"

    # Le webhook n'est pas encore arrivé, mais SasPay confirme le paiement.
    saspay.pay("sess-1")
    data = (await client.get(f"/payments/{reference}")).json()
    assert (data["status"], data["order_status"]) == ("completed", OrderStatus.paid.value)
    assert len(sent_emails) == 1

    # Paiement terminé : plus d'appel à SasPay, et le webhook tardif n'émet pas de seconds billets.
    calls = len(saspay.read)
    await client.get(f"/payments/{reference}")
    assert (await _send_webhook(client, "sess-1")).json()["already_processed"] is True
    assert len(saspay.read) == calls
    assert len(await _tickets_of(db_session, order)) == 1


@pytest.mark.asyncio
async def test_get_status_falls_back_to_last_known_status(client, db_session, saspay):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    reference = (await _start_payment(client, order))["reference"]

    saspay.read_fails = True
    response = await client.get(f"/payments/{reference}")

    assert response.status_code == 200
    assert response.json()["status"] == "pending"


@pytest.mark.asyncio
async def test_get_status_unknown_reference(client, saspay):
    assert (await client.get("/payments/INCONNU")).status_code == 404


# --- Rattrapage périodique ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_reconcile_releases_seats_of_abandoned_orders(client, db_session, saspay):
    category = await _create_ticket_category(db_session, quota=1)
    order = await _create_order(db_session, category)
    await _start_payment(client, order)

    # Lien encore valable : on ne touche à rien.
    await payment_service.reconcile_open_payments(_SessionFactory(db_session))
    await db_session.refresh(order)
    assert order.status == OrderStatus.pending
    assert saspay.cancelled == []

    # Délai dépassé : la session est fermée chez SasPay, puis la place libérée.
    await _make_expired(db_session, "sess-1")
    await payment_service.reconcile_open_payments(_SessionFactory(db_session))
    await db_session.refresh(order)
    assert saspay.cancelled == ["sess-1"]
    assert order.status == OrderStatus.failed
    [listed] = (await client.get("/tickets/categories")).json()
    assert listed["remaining_quota"] == 1


@pytest.mark.asyncio
async def test_reconcile_never_cancels_a_payment_being_confirmed(client, db_session, saspay):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    await _start_payment(client, order)
    await _make_expired(db_session, "sess-1")
    saspay.set("sess-1", "EXPIRED", "PENDING")

    await payment_service.reconcile_open_payments(_SessionFactory(db_session))

    await db_session.refresh(order)
    assert order.status == OrderStatus.pending
    assert saspay.cancelled == []


@pytest.mark.asyncio
async def test_reconcile_sends_tickets_when_webhook_never_came(client, db_session, saspay, sent_emails):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    await _start_payment(client, order)
    saspay.pay("sess-1")

    await payment_service.reconcile_open_payments(_SessionFactory(db_session))

    await db_session.refresh(order)
    assert order.status == OrderStatus.paid
    assert len(sent_emails) == 1


@pytest.mark.asyncio
async def test_reconcile_ignores_other_environments(client, db_session, saspay, monkeypatch):
    category = await _create_ticket_category(db_session)
    order = await _create_order(db_session, category)
    await _start_payment(client, order)

    monkeypatch.setattr(get_settings(), "saspay_environment", "live")
    await payment_service.reconcile_open_payments(_SessionFactory(db_session))

    assert saspay.read == []
