from datetime import datetime

from pydantic import BaseModel, Field


class EmailTemplateContent(BaseModel):
    subject: str = Field(..., min_length=1, max_length=255)
    body: str = Field(..., min_length=1, max_length=20000)


class EmailTemplateRead(EmailTemplateContent):
    key: str
    label: str
    variables: dict[str, str]
    is_default: bool


class EmailPreview(BaseModel):
    subject: str
    html: str


class EmailSent(BaseModel):
    recipient: str
    sent_at: datetime
