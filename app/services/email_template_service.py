"""Courriers types modifiables par l'admin : textes par défaut, variables et mise en forme."""
import html
import re
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.email_template import EmailTemplate

ACCEPTED, REJECTED, SPEAKER_INFO = "cfp_accepted", "cfp_rejected", "speaker_info"


@dataclass(frozen=True)
class TemplateSpec:
    label: str
    variables: dict[str, str]
    subject: str
    body: str


_NAME = {"nom": "Nom du speaker"}
_TITLE = {"titre": "Titre de la proposition"}
_LINK = {"lien": "Lien personnel du speaker (photo, présentation, billet)"}

SPECS: dict[str, TemplateSpec] = {
    ACCEPTED: TemplateSpec(
        label="Proposition acceptée",
        variables={**_NAME, **_TITLE, **_LINK},
        subject="Votre proposition est acceptée à PyCon Côte d'Ivoire 2027",
        body=(
            "Bonjour {nom},\n\n"
            "Félicitations ! Votre proposition **« {titre} »** est acceptée.\n\n"
            "Pour préparer le programme, merci de compléter votre espace speaker avec votre photo, "
            "votre biographie et votre présentation :\n\n"
            "{lien}\n\n"
            "Ce lien est personnel : ne le partagez pas.\n\n"
            "À très bientôt,\n"
            "L'équipe PyCon Côte d'Ivoire"
        ),
    ),
    REJECTED: TemplateSpec(
        label="Proposition non acceptée",
        variables={**_NAME, **_TITLE},
        subject="Votre proposition pour PyCon Côte d'Ivoire 2027",
        body=(
            "Bonjour {nom},\n\n"
            "Merci d'avoir proposé **« {titre} »**.\n\n"
            "Nous avons reçu de nombreuses propositions et nous ne pouvons malheureusement pas retenir "
            "la vôtre pour cette édition.\n\n"
            "Nous espérons vous voir à l'événement et recevoir vos propositions pour la prochaine édition.\n\n"
            "Cordialement,\n"
            "L'équipe PyCon Côte d'Ivoire"
        ),
    ),
    SPEAKER_INFO: TemplateSpec(
        label="Information aux speakers",
        variables={**_NAME, **_LINK},
        subject="PyCon Côte d'Ivoire 2027 : votre espace speaker",
        body=(
            "Bonjour {nom},\n\n"
            "Vous intervenez à PyCon Côte d'Ivoire 2027, merci !\n\n"
            "Merci d'ajouter votre photo, votre biographie et votre présentation dans votre espace speaker :\n\n"
            "{lien}\n\n"
            "Ce lien est personnel : ne le partagez pas.\n\n"
            "À très bientôt,\n"
            "L'équipe PyCon Côte d'Ivoire"
        ),
    ),
}

SAMPLE_VALUES = {
    "nom": "Awa Koné",
    "titre": "Découvrir FastAPI",
    "lien": "https://exemple.pycon.ci/espace-speaker/lien-personnel",
}

_VARIABLE = re.compile(r"\{([^{}\n]*)\}")
_URL = re.compile(r"https?://[^\s<>\"]+")


def unknown_variables(key: str, *texts: str) -> list[str]:
    allowed = SPECS[key].variables
    found = {name for text in texts for name in _VARIABLE.findall(text)}
    return sorted(found - set(allowed))


async def load_template(key: str, db: AsyncSession) -> tuple[str, str]:
    """Sujet et texte enregistrés par l'admin, sinon ceux par défaut."""
    saved = await db.get(EmailTemplate, key)
    return (saved.subject, saved.body) if saved else (SPECS[key].subject, SPECS[key].body)


def _fill(text: str, values: dict[str, str]) -> str:
    # En une passe : une valeur qui contient elle-même des accolades n'est pas réinterprétée.
    return _VARIABLE.sub(lambda match: values.get(match.group(1), match.group(0)), text)


def _inline(text: str) -> str:
    """Échappe le HTML, puis applique **gras** et rend les adresses cliquables."""
    def style(part: str) -> str:
        return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(part))

    result, position = [], 0
    for match in _URL.finditer(text):
        url = match.group(0).rstrip(".,;:!?)*")
        result.append(style(text[position:match.start()]))
        safe = html.escape(url, quote=True)
        result.append(f'<a href="{safe}" style="color:#11312c;word-break:break-all">{safe}</a>')
        position = match.start() + len(url)
    result.append(style(text[position:]))
    return "".join(result)


def _to_html(body: str) -> str:
    blocks = []
    for block in re.split(r"\n\s*\n", body.strip()):
        lines = [line.rstrip() for line in block.split("\n")]
        if all(line.startswith("- ") for line in lines):
            items = "".join(f"<li>{_inline(line[2:])}</li>" for line in lines)
            blocks.append(f'<ul style="margin:0 0 16px;padding-left:20px">{items}</ul>')
        elif len(lines) == 1 and lines[0].startswith("# "):
            blocks.append(f'<h2 style="margin:0 0 16px;font-size:20px">{_inline(lines[0][2:])}</h2>')
        else:
            blocks.append(f'<p style="margin:0 0 16px">{"<br>".join(_inline(line) for line in lines)}</p>')
    event = html.escape(get_settings().event_name)
    return (
        '<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"></head>'
        '<body style="margin:0;padding:24px 12px;background:#f4f4f5;font-family:Arial,Helvetica,sans-serif">'
        '<div style="max-width:600px;margin:0 auto;background:#fff;border-radius:8px;overflow:hidden">'
        f'<div style="background:#11312c;color:#ffbc55;padding:20px 28px;font-size:18px;font-weight:bold">{event}</div>'
        f'<div style="padding:28px;color:#1f2937;font-size:15px;line-height:1.6">{"".join(blocks)}</div>'
        "</div></body></html>"
    )


def _to_text(body: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", body)
    return re.sub(r"(?m)^# ", "", text)


def render(subject: str, body: str, values: dict[str, str]) -> tuple[str, str, str]:
    """Renvoie (sujet, texte brut, HTML)."""
    body = body.replace("\r\n", "\n")
    # Un retour à la ligne est interdit dans un sujet.
    filled_subject = " ".join(_fill(subject, values).split())
    filled_body = _fill(body, values)
    return filled_subject, _to_text(filled_body), _to_html(filled_body)
