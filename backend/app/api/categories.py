from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import Conn
from app.services import active_rules

router = APIRouter(prefix="/api/categories", tags=["categories"])


class CategoryOut(BaseModel):
    key: str
    label: str
    kind: str  # income | expense | transfer | investment
    exclude_from_spend: bool


@router.get("", response_model=list[CategoryOut])
def list_categories(conn: Conn) -> list[CategoryOut]:
    """The categories in use: the active ruleset's."""
    return [CategoryOut(key=c.key, label=c.label, kind=c.kind, exclude_from_spend=c.exclude_from_spend)
            for c in active_rules.categories(conn).items]
