"""
NAAC autopilot: binary accreditation and maturity readiness, the AQAR register and generator, and the cross-check of
figures filed on AISHE / NIRF / AICTE (One Nation One Data).

  who   the accreditation workspace's people see everything; admins, the Principal and the IQAC Coordinator change the
        AQAR register and record portal filings
"""
import io
from datetime import date
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.accreditation import workspace as W
from backend.app.core.security import get_current_user
from backend.app.db.session import get_db
from backend.app.naac import aqar as Q
from backend.app.naac import binary as B
from backend.app.naac import consistency as X

router = APIRouter()
YEAR = r"^\d{4}-\d{2}$"


def _need(db: Session, current: dict, what: str = "view") -> dict:
    a = W.access(db, current)
    if not a["view" if what == "view" else "edit_all"]:
        raise HTTPException(status_code=403, detail="Only the IQAC, the Principal, admins and the accreditation team"
                            if what == "view" else "Only the IQAC Coordinator, the Principal and admins")
    return a


@router.get("/access", summary="What I can do in the NAAC autopilot")
def access(db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    a = W.access(db, current)
    return {"view": a["view"], "manage": a["edit_all"]}


@router.get("/binary", summary="Binary accreditation checklist and an indicative maturity level (MBGL)")
def binary(db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    _need(db, current)
    return B.maturity(db)


# ── AQAR ─────────────────────────────────────────────────────────────────────────
@router.get("/aqar", summary="The AQAR register: each year of the cycle, its status, due date and completeness")
def aqar_register(db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    _need(db, current)
    return {"years": Q.register(db)}


def _compile(db: Session, year: str) -> dict:
    import re
    if not re.match(YEAR, year):
        raise HTTPException(status_code=422, detail="Give the academic year as 2025-26")
    try:
        return Q.compile_aqar(db, year)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.get("/aqar/{year}", summary="One year's AQAR compiled from CampusSphere: Part A, Part B, gaps")
def aqar_year(year: str, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    _need(db, current)
    return _compile(db, year)


@router.get("/aqar/{year}/document", summary="The AQAR as an editable Word document")
def aqar_document(year: str, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    _need(db, current)
    data = Q.render_docx(_compile(db, year))
    return StreamingResponse(io.BytesIO(data), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                             headers={"Content-Disposition": f'attachment; filename="AQAR-{year}.docx"'})


class AqarStatusIn(BaseModel):
    status: Literal["draft", "approved", "submitted", "published"]
    approved_on: Optional[date] = None
    submitted_on: Optional[date] = None
    published_url: Optional[str] = Field(None, max_length=500)
    notes: Optional[str] = Field(None, max_length=2000)


@router.put("/aqar/{year}/status", summary="Move a year's AQAR along: draft, approved, submitted, published")
def aqar_status(year: str, body: AqarStatusIn, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    _need(db, current, "manage")
    if year not in Q.cycle_years(db):
        raise HTTPException(status_code=422, detail="Not a completed year of the current NAAC cycle")
    try:
        return Q.set_status(db, year, body.status, current["sub"], body.approved_on, body.submitted_on, body.published_url, body.notes)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


# ── National portals ─────────────────────────────────────────────────────────────
@router.get("/filings", summary="Figures filed on AISHE / NIRF / AICTE against CampusSphere's, year by year")
def filings(db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    _need(db, current)
    return X.compare(db, Q.cycle_years(db))


class FilingRow(BaseModel):
    field: str = Field(..., max_length=40)
    value: Optional[float] = Field(None, ge=0, le=1e9)          # None removes the figure


class FilingsIn(BaseModel):
    portal: Literal["aishe", "nirf", "aicte"]
    year: str = Field(..., pattern=YEAR)
    source: Optional[str] = Field(None, max_length=300)
    rows: List[FilingRow] = Field(..., max_length=40)


@router.put("/filings", summary="Record the figures of a portal's filed return for a year")
def save_filings(body: FilingsIn, db: Session = Depends(get_db), current: dict = Depends(get_current_user)):
    _need(db, current, "manage")
    for r in body.rows:
        if r.field not in X.FIELDS:
            raise HTTPException(status_code=422, detail=f"Unknown figure '{r.field}'")
        if body.portal not in X.FIELDS[r.field][2]:
            raise HTTPException(status_code=422, detail=f"{X.PORTALS[body.portal]} does not carry '{X.FIELDS[r.field][0]}'")
    for r in body.rows:
        X.upsert(db, body.portal, body.year, r.field, r.value, body.source, current["sub"])
    db.commit()
    return {"message": f"{X.PORTALS[body.portal]} {body.year}: {len(body.rows)} figures saved"}
