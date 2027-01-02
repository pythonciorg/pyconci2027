"""Courriers types, espace speaker, codes d'invitation et programme."""
import asyncio
import io
from datetime import date, timedelta

import pytest
import pytest_asyncio
from PIL import Image

from app.core.config import get_settings
from app.models.cfp_submission import CFPSubmission, SubmissionFormat, SubmissionStatus
from app.models.speaker import Speaker
from app.models.ticket_category import TicketCategory
from app.services import email_template_service, ticket_pdf
from app.tasks import email_tasks
from tests.helpers import auth, create_user, login, login_as

PDF = b"%PDF-1.4 presentation"


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "upload_dir", str(tmp_path))
    return tmp_path


@pytest.fixture(autouse=True)
def letters(monkeypatch):
    """Courriers envoyés par l'admin : jamais de vrai envoi."""
    sent = []
    monkeypatch.setattr(
        email_tasks,
        "send_email_now",
        lambda recipient, subject, message, html=None: sent.append(
            {"to": recipient, "subject": subject, "text": message, "html": html}
        ),
    )
    return sent


@pytest.fixture(autouse=True)
def ticket_emails(monkeypatch):
    sent = []
    monkeypatch.setattr(ticket_pdf, "send_notification_email", lambda *a, **kw: sent.append(kw))
    return sent


@pytest_asyncio.fixture
async def admin(client, db_session):
    return auth(await login_as(client, db_session, "admin@pyconci.ci", "admin"))


async def _submission(db_session, status, email="awa@pyconci.ci", name="Awa Koné", title="FastAPI <avancé>"):
    user = await create_user(db_session, email, full_name=name)
    submission = CFPSubmission(
        speaker_id=user.id, title=title, description="Description", topic="Web", level="Débutant",
        format=SubmissionFormat.talk, status=status,
    )
    db_session.add(submission)
    await db_session.commit()
    return submission


async def _speaker(client, admin, **values):
    response = await client.post("/speakers/", json={"name": "Yao", "email": "yao@pyconci.ci", **values}, headers=admin)
    assert response.status_code == 201, response.text
    rows = (await client.get("/admin/speakers", headers=admin)).json()
    row = next(r for r in rows if r["id"] == response.json()["id"])
    row["path"] = "/espace-speaker/" + row["link"].rsplit("/", 1)[1]
    return row


async def _category(db_session, quota=10, **values):
    category = TicketCategory(**{"name": "Speaker", "price": 5000, "quota": quota, **values})
    db_session.add(category)
    await db_session.commit()
    return category


async def _code(client, admin, category, **values):
    body = {"ticket_category_id": category.id, "max_uses": 5, "speakers_only": False, **values}
    response = await client.post("/admin/promo-codes", json=body, headers=admin)
    assert response.status_code == 201, response.text
    return response.json()


async def _redeem(client, code, email="yao@pyconci.ci"):
    return await client.post(
        "/orders/invitation", json={"code": code, "customer_name": "Yao", "customer_email": email}
    )


def _image(fmt="PNG", size=(1600, 800)):
    output = io.BytesIO()
    Image.new("RGB", size, "red").save(output, fmt)
    return output.getvalue()


# --- Courriers -----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_templates_can_be_edited_and_reset(client, admin):
    listed = (await client.get("/admin/email-templates", headers=admin)).json()
    assert [t["key"] for t in listed] == ["cfp_accepted", "cfp_rejected", "speaker_info"]
    assert all(t["is_default"] for t in listed)

    body = {"subject": "Bravo {nom}", "body": "Votre talk {titre}"}
    saved = await client.put("/admin/email-templates/cfp_accepted", json=body, headers=admin)
    assert saved.json()["subject"] == "Bravo {nom}" and not saved.json()["is_default"]
    assert (await client.get("/admin/email-templates", headers=admin)).json()[0]["body"] == "Votre talk {titre}"

    # Une faute dans une variable, ou le lien personnel dans un refus : refusés.
    for key, text in (("cfp_accepted", "Bonjour {prenom}"), ("cfp_rejected", "{lien}")):
        response = await client.put(f"/admin/email-templates/{key}", json={"subject": "x", "body": text}, headers=admin)
        assert response.status_code == 400
        assert "Variable inconnue" in response.json()["detail"]

    reset = await client.delete("/admin/email-templates/cfp_accepted", headers=admin)
    assert reset.json()["is_default"]
    assert (await client.put("/admin/email-templates/autre", json=body, headers=admin)).status_code == 404


@pytest.mark.asyncio
async def test_new_routes_are_admin_only(client, db_session):
    staff = auth(await login_as(client, db_session, "staff@pyconci.ci", "staff"))
    for method, path in (
        ("GET", "/admin/email-templates"),
        ("POST", "/admin/cfp/1/send-decision"),
        ("POST", "/admin/speakers/1/send-info"),
        ("POST", "/admin/speakers/import-accepted"),
        ("GET", "/admin/promo-codes"),
    ):
        assert (await client.request(method, path, headers=staff)).status_code == 403, path
        assert (await client.request(method, path)).status_code == 401, path


def test_render_formats_and_escapes():
    subject, text, html = email_template_service.render(
        "Bonjour\n{nom}", "# Titre\n\n**{nom}** & co\n\n- un\n- deux\n\nVoir https://pycon.ci/a?b=1&c=2.",
        {"nom": "<script>{lien}"},
    )
    assert subject == "Bonjour <script>{lien}"
    assert "<script>" not in html
    assert "<strong>&lt;script&gt;{lien}</strong> &amp; co" in html
    assert "<li>un</li><li>deux</li>" in html
    assert 'href="https://pycon.ci/a?b=1&amp;c=2"' in html
    assert "**" not in text and "# " not in text


@pytest.mark.asyncio
async def test_preview_and_test_email(client, admin, letters):
    body = {"subject": "Bonjour {nom}", "body": "**{titre}**"}
    preview = (await client.post("/admin/email-templates/cfp_rejected/preview", json=body, headers=admin)).json()
    assert preview["subject"] == "Bonjour Awa Koné"
    assert "<strong>Découvrir FastAPI</strong>" in preview["html"]
    assert letters == []
    await client.post("/admin/email-templates/cfp_rejected/test", json=body, headers=admin)
    assert [(m["to"], m["subject"]) for m in letters] == [("admin@pyconci.ci", "[TEST] Bonjour Awa Koné")]


@pytest.mark.asyncio
async def test_accepted_letter_gives_a_working_private_link(client, db_session, admin, letters):
    submission = await _submission(db_session, SubmissionStatus.accepted)
    url = f"/admin/cfp/{submission.id}/send-decision"
    assert (await client.post(url, headers=admin)).status_code == 200
    [letter] = letters
    assert letter["to"] == "awa@pyconci.ci"
    assert "FastAPI <avancé>" in letter["text"]
    assert "FastAPI &lt;avancé&gt;" in letter["html"]

    speaker = (await client.get("/admin/speakers", headers=admin)).json()[0]
    assert speaker["link"] in letter["text"]
    path = "/espace-speaker/" + speaker["link"].rsplit("/", 1)[1]
    assert (await client.get(f"{path}/profile")).json()["name"] == "Awa Koné"
    # Pas encore annoncée sur le site.
    assert (await client.get("/speakers/")).json() == []

    # Pas de doublon, sauf demande explicite.
    assert (await client.post(url, headers=admin)).status_code == 409
    assert (await client.post(f"{url}?force=true", headers=admin)).status_code == 200
    assert len(letters) == 2
    assert len((await client.get("/admin/speakers", headers=admin)).json()) == 1

    # Changement de décision après l'envoi : le nouveau courrier peut partir.
    await client.patch(f"/cfp/submissions/{submission.id}/status", json={"status": "refusé"}, headers=admin)
    assert (await client.post(url, headers=admin)).status_code == 200
    assert "espace-speaker" not in letters[-1]["text"]


@pytest.mark.asyncio
async def test_letter_needs_a_decision_and_is_not_marked_sent_on_failure(client, db_session, admin, monkeypatch):
    pending = await _submission(db_session, SubmissionStatus.in_review)
    assert (await client.post(f"/admin/cfp/{pending.id}/send-decision", headers=admin)).status_code == 400
    refused = await _submission(db_session, SubmissionStatus.rejected, email="b@pyconci.ci")

    def fail(*args, **kwargs):
        raise email_tasks.EmailSendError("panne")

    monkeypatch.setattr(email_tasks, "send_email_now", fail)
    assert (await client.post(f"/admin/cfp/{refused.id}/send-decision", headers=admin)).status_code == 502
    await db_session.refresh(refused)
    assert refused.decision_emailed_at is None


def test_send_email_now_refuses_without_smtp():
    # Fonction d'origine : sans SMTP, l'admin ne doit pas croire que le courrier est parti.
    import importlib.util

    spec = importlib.util.spec_from_file_location("email_tasks_copy", email_tasks.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with pytest.raises(module.EmailSendError):
        module.send_email_now("a@b.ci", "x", "y")
    message = module._build_message("a@b.ci", "x", "texte", [], "<p>html</p>")
    assert [part.get_content_type() for part in message.iter_parts()] == ["text/plain", "text/html"]


# --- Speakers ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_manual_speaker_and_info_letter(client, admin, letters):
    speaker = await _speaker(client, admin)
    public = (await client.get("/speakers/")).json()
    assert [s["name"] for s in public] == ["Yao"]
    assert "email" not in public[0] and "link" not in public[0]

    url = f"/admin/speakers/{speaker['id']}/send-info"
    assert (await client.post(url, headers=admin)).status_code == 200
    assert speaker["link"] in letters[0]["text"]
    assert (await client.post(url, headers=admin)).status_code == 409

    await client.put(f"/speakers/{speaker['id']}", json={"is_published": False}, headers=admin)
    assert (await client.get("/speakers/")).json() == []
    assert (await client.get(f"/speakers/{speaker['id']}")).status_code == 404


@pytest.mark.asyncio
async def test_import_accepted_speakers(client, db_session, admin):
    await _submission(db_session, SubmissionStatus.accepted)
    await _submission(db_session, SubmissionStatus.rejected, email="non@pyconci.ci")
    for expected in (1, 0):
        assert (await client.post("/admin/speakers/import-accepted", headers=admin)).json() == {"created": expected}


@pytest.mark.asyncio
async def test_connected_speaker_manages_own_profile(client, db_session, admin, upload_dir):
    await _submission(db_session, SubmissionStatus.accepted)
    await _submission(db_session, SubmissionStatus.accepted, email="autre@pyconci.ci", name="Autre")
    awa = auth(await login(client, "awa@pyconci.ci"))
    assert (await client.get("/auth/me", headers=awa)).json()["is_speaker"] is True
    # Lire son compte ne crée rien ; ouvrir son profil le crée, masqué du site.
    assert (await client.get("/admin/speakers", headers=admin)).json() == []
    assert (await client.get("/speaker/profile", headers=awa)).json()["name"] == "Awa Koné"
    assert (await client.get("/speakers/")).json() == []

    body = {"name": "Awa K.", "bio": "Dev", "social_links": "github.com/awa", "presentation_url": "https://s.example/1"}
    hidden = {"id": 99, "email": "x@x.ci", "is_published": True}
    saved = await client.put("/speaker/profile", json={**body, **hidden}, headers=awa)
    assert saved.status_code == 200 and saved.json()["email"] == "awa@pyconci.ci"
    photo = await client.post("/speaker/photo", files={"file": ("a.png", _image())}, headers=awa)
    assert photo.status_code == 200, photo.text
    slides = await client.post("/speaker/presentation", files={"file": ("a.pdf", PDF)}, headers=awa)
    assert slides.status_code == 200, slides.text
    assert (await client.post("/speaker/photo", files={"file": ("a.png", b"non")}, headers=awa)).status_code == 400

    profile = (await client.get("/speaker/profile", headers=awa)).json()
    assert body.items() <= profile.items()
    assert profile["photo_url"] and profile["presentation_name"] == "a.pdf"
    assert len(list(upload_dir.iterdir())) == 2

    other = auth(await login(client, "autre@pyconci.ci"))
    other_profile = (await client.get("/speaker/profile", headers=other)).json()
    assert other_profile["name"] == "Autre" and other_profile["photo_url"] is None
    rows = (await client.get("/admin/speakers", headers=admin)).json()
    assert len(rows) == 2 and not any(r["is_published"] for r in rows)


@pytest.mark.asyncio
async def test_speaker_added_by_admin_is_found_by_email(client, db_session, admin):
    speaker = await _speaker(client, admin, email="Yao@pyconci.ci")
    yao = auth(await login_as(client, db_session, "yao@pyconci.ci", "participant"))
    assert (await client.get("/auth/me", headers=yao)).json()["is_speaker"] is True
    assert (await client.get("/speaker/profile", headers=yao)).json()["id"] == speaker["id"]
    [row] = (await client.get("/admin/speakers", headers=admin)).json()
    assert row["user_id"] and row["is_published"]


@pytest.mark.asyncio
async def test_speaker_routes_refuse_other_accounts(client, db_session, admin):
    await _submission(db_session, SubmissionStatus.rejected)
    refused = auth(await login(client, "awa@pyconci.ci"))
    assert (await client.get("/auth/me", headers=refused)).json()["is_speaker"] is False
    for method, path, body in (
        ("GET", "/speaker/profile", {}),
        ("PUT", "/speaker/profile", {"json": {"name": "x"}}),
        ("POST", "/speaker/photo", {"files": {"file": ("a.png", _image())}}),
        ("POST", "/speaker/presentation", {"files": {"file": ("a.pdf", PDF)}}),
    ):
        assert (await client.request(method, path, headers=refused, **body)).status_code == 403, path
        assert (await client.request(method, path, **body)).status_code == 401, path
    assert (await client.get("/admin/speakers", headers=admin)).json() == []


@pytest.mark.asyncio
async def test_simultaneous_first_visits_create_one_profile(client, db_session, admin):
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.db.session import get_db
    from app.main import app
    from tests.conftest import TEST_DATABASE_URL

    await _submission(db_session, SubmissionStatus.accepted)
    awa = auth(await login(client, "awa@pyconci.ci"))
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)

    async def own_session():
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session

    previous = app.dependency_overrides[get_db]
    app.dependency_overrides[get_db] = own_session
    try:
        responses = await asyncio.gather(*(client.get("/speaker/profile", headers=awa) for _ in range(5)))
    finally:
        app.dependency_overrides[get_db] = previous
        await engine.dispose()
    assert [r.status_code for r in responses] == [200] * 5
    assert len({r.json()["id"] for r in responses}) == 1


@pytest.mark.asyncio
async def test_speaker_edits_profile_with_private_link(client, admin):
    speaker = await _speaker(client, admin)
    page = await client.get(speaker["path"])
    assert page.status_code == 200 and page.headers["referrer-policy"] == "no-referrer"

    body = {"name": "Yao K.", "bio": "Dev", "social_links": None, "presentation_url": "https://slides.example/1"}
    updated = await client.put(f"{speaker['path']}/profile", json=body)
    assert updated.status_code == 200 and updated.json()["bio"] == "Dev"
    # Le speaker ne peut ni se publier, ni changer d'email.
    await client.put(f"{speaker['path']}/profile", json={**body, "email": "x@x.ci", "is_published": False})
    row = (await client.get("/admin/speakers", headers=admin)).json()[0]
    assert row["email"] == "yao@pyconci.ci" and row["is_published"]

    bad = await client.put(f"{speaker['path']}/profile", json={**body, "presentation_url": "javascript:alert(1)"})
    assert bad.status_code == 422
    assert (await client.get("/espace-speaker/faux/profile")).status_code == 404


@pytest.mark.asyncio
async def test_photo_upload(client, admin, upload_dir):
    speaker = await _speaker(client, admin)
    url = f"{speaker['path']}/photo"
    for _ in range(2):
        response = await client.post(url, files={"file": ("moi.png", _image(), "image/png")})
        assert response.status_code == 200, response.text
    # L'ancienne photo est supprimée.
    assert len(list(upload_dir.iterdir())) == 1

    photo_path = response.json()["photo_url"].split("/speakers/")[1]
    photo = await client.get(f"/speakers/{photo_path}")
    assert photo.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(photo.content)).size == (1000, 500)

    await client.put(f"/speakers/{speaker['id']}", json={"is_published": False}, headers=admin)
    assert (await client.get(f"/speakers/{photo_path.split('?')[0]}")).status_code == 404

    for content in (b"pas une image", b""):
        assert (await client.post(url, files={"file": ("moi.png", content, "image/png")})).status_code == 400
    assert (await client.post(url, files={"file": ("x.png", b"0" * (5 * 1024 * 1024 + 1), "image/png")})).status_code == 413


@pytest.mark.asyncio
async def test_presentation_upload_is_private(client, admin, upload_dir):
    speaker = await _speaker(client, admin)
    url = f"{speaker['path']}/presentation"
    # Plus de 1 Mo : au-dessus de la limite des autres routes.
    content = PDF + b"0" * 2_000_000
    response = await client.post(url, files={"file": ("../mes slides.pdf", content, "application/pdf")})
    assert response.status_code == 200, response.text
    assert response.json()["presentation_name"] == "mes slides.pdf"
    assert "presentation_name" not in (await client.get("/speakers/")).json()[0]

    download = f"/admin/speakers/{speaker['id']}/presentation"
    assert (await client.get(download)).status_code == 401
    got = await client.get(download, headers=admin)
    assert got.content == content and got.headers["content-disposition"].startswith("attachment")

    for name, data in (("x.html", b"<html>"), ("x.pdf", b"<html>")):
        assert (await client.post(url, files={"file": (name, data, "application/pdf")})).status_code == 400

    assert (await client.delete(f"/speakers/{speaker['id']}", headers=admin)).status_code == 204
    assert list(upload_dir.iterdir()) == []


# --- Codes d'invitation --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_invitation_gives_a_free_ticket(client, db_session, admin, ticket_emails):
    # Vente terminée : une invitation reste possible.
    category = await _category(db_session, sale_end=date.today() - timedelta(days=5))
    promo = await _code(client, admin, category)
    assert promo["code"].startswith("PYCON-")

    response = await _redeem(client, f" {promo['code'].lower()} ")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "payé" and response.json()["total_amount"] == 0
    [email] = ticket_emails
    assert email["recipient"] == "yao@pyconci.ci"
    assert "paiement" not in email["message"]
    assert email["attachments"][0]["content"].startswith(b"%PDF")

    # Un seul billet par adresse.
    assert (await _redeem(client, promo["code"], "YAO@pyconci.ci")).status_code == 409
    assert (await client.get("/admin/promo-codes", headers=admin)).json()[0]["uses"] == 1
    order = (await client.get("/admin/orders", headers=admin)).json()["items"][0]
    assert order["promo_code"] == promo["code"]
    ticket = (await client.get("/admin/tickets", headers=admin)).json()["items"][0]
    scan = (await client.post(f"/tickets/{ticket['qr_code']}/verify", headers=admin)).json()
    assert scan["valid"] and "Invitation" in scan["note"]


@pytest.mark.asyncio
async def test_invitation_limits(client, db_session, admin, ticket_emails):
    category = await _category(db_session, quota=2)
    once = await _code(client, admin, category, max_uses=1)
    assert (await _redeem(client, once["code"], "a@pyconci.ci")).status_code == 200
    assert (await _redeem(client, once["code"], "b@pyconci.ci")).status_code == 400

    old = await _code(client, admin, category, expires_on=str(date.today() - timedelta(days=2)))
    assert (await _redeem(client, old["code"])).status_code == 400

    many = await _code(client, admin, category)
    await client.patch(f"/admin/promo-codes/{many['id']}", json={"is_active": False}, headers=admin)
    assert (await _redeem(client, many["code"])).status_code == 404
    await client.patch(f"/admin/promo-codes/{many['id']}", json={"is_active": True}, headers=admin)
    assert (await _redeem(client, many["code"], "c@pyconci.ci")).status_code == 200
    # Quota de la catégorie atteint.
    assert (await _redeem(client, many["code"], "d@pyconci.ci")).status_code == 400
    assert (await _redeem(client, "INCONNU")).status_code == 404
    assert len(ticket_emails) == 2


@pytest.mark.asyncio
async def test_code_reserved_to_speakers(client, db_session, admin):
    category = await _category(db_session)
    promo = await _code(client, admin, category, code="speaker-2027", speakers_only=True)
    assert promo["code"] == "SPEAKER-2027"
    await _submission(db_session, SubmissionStatus.accepted, email="Oui@pyconci.ci")
    await _submission(db_session, SubmissionStatus.rejected, email="non@pyconci.ci")
    await _speaker(client, admin)

    assert (await _redeem(client, promo["code"], "oui@pyconci.ci")).status_code == 200
    assert (await _redeem(client, promo["code"], "yao@pyconci.ci")).status_code == 200
    for email in ("non@pyconci.ci", "inconnu@pyconci.ci"):
        assert (await _redeem(client, promo["code"], email)).status_code == 403

    body = {"ticket_category_id": category.id, "max_uses": 1, "code": "SPEAKER-2027"}
    assert (await client.post("/admin/promo-codes", json=body, headers=admin)).status_code == 409
    assert (await client.post("/admin/promo-codes", json={**body, "code": "é!"}, headers=admin)).status_code == 422


@pytest.mark.asyncio
async def test_simultaneous_invitations_cannot_exceed_the_limit(client, db_session, admin, ticket_emails):
    """Chaque demande a sa propre connexion, comme en production."""
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.db.session import get_db
    from app.main import app
    from tests.conftest import TEST_DATABASE_URL

    category = await _category(db_session)
    promo = await _code(client, admin, category, max_uses=1)
    await db_session.commit()

    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)

    async def own_session():
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = own_session
    results = await asyncio.gather(*(_redeem(client, promo["code"], f"s{i}@pyconci.ci") for i in range(6)))
    await engine.dispose()
    assert sorted(r.status_code for r in results) == [200] + [400] * 5
    assert len(ticket_emails) == 1


# --- Programme -----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_program_checks(client, admin):
    room = (await client.post("/program/rooms", json={"name": "A", "capacity": 50}, headers=admin)).json()
    speaker = await _speaker(client, admin)

    def session(start, end):
        return {"title": "Talk", "room_id": room["id"], "speaker_id": speaker["id"],
                "start_at": f"2027-02-01T{start}:00Z", "end_at": f"2027-02-01T{end}:00Z"}

    async def create(start, end):
        return await client.post("/program/sessions", json=session(start, end), headers=admin)

    assert (await create("11:00", "12:00")).status_code == 200
    assert (await create("09:00", "10:00")).status_code == 200
    assert (await create("10:00", "09:00")).status_code == 400
    # Chevauche deux sessions à la fois.
    assert (await create("09:30", "11:30")).status_code == 400
    assert [s["start_at"][11:16] for s in (await client.get("/program")).json()] == ["09:00", "11:00"]
    # Un speaker au programme ne peut pas être supprimé.
    assert (await client.delete(f"/speakers/{speaker['id']}", headers=admin)).status_code == 400


# --- Thématiques, sujets et page publique des speakers --------------------------------------


async def _topic(client, admin, name="Développement web"):
    response = await client.post("/topics", json={"name": name}, headers=admin)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.asyncio
async def test_topics_can_be_added_renamed_and_deleted(client, db_session, admin):
    topic = await _topic(client, admin, "  Éducation & Jeunesse ")
    assert (topic["slug"], topic["name"]) == ("education-jeunesse", "Éducation & Jeunesse")
    assert (await client.post("/topics", json={"name": "éducation & jeunesse"}, headers=admin)).status_code == 409
    assert (await client.post("/topics", json={"name": "  "}, headers=admin)).status_code == 422

    renamed = await client.put(f"/topics/{topic['id']}", json={"name": "Éducation", "name_en": "Education"}, headers=admin)
    assert renamed.json() == {**topic, "name": "Éducation", "name_en": "Education"}
    # Le slug d'origine est pris : le suivant est numéroté.
    assert (await _topic(client, admin, "Éducation Jeunesse"))["slug"] == "education-jeunesse-2"
    assert len((await client.get("/topics")).json()) == 2

    submission = await _submission(db_session, SubmissionStatus.submitted)
    submission.topic = topic["slug"]
    await db_session.commit()
    assert (await client.delete(f"/topics/{topic['id']}", headers=admin)).status_code == 400
    submission.topic = "autre"
    await db_session.commit()
    assert (await client.delete(f"/topics/{topic['id']}", headers=admin)).status_code == 204

    participant = auth(await login_as(client, db_session, "p@pyconci.ci", "participant"))
    assert (await client.post("/topics", json={"name": "x"}, headers=participant)).status_code == 403
    assert (await client.post("/topics", json={"name": "x"})).status_code == 401


@pytest.mark.asyncio
async def test_team_changes_only_the_topic_of_a_submission(client, db_session, admin):
    submission = await _submission(db_session, SubmissionStatus.accepted)
    topic = await _topic(client, admin)
    url = f"/cfp/submissions/{submission.id}/topic"
    changed = await client.patch(url, json={"topic": topic["slug"], "title": "Piraté"}, headers=admin)
    assert changed.status_code == 200, changed.text
    assert changed.json()["topic"] == topic["slug"]
    assert changed.json()["title"] == "FastAPI <avancé>" and changed.json()["status"] == "accepté"
    assert (await client.patch(url, json={"topic": "inconnu"}, headers=admin)).status_code == 400
    owner = auth(await login_as(client, db_session, "p@pyconci.ci", "participant"))
    assert (await client.patch(url, json={"topic": topic["slug"]}, headers=owner)).status_code == 403


@pytest.mark.asyncio
async def test_late_speaker_talk_reaches_the_public_pages(client, db_session, admin, letters):
    web, data = await _topic(client, admin), await _topic(client, admin, "Data")
    speaker = await _speaker(client, admin, bio="Dev", social_links="linkedin.com/in/yao, yao@gmail.com")
    talk = {"title": "Django", "description": "Résumé", "topic": web["slug"], "level": "debutant", "format": "talk"}
    url = f"/admin/speakers/{speaker['id']}/talks"
    created = await client.post(url, json=talk, headers=admin)
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "accepté"
    assert letters == []
    assert (await client.post(url, json={**talk, "topic": "inconnu"}, headers=admin)).status_code == 400
    # Le profil est relié au compte créé : l'import ne le duplique pas.
    assert (await client.post("/admin/speakers/import-accepted", headers=admin)).json() == {"created": 0}

    public = (await client.get(f"/speakers/{speaker['id']}")).json()
    assert public["links"] == [{"label": "LinkedIn", "url": "https://linkedin.com/in/yao"}]
    assert [(t["title"], t["topic"], t["format"], t["start_at"]) for t in public["talks"]] == [("Django", web["slug"], "talk", None)]
    assert "email" not in public

    room = (await client.post("/program/rooms", json={"name": "A", "capacity": 50}, headers=admin)).json()
    session = {"title": "Django", "room_id": room["id"], "speaker_id": speaker["id"], "topic": web["slug"],
               "start_at": "2027-01-23T09:00:00Z", "end_at": "2027-01-23T10:00:00Z"}
    assert (await client.post("/program/sessions", json=session, headers=admin)).status_code == 200
    # Au programme : un seul sujet, avec son horaire. Un changement de thème est suivi par la session.
    await client.patch(f"/cfp/submissions/{created.json()['id']}/topic", json={"topic": data["slug"]}, headers=admin)
    [shown] = (await client.get("/speakers/")).json()[0]["talks"]
    assert (shown["topic"], shown["format"], shown["start_at"][:10]) == (data["slug"], "talk", "2027-01-23")
    assert (await client.get("/program")).json()[0]["speaker"] == {"id": speaker["id"], "name": "Yao", "photo_url": None}

    await client.put(f"/speakers/{speaker['id']}", json={"is_published": False}, headers=admin)
    assert (await client.get("/program")).json()[0]["speaker"] is None


@pytest.mark.asyncio
async def test_talk_needs_an_email_and_a_free_account(client, db_session, admin):
    topic = await _topic(client, admin)
    talk = {"title": "T", "description": "D", "topic": topic["slug"], "level": "avance", "format": "atelier"}
    nobody = await _speaker(client, admin, email=None)
    assert (await client.post(f"/admin/speakers/{nobody['id']}/talks", json=talk, headers=admin)).status_code == 400
    first = await _speaker(client, admin)
    twin = await _speaker(client, admin, email="YAO@pyconci.ci")
    assert (await client.post(f"/admin/speakers/{first['id']}/talks", json=talk, headers=admin)).status_code == 201
    assert (await client.post(f"/admin/speakers/{twin['id']}/talks", json=talk, headers=admin)).status_code == 409


def test_extract_links():
    from app.schemas.speaker import extract_links

    text = "GitHub : https://github.com/awa.\nwww.awa.dev\nmail awa.kone@exemple.ci\n@awa javascript:alert(1)"
    assert [(link.label, link.url) for link in extract_links(text)] == [
        ("GitHub", "https://github.com/awa"), ("awa.dev", "https://www.awa.dev"),
    ]
    assert extract_links(None) == []
