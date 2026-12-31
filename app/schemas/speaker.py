import re
from datetime import datetime
from typing import Annotated, Optional

from pydantic import AfterValidator, BaseModel, EmailStr, Field, computed_field

from app.schemas.cfp import SubmissionFormat


def _check_url(value: str | None) -> str | None:
    value = (value or "").strip()
    if value and not value.lower().startswith(("https://", "http://")):
        raise ValueError("Le lien doit commencer par https://")
    return value or None


WebUrl = Annotated[Optional[str], Field(max_length=500), AfterValidator(_check_url)]


# Une adresse web dans un texte libre, avec ou sans https://, mais pas le domaine d'un email.
_LINK = re.compile(r"(?<![\w@.:/-])(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?![\w@])(?:[/?#][^\s<>\"]*)?", re.IGNORECASE)
_NETWORKS = {
    "linkedin.com": "LinkedIn", "github.com": "GitHub", "gitlab.com": "GitLab", "x.com": "X", "twitter.com": "X",
    "facebook.com": "Facebook", "instagram.com": "Instagram", "youtube.com": "YouTube", "tiktok.com": "TikTok",
    "medium.com": "Medium", "dev.to": "DEV",
}


class SocialLink(BaseModel):
    label: str
    url: str


def extract_links(text: str | None) -> list[SocialLink]:
    links = []
    for match in _LINK.finditer(text or ""):
        url = match.group(0).rstrip(".,;:!?)")
        if not url.lower().startswith(("https://", "http://")):
            url = f"https://{url}"
        host = re.split(r"[/?#]", url.split("://", 1)[1].lower(), maxsplit=1)[0]
        label = next((name for domain, name in _NETWORKS.items() if host == domain or host.endswith(f".{domain}")), None)
        links.append(SocialLink(label=label or host.removeprefix("www."), url=url))
    return links


class Talk(BaseModel):
    """Sujet d'un speaker : session du programme, ou proposition acceptée pas encore programmée."""

    title: str
    description: Optional[str]
    topic: Optional[str]
    level: Optional[str]
    format: Optional[SubmissionFormat] = None
    start_at: Optional[datetime] = None
    end_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class TalkCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: str = Field(..., min_length=1, max_length=5000)
    topic: str = Field(..., max_length=120, description="Slug d'une thématique de GET /topics.")
    level: str = Field(..., min_length=1, max_length=80)
    format: SubmissionFormat


class SpeakerBase(BaseModel):
    name: str
    bio: Optional[str] = None
    photo_url: Optional[str] = None
    social_links: Optional[str] = None


class SpeakerCreate(SpeakerBase):
    name: str = Field(..., min_length=1, max_length=255)
    user_id: Optional[int] = None
    email: Optional[EmailStr] = None
    is_published: bool = True


class SpeakerUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    bio: Optional[str] = None
    photo_url: Optional[str] = None
    social_links: Optional[str] = None
    user_id: Optional[int] = None
    email: Optional[EmailStr] = None
    is_published: Optional[bool] = None


class Speaker(SpeakerBase):
    """Vue publique : sans email ni présentation."""

    id: int
    user_id: Optional[int] = None

    class Config:
        from_attributes = True


class SpeakerPublic(Speaker):
    """Tout ce qu'il faut pour la page de présentation d'un speaker."""

    talks: list[Talk] = []

    @computed_field(description="Adresses trouvées dans social_links, prêtes à afficher.")
    @property
    def links(self) -> list[SocialLink]:
        return extract_links(self.social_links)


class AdminSpeakerRead(Speaker):
    talks: list[Talk] = []
    email: Optional[str]
    is_published: bool
    presentation_name: Optional[str]
    presentation_url: Optional[str]
    info_emailed_at: Optional[datetime]
    link: str = Field(..., description="Lien personnel vers l'espace speaker.")


class SpeakerProfile(BaseModel):
    """Ce que le speaker voit et modifie dans son espace."""

    id: int
    name: str
    email: Optional[str]
    bio: Optional[str]
    social_links: Optional[str]
    photo_url: Optional[str]
    presentation_name: Optional[str]
    presentation_url: Optional[str]

    model_config = {"from_attributes": True}


class SpeakerProfileUpdate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    bio: Optional[str] = Field(None, max_length=5000)
    social_links: Optional[str] = Field(None, max_length=2000)
    presentation_url: WebUrl = None
