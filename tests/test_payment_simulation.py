from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import get_settings
from app.create_test_offer import create_or_reopen
from app.models.order import Order, OrderStatus
from app.models.ticket_category import TicketCategory
from app.services.geniuspay_client import GeniusPayClientError, get_geniuspay_client
from app.services.geniuspay_simulator import reset_simulated_payments


@pytest.fixture
def simulation(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "geniuspay_simulation", True)
    monkeypatch.setattr(settings, "geniuspay_api_secret", "sk_sandbox_example")
    reset_simulated_payments()
    yield settings
    reset_simulated_payments()


@pytest.fixture
def sent_emails(monkeypatch):
    from app.services import ticket_pdf

    sent = []
    monkeypatch.setattr(ticket_pdf, "send_notification_email", lambda *a, **kw: sent.append(kw))
    return sent


async def _buy(client, db_session, quantity=2):
    category = TicketCategory(name="Standard", price=15000, currency="XOF", quota=10)
    db_session.add(category)
    await db_session.commit()
    order = (
        await client.post(
            "/orders",
            json={
                "ticket_category_id": category.id,
                "quantity": quantity,
                "customer_name": "Awa Koné",
                "customer_email": "awa@client.ci",
                "customer_phone": "+2250700000000",
            },
        )
    ).json()
    payment = (
        await client.post(
            "/payments",
            json={
                "order_id": order["id"],
                "success_url": "http://localhost:3000/paiement/succes",
                "cancel_url": "http://localhost:3000/paiement/echec",
            },
        )
    ).json()
    return order, payment


@pytest.mark.asyncio
async def test_simulated_purchase_end_to_end(client, db_session, simulation, sent_emails):
    order, payment = await _buy(client, db_session)
    reference = payment["reference"]

    # Le lien de paiement pointe vers la fausse page servie par l'API.
    assert payment["checkout_url"] == f"http://test/payments/simulation/{reference}"
    page = await client.get(f"/payments/simulation/{reference}")
    assert page.status_code == 200
    assert "Mode simulation" in page.text and "30 000 XOF" in page.text

    # Le testeur clique « Paiement réussi » : retour sur le site, avec la référence.
    response = await client.post(f"/payments/simulation/{reference}", data={"outcome": "completed"})
    assert response.status_code == 303
    assert response.headers["location"] == f"http://localhost:3000/paiement/succes?reference={reference}"

    status = (await client.get(f"/payments/{reference}")).json()
    assert status["status"] == "completed"
    assert status["order_status"] == OrderStatus.paid.value
    assert len(sent_emails) == 1
    assert sent_emails[0]["recipient"] == "awa@client.ci"


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["failed", "cancelled"])
async def test_simulated_failure_returns_to_cancel_url(client, db_session, simulation, sent_emails, outcome):
    order, payment = await _buy(client, db_session)
    reference = payment["reference"]

    response = await client.post(f"/payments/simulation/{reference}", data={"outcome": outcome})

    assert response.headers["location"] == f"http://localhost:3000/paiement/echec?reference={reference}"
    status = (await client.get(f"/payments/{reference}")).json()
    assert status["status"] == outcome
    assert status["order_status"] == OrderStatus.failed.value
    assert sent_emails == []


@pytest.mark.asyncio
async def test_simulation_routes_are_off_by_default(client, db_session):
    assert get_settings().geniuspay_simulation is False
    assert (await client.get("/payments/simulation/PYCONCI-1-X")).status_code == 404
    assert (await client.post("/payments/simulation/PYCONCI-1-X", data={"outcome": "completed"})).status_code == 404


def test_simulation_refused_with_live_key(simulation, monkeypatch):
    monkeypatch.setattr(simulation, "geniuspay_api_secret", "sk_live_abc")
    with pytest.raises(GeniusPayClientError):
        get_geniuspay_client()


@pytest.mark.asyncio
async def test_create_test_offer_creates_then_reopens(db_session, monkeypatch):
    from app import create_test_offer as module

    class _SessionFactory:
        # Fait utiliser à la commande la session de la base de test.
        def __call__(self):
            return self

        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(module, "AsyncSessionLocal", _SessionFactory())

    category, created, _ = await create_or_reopen("Billet de test", 1000, 50)
    assert created
    assert category.quota == 50 and float(category.price) == 1000
    assert category.sale_start == datetime.now(timezone.utc).date() and category.sale_end is None

    # Une vente fermée, avec 3 places réservées : on la rouvre sans doublon ni quota trop bas.
    category = await db_session.get(TicketCategory, category.id)
    category.sale_end = datetime.now(timezone.utc).date() - timedelta(days=1)
    db_session.add(
        Order(
            customer_name="Awa",
            customer_email="awa@client.ci",
            customer_phone="+2250700000000",
            ticket_category_id=category.id,
            quantity=3,
            total_amount=3000,
        )
    )
    await db_session.commit()

    reopened, created, reserved = await create_or_reopen("Billet de test", 500, 2)
    assert not created
    assert reopened.id == category.id
    assert reserved == 3
    assert reopened.quota == 3
    assert reopened.sale_end is None
