from datetime import datetime
from enum import Enum
from pydantic import BaseModel, Field

class SubmissionStatus(str, Enum):
    submitted = "soumis"
    in_review = "en_revue"
    accepted = "accepté"
    rejected = "refusé"


class SubmissionFormat(str, Enum):
    talk = "talk"
    workshop = "atelier"


class CFPSubmissionCreate(BaseModel):
    title: str = Field(..., max_length=255)
    description: str = Field(..., max_length=5000)
    topic: str = Field(..., max_length=120)
    level: str = Field(..., max_length=80)
    format: SubmissionFormat


class CFPTopicUpdate(BaseModel):
    topic: str = Field(..., max_length=120, description="Slug d'une thématique de GET /topics.")


class CFPSubmissionUpdate(BaseModel):
    title: str | None = Field(None, max_length=255)
    description: str | None = Field(None, max_length=5000)
    topic: str | None = Field(None, max_length=120)
    level: str | None = Field(None, max_length=80)
    format: SubmissionFormat | None = None


class CFPSubmissionRead(BaseModel):
    id: int
    speaker_id: int
    title: str
    description: str
    topic: str
    level: str
    format: SubmissionFormat
    status: SubmissionStatus
    created_at: datetime

    model_config = {"from_attributes": True}


class SpeakerBrief(BaseModel):
    id: int
    full_name: str | None
    email: str

    model_config = {"from_attributes": True}


class CFPSubmissionDetail(CFPSubmissionRead):
    """Vue des reviewers : ajoute le speaker et la note interne (vides pour le speaker lui-même)."""

    speaker: SpeakerBrief | None = None
    review_comment: str | None = None
    decision_emailed_status: str | None = None
    decision_emailed_at: datetime | None = None


class CFPSubmissionStatusUpdate(BaseModel):
    status: SubmissionStatus | None = None
    review_comment: str | None = Field(None, max_length=5000)




