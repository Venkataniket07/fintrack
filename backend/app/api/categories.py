from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.deps import Conn
from app.categorize import CategoryFileError, categories_problem
from app.services import active_rules, rules_mode
from app.services.categories import CategoriesError, reload_categories

router = APIRouter(prefix="/api/categories", tags=["categories"])


class CategoryOut(BaseModel):
    key: str
    label: str
    kind: str  # income | expense | transfer | investment
    exclude_from_spend: bool


class ProblemOut(BaseModel):
    file: str
    line: int | None
    detail: str
    text: str  # "categories.yaml has a problem on line 42: ..."


class ProblemStatus(BaseModel):
    problem: ProblemOut | None


class ReloadOut(BaseModel):
    categories: int
    rows: int  # rows looked at
    changed: int  # rows whose channel or category changed
    manual: int  # rows categorised by hand, kept as they were
    unknown_key: int  # of those, rows whose category is no longer in the file: kept, but in no total


@router.get("", response_model=list[CategoryOut])
def list_categories(conn: Conn) -> list[CategoryOut]:
    """The categories in use: the active ruleset's in `db` mode, categories.yaml's otherwise."""
    return [CategoryOut(key=c.key, label=c.label, kind=c.kind, exclude_from_spend=c.exclude_from_spend)
            for c in active_rules.categories(conn).items]


@router.get("/problem", response_model=ProblemStatus)
def problem(conn: Conn) -> ProblemStatus:
    """Why categories.yaml was set aside at startup (its rules are not running), or null. In `db` mode the file is not
    read, so there is nothing to report."""
    if rules_mode.mode(conn) == "db":
        return ProblemStatus(problem=None)
    p = categories_problem()
    return ProblemStatus(problem=None if p is None else ProblemOut(file=p.source, line=p.line, detail=p.detail, text=p.text()))


@router.post("/reload", response_model=ReloadOut)
def reload(conn: Conn) -> ReloadOut:
    """Re-read categories.yaml and re-categorise every row not categorised by hand. 409 `use_rules_page` in `db` mode."""
    try:
        cats, res = reload_categories(conn)
    except CategoriesError as e:
        raise HTTPException(status_code=409, detail={"code": e.code, "message": str(e)}) from e
    except CategoryFileError as e:
        raise HTTPException(status_code=400, detail=f"{e}. The previous categories are still in use.") from e
    return ReloadOut(categories=len(cats.items), rows=res.rows, changed=res.changed, manual=res.manual,
                     unknown_key=res.unknown_key)
