"""Usage report (Profile → Usage)."""
from typing import Any

from fastapi import APIRouter, Depends
from sqlmodel import Session

from app.db import get_session
from app.usage import report

router = APIRouter(prefix="/usage", tags=["usage"])


@router.get("")
def get_usage(db: Session = Depends(get_session)) -> dict[str, Any]:
    return report(db)
