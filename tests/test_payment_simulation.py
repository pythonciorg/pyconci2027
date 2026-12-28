from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import get_settings
from app.create_test_offer import create_or_reopen
from app.models.order import Order, OrderStatus
from app.models.ticket_category import TicketCategory
from app.services.saspay_client import SasPayClientError, get_saspay_client
from app.services.saspay_simulator import reset_simulated_sessions


@pytest.fixture
def simulation(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "saspay_simulation", True)
    monkeypatch.setattr(settings, "saspay_environment", "sandbox")
    monkeypatch.setattr(settings, "saspay_api_key", "")
    reset_simulated_sessions()
    yield settings
    reset_simulated_sessions()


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
            },
        )
    ).json()
    return order, payment


@pytest.mark.asyncio
async def test_simulated_purchase_end_to_end(client, db_session, simulation, sent_emails):
    order, payment = await _buy(client, db_session)
    reference = payment["reference"]

    # Le lien de paiement pointe vers la fausse page servie par l'API.
    checkout_url = payment["checkout_url"]
    assert checkout_url.startswith("http://test/payments/simulation/sim_")
    page = await client.get(checkout_url)
    assert page.status_code == 200
    assert "Mode simulation" in page.text and "30 000 XOF" in page.text

    # Le testeur clique « Paiement réussi » : retour sur le site, avec la référence.
    response = await client.post(checkout_url, data={"outcome": "completed"})
    assert response.status_code == 303
    assert response.headers["location"] == f"http://localhost:3000/paiement/succes?reference={reference}"

    status = (await client.get(f"/payments/{reference}")).json()
    assert status["status"] == "completed"
    assert status["order_status"] == OrderStatus.paid.value
    assert len(sent_emails) == 1
    assert sent_emails[0]["recipient"] == "awa@client.ci"
    # On ne paie pas deux fois la même session.
    assert (await client.post(checkout_url, data={"outcome": "failed"})).status_code == 409


@pytest.mark.asyncio
async def test_simulated_failure_stays_on_the_page_and_can_be_retried(client, db_session, simulation, sent_emails):
    order, payment = await _buy(client, db_session)

    # Comme sur SasPay, un échec ne renvoie pas le client sur le site.
    page = await client.post(payment["checkout_url"], data={"outcome": "failed"})
    assert page.status_code == 200
    assert "Paiement échoué" in page.text and "<form" in page.text
    status = (await client.get(f"/payments/{payment['reference']}")).json()
    assert (status["status"], status["order_status"]) == ("pending", OrderStatus.pending.value)
    assert sent_emails == []

    assert (await client.post(payment["checkout_url"], data={"outcome": "completed"})).status_code == 303
    assert (await client.get(f"/payments/{payment['reference']}")).json()["status"] == "completed"


@pytest.mark.asyncio
async def test_simulated_abandon_closes_the_order(client, db_session, simulation, sent_emails):
    order, payment = await _buy(client, db_session)

    page = await client.post(payment["checkout_url"], data={"outcome": "cancelled"})
    assert page.status_code == 200
    assert "<form" not in page.text
    status = (await client.get(f"/payments/{payment['reference']}")).json()
    assert (status["status"], status["order_status"]) == ("cancelled", OrderStatus.failed.value)
    assert sent_emails == []


@pytest.mark.asyncio
async def test_simulation_routes_are_off_by_default(client, db_session, simulation, monkeypatch):
    _, payment = await _buy(client, db_session)
    monkeypatch.setattr(simulation, "saspay_simulation", False)
    assert (await client.get(payment["checkout_url"])).status_code == 404
    assert (await client.post(payment["checkout_url"], data={"outcome": "completed"})).status_code == 404


@pytest.mark.parametrize("name, value", [("saspay_api_key", "sk_live_abc"), ("saspay_environment", "live")])
def test_simulation_refused_in_production(simulation, monkeypatch, name, value):
    monkeypatch.setattr(simulation, name, value)
    with pytest.raises(SasPayClientError):
        get_saspay_client()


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
