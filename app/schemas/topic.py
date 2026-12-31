from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

TopicName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class TopicWrite(BaseModel):
    name: TopicName
    name_en: TopicName | None = Field(None, description="Nom en anglais, pour la version anglaise du site.")


class TopicRead(BaseModel):
    id: int
    slug: str = Field(..., description="Valeur à envoyer dans `topic`.")
    name: str
    name_en: str | None

    model_config = {"from_attributes": True}
