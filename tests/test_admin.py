from datetime import datetime, timedelta, timezone

import pytest

from app.models.order import Order, OrderStatus
from app.models.ticket import Ticket, TicketStatus
from app.models.ticket_category import TicketCategory
from tests.helpers import auth, create_user, login_as


# --- Utilisateurs -------------------------------------------------------------

@pytest.mark.asyncio
async def test_users_list_requires_admin(client, db_session):
    token = await login_as(client, db_session, "staff@pyconci.ci", "staff")
    response = await client.get("/admin/users/", headers=auth(token))
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_users_list_search_filter_and_pagination(client, db_session):
    token = await login_as(client, db_session, "admin@pyconci.ci", "admin")
    for i in range(3):
        await create_user(db_session, f"awa{i}@pyconci.ci", full_name=f"Awa {i}")
    await create_user(db_session, "modo@pyconci.ci", role="moderator", full_name="Koffi")

    page = (await client.get("/admin/users/?q=awa&page_size=2", headers=auth(token))).json()
    assert page["total"] == 3
    assert len(page["items"]) == 2

    page2 = (await client.get("/admin/users/?q=awa&page_size=2&page=2", headers=auth(token))).json()
    assert len(page2["items"]) == 1

    moderators = (await client.get("/admin/users/?role=moderator", headers=auth(token))).json()
    assert [u["email"] for u in moderators["items"]] == ["modo@pyconci.ci"]


@pytest.mark.asyncio
async def test_admin_can_change_role_and_deactivate(client, db_session):
    token = await login_as(client, db_session, "admin@pyconci.ci", "admin")
    user = await create_user(db_session, "futur-modo@pyconci.ci")

    response = await client.patch(f"/admin/users/{user.id}", json={"role": "moderator"}, headers=auth(token))
    assert response.status_code == 200
    assert response.json()["role"] == "moderator"

    response = await client.patch(f"/admin/users/{user.id}", json={"is_active": False}, headers=auth(token))
    assert response.status_code == 200
    assert response.json()["is_active"] is False


@pytest.mark.asyncio
async def test_admin_cannot_lock_himself_out(client, db_session):
    token = await login_as(client, db_session, "admin@pyconci.ci", "admin")
    me = (await client.get("/auth/me", headers=auth(token))).json()

    demote = await client.patch(f"/admin/users/{me['id']}", json={"role": "participant"}, headers=auth(token))
    assert demote.status_code == 400
    deactivate = await client.patch(f"/admin/users/{me['id']}", json={"is_active": False}, headers=auth(token))
    assert deactivate.status_code == 400


# --- Commandes et billets -----------------------------------------------------

async def _paid_order_with_ticket(db_session, name="Awa Koné", email="awa@client.ci", status=OrderStatus.paid):
    category = TicketCategory(name="Standard", price=15000, currency="XOF", quota=100)
    db_session.add(category)
    await db_session.commit()
    order = Order(
        customer_name=name,
        customer_email=email,
        customer_phone="+2250700000000",
        ticket_category_id=category.id,
        quantity=1,
        total_amount=15000,
        status=status,
        payment_reference=f"REF-{email}",
    )
    db_session.add(order)
    await db_session.commit()
    ticket = Ticket(order_id=order.id, qr_code=f"QR-{email}")
    db_session.add(ticket)
    await db_session.commit()
    return order, ticket


@pytest.mark.asyncio
async def test_orders_list(client, db_session):
    token = await login_as(client, db_session, "admin@pyconci.ci", "admin")
    await _paid_order_with_ticket(db_session)
    await _paid_order_with_ticket(db_session, name="Yao", email="yao@client.ci", status=OrderStatus.pending)

    page = (await client.get("/admin/orders?q=awa", headers=auth(token))).json()
    assert page["total"] == 1
    order = page["items"][0]
    assert order["customer_name"] == "Awa Koné"
    assert order["category_name"] == "Standard"
    assert order["tickets_count"] == 1

    pending = (await client.get("/admin/orders?status=en_attente", headers=auth(token))).json()
    assert [o["customer_email"] for o in pending["items"]] == ["yao@client.ci"]


@pytest.mark.asyncio
async def test_tickets_list_and_cancel(client, db_session):
    admin_token = await login_as(client, db_session, "admin@pyconci.ci", "admin")
    staff_token = await login_as(client, db_session, "staff@pyconci.ci", "staff")
    _, ticket = await _paid_order_with_ticket(db_session)

    # Le staff peut chercher un billet (accueil), mais pas le modifier.
    page = (await client.get("/admin/tickets?q=awa@client", headers=auth(staff_token))).json()
    assert page["total"] == 1
    assert page["items"][0]["qr_code"] == ticket.qr_code
    forbidden = await client.patch(f"/admin/tickets/{ticket.id}", json={"status": "annulé"}, headers=auth(staff_token))
    assert forbidden.status_code == 403

    response = await client.patch(
        f"/admin/tickets/{ticket.id}", json={"status": "annulé", "note": "Remboursé"}, headers=auth(admin_token)
    )
    assert response.status_code == 200
    assert response.json()["status"] == "annulé"
    assert response.json()["note"] == "Remboursé"


@pytest.mark.asyncio
async def test_order_tickets_download_and_resend(client, db_session, monkeypatch):
    from app.services import ticket_pdf

    sent = []
    monkeypatch.setattr(ticket_pdf, "send_notification_email", lambda *a, **kw: sent.append(kw))
    admin_token = await login_as(client, db_session, "admin@pyconci.ci", "admin")
    staff_token = await login_as(client, db_session, "staff@pyconci.ci", "staff")
    order, _ = await _paid_order_with_ticket(db_session)
    pending, _ = await _paid_order_with_ticket(db_session, email="yao@client.ci", status=OrderStatus.pending)

    pdf = await client.get(f"/admin/orders/{order.id}/tickets.pdf", headers=auth(admin_token))
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")

    resend = await client.post(f"/admin/orders/{order.id}/resend-tickets", headers=auth(admin_token))
    assert resend.status_code == 202
    assert [email["recipient"] for email in sent] == ["awa@client.ci"]

    # Pas de billets à remettre pour une commande non payée ; réservé aux admins.
    assert (await client.post(f"/admin/orders/{pending.id}/resend-tickets", headers=auth(admin_token))).status_code == 400
    assert (await client.post(f"/admin/orders/{order.id}/resend-tickets", headers=auth(staff_token))).status_code == 403
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_ticket_categories_rules(client, db_session):
    token = await login_as(client, db_session, "admin@pyconci.ci", "admin")
    today = datetime.now(timezone.utc).date()

    invalid = {"name": "VIP", "price": -1, "quota": 0}
    assert (await client.post("/tickets/categories", json=invalid, headers=auth(token))).status_code == 422
    reversed_dates = {"name": "VIP", "price": 50000, "quota": 10, "sale_start": "2027-05-10", "sale_end": "2027-05-01"}
    assert (await client.post("/tickets/categories", json=reversed_dates, headers=auth(token))).status_code == 400

    # Le quota ne descend pas sous les places réservées : 1 payée + 1 en attente = 2.
    order, _ = await _paid_order_with_ticket(db_session)
    db_session.add(
        Order(
            customer_name="Yao",
            customer_email="yao@client.ci",
            customer_phone="+2250700000001",
            ticket_category_id=order.ticket_category_id,
            quantity=1,
            total_amount=15000,
            status=OrderStatus.pending,
        )
    )
    await db_session.commit()
    category_url = f"/tickets/categories/{order.ticket_category_id}"
    too_low = await client.put(category_url, json={"quota": 1}, headers=auth(token))
    assert too_low.status_code == 400
    response = await client.put(category_url, json={"quota": 2, "price": 20000}, headers=auth(token))
    assert response.status_code == 200
    assert response.json()["quota"] == 2 and response.json()["price"] == 20000

    # SasPay refuse les montants sous 200 XOF : l'admin ne peut pas fixer un tel prix.
    assert (await client.put(category_url, json={"price": 199}, headers=auth(token))).status_code == 422
    cheap = {"name": "Cheap", "price": 199, "quota": 10}
    assert (await client.post("/tickets/categories", json=cheap, headers=auth(token))).status_code == 422
    assert (await client.put(category_url, json={"price": 200}, headers=auth(token))).status_code == 200
    # Une ancienne catégorie sous le minimum reste modifiable.
    old = TicketCategory(name="Ancienne", price=100, currency="XOF", quota=10)
    db_session.add(old)
    await db_session.commit()
    kept = await client.put(f"/tickets/categories/{old.id}", json={"quota": 20}, headers=auth(token))
    assert kept.status_code == 200 and kept.json()["price"] == 100

    # La période de vente est appliquée aux commandes.
    buyer = {"customer_name": "Awa", "customer_email": "awa@client.ci", "customer_phone": "+2250700000000", "quantity": 1}
    future = {"name": "Early", "price": 5000, "quota": 10, "sale_start": str(today + timedelta(days=3))}
    closed = {"name": "Late", "price": 5000, "quota": 10, "sale_end": str(today - timedelta(days=1))}
    open_now = {"name": "Open", "price": 5000, "quota": 10, "sale_start": str(today), "sale_end": str(today)}
    for body, expected in ((future, 400), (closed, 400), (open_now, 200)):
        category = (await client.post("/tickets/categories", json=body, headers=auth(token))).json()
        response = await client.post("/orders", json={**buyer, "ticket_category_id": category["id"]})
        assert response.status_code == expected, (body["name"], response.text)


@pytest.mark.asyncio
async def test_ticket_scan_at_entrance(client, db_session):
    staff_token = await login_as(client, db_session, "staff@pyconci.ci", "staff")
    participant_token = await login_as(client, db_session, "awa@client.ci", "participant")
    _, ticket = await _paid_order_with_ticket(db_session)
    url = f"/tickets/{ticket.qr_code}/verify"

    # Le scan modifie le billet : il passe par POST, un GET est refusé.
    assert (await client.get(url, headers=auth(staff_token))).status_code == 405
    assert (await client.post(url, headers=auth(participant_token))).status_code == 403

    # Premier scan : le billet passe à « utilisé », avec de quoi vérifier l'identité.
    first = (await client.post(url, headers=auth(staff_token))).json()
    assert first["valid"] is True
    assert first["status"] == "utilisé"
    assert first["customer_name"] == "Awa Koné"
    assert first["category_name"] == "Standard"

    # Second scan du même billet : refusé, mais on sait toujours à qui il appartient.
    second = (await client.post(url, headers=auth(staff_token))).json()
    assert second["valid"] is False
    assert second["status"] == "utilisé"
    assert second["customer_name"] == "Awa Koné"

    unknown = await client.post("/tickets/inconnu/verify", headers=auth(staff_token))
    assert unknown.status_code == 404


@pytest.mark.asyncio
async def test_stats_include_sales(client, db_session):
    token = await login_as(client, db_session, "admin@pyconci.ci", "admin")
    await _paid_order_with_ticket(db_session)
    await _paid_order_with_ticket(db_session, email="autre@client.ci", status=OrderStatus.pending)

    stats = (await client.get("/admin/stats/", headers=auth(token))).json()
    assert stats["revenue_total"] == 15000
    assert stats["orders_paid"] == 1
    assert stats["orders_pending"] == 1
    assert len(stats["sales_by_day"]) == 1
    assert stats["sales_by_day"][0]["tickets"] == 1


# --- Programme ----------------------------------------------------------------

@pytest.mark.asyncio
async def test_program_rooms_and_sessions_crud(client, db_session):
    token = await login_as(client, db_session, "staff@pyconci.ci", "staff")
    room = (await client.post("/program/rooms", json={"name": "Salle A", "capacity": 100}, headers=auth(token))).json()
    other = (await client.post("/program/rooms", json={"name": "Salle B", "capacity": 50}, headers=auth(token))).json()

    rooms = (await client.get("/program/rooms")).json()
    assert [r["name"] for r in rooms] == ["Salle A", "Salle B"]

    renamed = await client.put(f"/program/rooms/{room['id']}", json={"name": "Amphi"}, headers=auth(token))
    assert renamed.json()["name"] == "Amphi"
    duplicate = await client.put(f"/program/rooms/{other['id']}", json={"name": "Amphi"}, headers=auth(token))
    assert duplicate.status_code == 400

    start = datetime(2027, 3, 10, 9, 0, tzinfo=timezone.utc)
    first = (
        await client.post(
            "/program/sessions",
            json={"title": "Keynote", "room_id": room["id"], "start_at": start.isoformat(), "end_at": (start + timedelta(hours=1)).isoformat()},
            headers=auth(token),
        )
    ).json()
    second = (
        await client.post(
            "/program/sessions",
            json={"title": "Atelier", "room_id": room["id"], "start_at": (start + timedelta(hours=2)).isoformat(), "end_at": (start + timedelta(hours=3)).isoformat()},
            headers=auth(token),
        )
    ).json()

    # Déplacer la 2e session sur le créneau de la 1re : chevauchement refusé.
    overlap = await client.put(
        f"/program/sessions/{second['id']}", json={"start_at": start.isoformat(), "end_at": (start + timedelta(minutes=30)).isoformat()}, headers=auth(token)
    )
    assert overlap.status_code == 400
    reversed_times = await client.put(
        f"/program/sessions/{second['id']}", json={"end_at": start.isoformat()}, headers=auth(token)
    )
    assert reversed_times.status_code == 400
    moved = await client.put(f"/program/sessions/{second['id']}", json={"room_id": other["id"], "title": "Atelier déplacé"}, headers=auth(token))
    assert moved.status_code == 200
    assert moved.json()["room_id"] == other["id"]

    # Une salle qui contient des sessions ne peut pas être supprimée.
    assert (await client.delete(f"/program/rooms/{room['id']}", headers=auth(token))).status_code == 400
    assert (await client.delete(f"/program/sessions/{first['id']}", headers=auth(token))).status_code == 204
    assert (await client.delete(f"/program/rooms/{room['id']}", headers=auth(token))).status_code == 204


# --- Articles et sponsors -----------------------------------------------------

@pytest.mark.asyncio
async def test_articles_drafts_only_for_admin(client, db_session):
    token = await login_as(client, db_session, "admin@pyconci.ci", "admin")
    await client.post(
        "/articles/", json={"title": "Brouillon", "slug": "brouillon", "content": "..."}, headers=auth(token)
    )

    assert (await client.get("/articles/")).json() == []
    assert (await client.get("/articles/?include_drafts=true")).status_code == 403
    drafts = (await client.get("/articles/?include_drafts=true", headers=auth(token))).json()
    assert [a["slug"] for a in drafts] == ["brouillon"]


@pytest.mark.asyncio
async def test_sponsor_levels_update_and_delete(client, db_session):
    token = await login_as(client, db_session, "admin@pyconci.ci", "admin")
    gold = (await client.post("/sponsors/niveaux", json={"nom": "Or", "ordre_affichage": 1}, headers=auth(token))).json()
    silver = (await client.post("/sponsors/niveaux", json={"nom": "Argent", "ordre_affichage": 2}, headers=auth(token))).json()
    await client.post(
        "/sponsors/",
        json={"nom": "ACME", "logo_url": "https://acme.ci/logo.png", "lien_site": "https://acme.ci", "niveau_id": gold["id"]},
        headers=auth(token),
    )

    updated = await client.put(
        f"/sponsors/niveaux/{gold['id']}", json={"nom": "Gold", "ordre_affichage": 1, "couleur": "#FFD700"}, headers=auth(token)
    )
    assert updated.json()["nom"] == "Gold"
    assert (await client.delete(f"/sponsors/niveaux/{gold['id']}", headers=auth(token))).status_code == 400
    assert (await client.delete(f"/sponsors/niveaux/{silver['id']}", headers=auth(token))).status_code == 204


# --- CFP ----------------------------------------------------------------------

@pytest.mark.asyncio
async def test_cfp_speaker_info_and_internal_comment(client, db_session, monkeypatch):
    from app.api.v1.routers import cfp as cfp_module

    sent = []
    monkeypatch.setattr(
        cfp_module,
        "send_notification_email",
        lambda background_tasks, recipient, subject, message, attachments=None: sent.append(subject),
    )

    speaker_token = await login_as(client, db_session, "speaker@pyconci.ci", "participant")
    submission = (
        await client.post(
            "/cfp/submissions",
            json={"title": "FastAPI", "description": "Une description.", "topic": "Web", "level": "Débutant", "format": "talk"},
            headers=auth(speaker_token),
        )
    ).json()
    admin_token = await login_as(client, db_session, "admin@pyconci.ci", "admin")

    listing = (await client.get("/cfp/submissions", headers=auth(admin_token))).json()
    assert listing[0]["speaker"]["email"] == "speaker@pyconci.ci"

    # Note interne seule : le statut ne change pas.
    response = await client.patch(
        f"/cfp/submissions/{submission['id']}/status", json={"review_comment": "Très bon sujet"}, headers=auth(admin_token)
    )
    assert response.status_code == 200
    assert response.json()["status"] == "soumis"
    assert response.json()["review_comment"] == "Très bon sujet"
    assert sent == []  # pas d'email sans changement de statut

    # Le speaker ne voit pas la note interne.
    own = (await client.get(f"/cfp/submissions/{submission['id']}", headers=auth(speaker_token))).json()
    assert own["review_comment"] is None
    assert own["speaker"] is None

    # L'email de changement de statut affiche la valeur lisible du statut.
    # Une acceptation n'envoie rien : l'admin envoie le courrier type (test_speakers_and_invitations.py).
    for new_status in ("en_revue", "accepté"):
        await client.patch(
            f"/cfp/submissions/{submission['id']}/status", json={"status": new_status}, headers=auth(admin_token)
        )
    assert sent == ["Statut CFP mis à jour : en_revue"]


# --- Commande create_admin ----------------------------------------------------

@pytest.mark.asyncio
async def test_create_admin_command(db_session, monkeypatch):
    from sqlalchemy import select

    from app import create_admin as module
    from app.models.user import User, UserRole

    class _SessionFactory:
        # Fait utiliser à la commande la session de la base de test.
        def __call__(self):
            return self

        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(module, "AsyncSessionLocal", _SessionFactory())

    with pytest.raises(ValueError):
        await module.create_or_promote_admin("nouveau@pyconci.ci", None, "court")

    user, created = await module.create_or_promote_admin("nouveau@pyconci.ci", "Nouvel Admin", "MotDePasse123")
    assert created and user.role == UserRole.admin

    await create_user(db_session, "existant@pyconci.ci")
    user, created = await module.create_or_promote_admin("existant@pyconci.ci", None, None)
    assert not created
    stored = (await db_session.execute(select(User).filter_by(email="existant@pyconci.ci"))).scalar_one()
    assert stored.role == UserRole.admin


# --- Signalements (code de conduite) -------------------------------------------

@pytest.mark.asyncio
async def test_conduct_report_alerts_admins_and_tracks_follow_up(client, db_session, monkeypatch):
    from app.api.v1.routers import conduct_reports as module

    sent = []
    monkeypatch.setattr(module, "send_notification_email", lambda *a, **kw: sent.append(kw))
    token = await login_as(client, db_session, "admin@pyconci.ci", "admin")
    await create_user(db_session, "ancien.admin@pyconci.ci", "admin")
    await create_user(db_session, "staff@pyconci.ci", "staff")
    from sqlalchemy import update
    from app.models.user import User
    await db_session.execute(update(User).where(User.email == "ancien.admin@pyconci.ci").values(is_active=False))
    await db_session.commit()

    description = "Remarques déplacées répétées pendant l'atelier de l'après-midi."
    response = await client.post("/conduct-reports/", json={"description": description, "incident_location": "Salle B"})
    assert response.status_code == 201

    # Seuls les admins actifs sont prévenus, sans le contenu du signalement.
    assert [email["recipient"] for email in sent] == ["admin@pyconci.ci"]
    assert description not in sent[0]["message"]

    [report] = (await client.get("/conduct-reports/", headers=auth(token))).json()
    assert report["status"] == "new" and report["internal_note"] is None

    url = f"/conduct-reports/{report['id']}"
    noted = await client.put(url, json={"internal_note": "Personne contactée"}, headers=auth(token))
    assert noted.json()["status"] == "new" and noted.json()["internal_note"] == "Personne contactée"
    resolved = await client.put(url, json={"status": "resolved"}, headers=auth(token))
    assert resolved.json()["status"] == "resolved" and resolved.json()["internal_note"] == "Personne contactée"

    staff_token = await login_as(client, db_session, "staff2@pyconci.ci", "staff")
    assert (await client.get("/conduct-reports/", headers=auth(staff_token))).status_code == 403
