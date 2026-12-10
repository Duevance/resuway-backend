from pydantic import BaseModel, ConfigDict

def camel(s: str) -> str:
    head, *tail = s.split('_'); return head + ''.join(x.title() for x in tail)
class APIModel(BaseModel):
    model_config = ConfigDict(alias_generator=camel, populate_by_name=True, from_attributes=True, extra='allow')
class ResourceInput(APIModel):
    title: str | None = None
    description: str | None = None
    data: dict = {}
class ResourceOutput(APIModel):
    id: str
    created_at: str | None = None
    updated_at: str | None = None
    title: str | None = None
    description: str | None = None
    data: dict = {}
class Page(APIModel):
    items: list[dict]
    page: int
    page_size: int
    total: int
