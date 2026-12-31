from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class RepositoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    owner: str
    name: str
    html_url: str
    language: str | None = None
    description: str = ""


class IssueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    number: int
    title: str
    body: str
    html_url: str
    state: str
    labels: list[str]
    assignee: str | None
    comments: int
    repository_id: int
    created_at: datetime | None
    updated_at: datetime | None
    repository: RepositoryOut | None = None


class SearchResponse(BaseModel):
    items: list[IssueOut]
    total: int
    limit: int
    offset: int


class SkillsUpdate(BaseModel):
    skills: list[str] = Field(max_length=40)


class TrackedPRIn(BaseModel):
    url: HttpUrl


class InteractionIn(BaseModel):
    issue_id: int
    type: str = Field(pattern="^(view|save|dismiss|like|dislike)$")
    position: int | None = Field(default=None, ge=0)
    ranker_version: str = "baseline-v1"
