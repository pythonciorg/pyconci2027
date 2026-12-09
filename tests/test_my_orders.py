from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models.order import Order, OrderStatus
from app.models.ticket import Ticket, TicketStatus
from app.models.ticket_category import TicketCategory
from tests.helpers import auth, create_user, login, login_as


async def _category(db_session, name="Standard"):
    category = TicketCategory(name=name, price=15000, currency="XOF", quota=100)
    db_session.add(category)
    await db_session.commit()
    return category


async def _order(db_session, category, email, user_id=None, status=OrderStatus.paid, tickets=1, age_minutes=0):
    order = Order(
        user_id=user_id,
        customer_name="Awa Koné",
        customer_email=email,
        customer_phone="+2250700000000",
        ticket_category_id=category.id,
        quantity=tickets or 1,
        total_amount=15000 * (tickets or 1),
        status=status,
        created_at=datetime.now(timezone.utc) - timedelta(minutes=age_minutes),
    )
    db_session.add(order)
    await db_session.commit()
    for i in range(tickets):
        db_session.add(Ticket(order_id=order.id, qr_code=f"QR-{order.id}-{i}"))
    await db_session.commit()
    return order


@pytest.mark.asyncio
async def test_my_orders_requires_login(client):
    assert (await client.get("/orders/me")).status_code in (401, 403)


@pytest.mark.asyncio
async def test_my_orders_lists_account_and_guest_orders_with_tickets(client, db_session):
    user = await create_user(db_session, "awa@client.ci")
    token = await login(client, "awa@client.ci")
    category = await _category(db_session)

    with_account = await _order(db_session, category, "autre-adresse@client.ci", user_id=user.id, age_minutes=30)
    # Achat fait sans compte avant l'inscription, avec la même adresse (casse différente).
    as_guest = await _order(db_session, category, "Awa@Client.ci", tickets=2, age_minutes=10)
    pending = await _order(db_session, category, "awa@client.ci", status=OrderStatus.pending, tickets=0)
    # Commandes des autres : jamais visibles.
    await _order(db_session, category, "voisin@client.ci")
    other = await create_user(db_session, "voisin2@client.ci")
    await _order(db_session, category, "awa@client.ci", user_id=other.id)

    orders = (await client.get("/orders/me", headers=auth(token))).json()

    # De la plus récente à la plus ancienne.
    assert [o["id"] for o in orders] == [pending.id, as_guest.id, with_account.id]
    assert orders[0]["status"] == "en_attente" and orders[0]["tickets"] == []
    guest = orders[1]
    assert guest["category_name"] == "Standard"
    assert guest["currency"] == "XOF"
    assert guest["total_amount"] == 30000
    assert [t["qr_code"] for t in guest["tickets"]] == [f"QR-{as_guest.id}-0", f"QR-{as_guest.id}-1"]
    assert guest["tickets"][0]["status"] == "valide"


@pytest.mark.asyncio
async def test_my_orders_empty(client, db_session):
    token = await login_as(client, db_session, "nouveau@client.ci", "participant")
    assert (await client.get("/orders/me", headers=auth(token))).json() == []


@pytest.mark.asyncio
async def test_guest_order_is_readable_by_matching_account(client, db_session):
    token = await login_as(client, db_session, "awa@client.ci", "participant")
    category = await _category(db_session)
    mine = await _order(db_session, category, "awa@client.ci")
    theirs = await _order(db_session, category, "voisin@client.ci")

    assert (await client.get(f"/orders/{mine.id}", headers=auth(token))).status_code == 200
    assert (await client.get(f"/orders/{theirs.id}", headers=auth(token))).status_code == 403


@pytest.mark.asyncio
async def test_download_my_tickets_pdf(client, db_session):
    token = await login_as(client, db_session, "awa@client.ci", "participant")
    category = await _category(db_session)
    order = await _order(db_session, category, "awa@client.ci", tickets=2)

    response = await client.get(f"/orders/me/{order.id}/tickets.pdf", headers=auth(token))

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "attachment" in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF")
    assert response.content.count(b"/Type /Page\n") == 2


@pytest.mark.asyncio
async def test_download_excludes_cancelled_tickets(client, db_session):
    token = await login_as(client, db_session, "awa@client.ci", "participant")
    category = await _category(db_session)
    order = await _order(db_session, category, "awa@client.ci", tickets=2)
    first = (
        await db_session.execute(select(Ticket).where(Ticket.order_id == order.id).order_by(Ticket.id))
    ).scalars().first()
    first.status = TicketStatus.cancelled
    await db_session.commit()

    response = await client.get(f"/orders/me/{order.id}/tickets.pdf", headers=auth(token))

    assert response.status_code == 200
    assert response.content.count(b"/Type /Page\n") == 1


@pytest.mark.asyncio
async def test_download_refused_for_others_and_unpaid_orders(client, db_session):
    token = await login_as(client, db_session, "awa@client.ci", "participant")
    category = await _category(db_session)
    theirs = await _order(db_session, category, "voisin@client.ci")
    unpaid = await _order(db_session, category, "awa@client.ci", status=OrderStatus.pending, tickets=0)

    # Commande d'un autre : même réponse qu'une commande inexistante.
    assert (await client.get(f"/orders/me/{theirs.id}/tickets.pdf", headers=auth(token))).status_code == 404
    assert (await client.get("/orders/me/999999/tickets.pdf", headers=auth(token))).status_code == 404
    assert (await client.get(f"/orders/me/{unpaid.id}/tickets.pdf", headers=auth(token))).status_code == 400
