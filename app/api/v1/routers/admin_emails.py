"""Courriers types : modification, aperçu et envoi.

Un appel envoie un seul email et attend le résultat : l'interface admin enchaîne les appels,
affiche les échecs, et un envoi interrompu peut être relancé sans doublon.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.v1.deps import require_role
from app.db.session import get_db
from app.models.cfp_submission import CFPSubmission, SubmissionStatus
from app.models.email_template import EmailTemplate
from app.models.speaker import Speaker
from app.models.user import User, UserRole
from app.schemas.email_template import EmailPreview, EmailSent, EmailTemplateContent, EmailTemplateRead
from app.services import email_template_service as templates
from app.services.speaker_service import ensure_access_token, ensure_speaker_for_user, speaker_link
from app.tasks import email_tasks

router = APIRouter(prefix="/admin", tags=["Admin - Courriers"])

DECISION_TEMPLATES = {
    SubmissionStatus.accepted: templates.ACCEPTED,
    SubmissionStatus.rejected: templates.REJECTED,
}


def _check_key(key: str) -> str:
    if key not in templates.SPECS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Courrier inconnu")
    return key


def _check_variables(key: str, content: EmailTemplateContent) -> None:
    unknown = templates.unknown_variables(key, content.subject, content.body)
    if unknown:
        allowed = ", ".join(f"{{{name}}}" for name in templates.SPECS[key].variables)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Variable inconnue : {{{unknown[0]}}}. Variables possibles : {allowed}",
        )


async def _read(key: str, db: AsyncSession) -> EmailTemplateRead:
    spec = templates.SPECS[key]
    subject, body = await templates.load_template(key, db)
    return EmailTemplateRead(
        key=key,
        label=spec.label,
        variables=spec.variables,
        subject=subject,
        body=body,
        is_default=(subject, body) == (spec.subject, spec.body),
    )


async def _send(recipient: str, subject: str, body: str, values: dict[str, str]) -> datetime:
    rendered_subject, text, html = templates.render(subject, body, values)
    try:
        await run_in_threadpool(email_tasks.send_email_now, recipient, rendered_subject, text, html)
    except email_tasks.EmailSendError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    return datetime.now(timezone.utc)


@router.get("/email-templates", response_model=list[EmailTemplateRead], summary="Lister les courriers types")
async def list_templates(db: AsyncSession = Depends(get_db), _user=Depends(require_role(UserRole.admin))):
    return [await _read(key, db) for key in templates.SPECS]


@router.put("/email-templates/{key}", response_model=EmailTemplateRead, summary="Modifier un courrier type")
async def update_template(
    key: str,
    content: EmailTemplateContent,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_role(UserRole.admin)),
):
    _check_key(key)
    _check_variables(key, content)
    template = await db.get(EmailTemplate, key)
    if not template:
        template = EmailTemplate(key=key)
        db.add(template)
    template.subject, template.body = content.subject.strip(), content.body
    await db.commit()
    return await _read(key, db)


@router.delete("/email-templates/{key}", response_model=EmailTemplateRead, summary="Revenir au texte par défaut")
async def reset_template(
    key: str, db: AsyncSession = Depends(get_db), _user=Depends(require_role(UserRole.admin))
):
    template = await db.get(EmailTemplate, _check_key(key))
    if template:
        await db.delete(template)
        await db.commit()
    return await _read(key, db)


@router.post(
    "/email-templates/{key}/preview", response_model=EmailPreview, summary="Aperçu avec des valeurs d'exemple"
)
async def preview_template(key: str, content: EmailTemplateContent, _user=Depends(require_role(UserRole.admin))):
    _check_key(key)
    _check_variables(key, content)
    subject, _text, html = templates.render(content.subject, content.body, templates.SAMPLE_VALUES)
    return EmailPreview(subject=subject, html=html)


@router.post(
    "/email-templates/{key}/test", response_model=EmailSent, summary="S'envoyer le courrier avec des valeurs d'exemple"
)
async def send_test(key: str, content: EmailTemplateContent, user: User = Depends(require_role(UserRole.admin))):
    _check_key(key)
    _check_variables(key, content)
    sent_at = await _send(user.email, f"[TEST] {content.subject}", content.body, templates.SAMPLE_VALUES)
    return EmailSent(recipient=user.email, sent_at=sent_at)


@router.post(
    "/cfp/{submission_id}/send-decision",
    response_model=EmailSent,
    summary="Envoyer au speaker le courrier d'acceptation ou de refus",
    description=(
        "Le courrier dépend du statut de la proposition. Une acceptation crée aussi le profil du speaker "
        "(masqué du site) et son lien personnel. 409 si cette décision a déjà été envoyée, sauf avec force=true."
    ),
)
async def send_decision(
    submission_id: int,
    force: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_role(UserRole.admin)),
):
    # Verrou : un double clic n'envoie pas deux emails.
    submission = (
        await db.execute(select(CFPSubmission).where(CFPSubmission.id == submission_id).with_for_update())
    ).scalar_one_or_none()
    if not submission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Soumission introuvable")
    key = DECISION_TEMPLATES.get(submission.status)
    if not key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Acceptez ou refusez d'abord cette proposition"
        )
    if submission.decision_emailed_status == submission.status.value and not force:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ce courrier a déjà été envoyé")

    user = await db.get(User, submission.speaker_id)
    values = {"nom": user.full_name or "", "titre": submission.title}
    if key == templates.ACCEPTED:
        speaker = await ensure_speaker_for_user(user, db)
        values = {**values, "nom": speaker.name, "lien": speaker_link(speaker)}
    subject, body = await templates.load_template(key, db)
    sent_at = await _send(user.email, subject, body, values)

    submission.decision_emailed_status = submission.status.value
    submission.decision_emailed_at = sent_at
    await db.commit()
    return EmailSent(recipient=user.email, sent_at=sent_at)


@router.post(
    "/speakers/{speaker_id}/send-info",
    response_model=EmailSent,
    summary="Envoyer au speaker le courrier d'information et son lien personnel",
    description="409 si ce courrier lui a déjà été envoyé, sauf avec force=true.",
)
async def send_speaker_info(
    speaker_id: int,
    force: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_role(UserRole.admin)),
):
    speaker = (
        await db.execute(select(Speaker).where(Speaker.id == speaker_id).with_for_update())
    ).scalar_one_or_none()
    if not speaker:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Speaker non trouvé")
    if not speaker.email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Ce speaker n'a pas d'adresse email")
    if speaker.info_emailed_at and not force:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ce courrier a déjà été envoyé")

    ensure_access_token(speaker)
    subject, body = await templates.load_template(templates.SPEAKER_INFO, db)
    speaker.info_emailed_at = await _send(
        speaker.email, subject, body, {"nom": speaker.name, "lien": speaker_link(speaker)}
    )
    await db.commit()
    return EmailSent(recipient=speaker.email, sent_at=speaker.info_emailed_at)
