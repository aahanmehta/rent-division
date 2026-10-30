"""Token → row lookups shared by the routers. Unknown tokens are a 404."""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import House, Participant


def house_by_admin_token(db: Session, token: str) -> House:
    house = db.scalar(select(House).where(House.admin_token == token))
    if house is None:
        raise HTTPException(404, "No house matches that link.")
    return house


def participant_by_token(db: Session, token: str) -> Participant:
    p = db.scalar(select(Participant).where(Participant.token == token))
    if p is None:
        raise HTTPException(404, "No roommate link matches that address.")
    return p
