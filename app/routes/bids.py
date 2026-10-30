"""Participant bid page: the form, the confirmation, and the personal result."""

import math

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Bid, Participant, utcnow
from app.routes.lookup import participant_by_token
from app.templating import money, render
from rent_division import TOL

router = APIRouter()


def _bid_form(request: Request, p: Participant, values: dict[int, str],
              status_code: int = 200, error: str | None = None):
    house = p.house
    return render(
        request, "bid_form.html", status_code=status_code,
        house=house, participant=p, error=error,
        rows=[(room, values.get(room.id, "")) for room in house.rooms],
    )


def _personal_result(request: Request, p: Participant):
    house = p.house
    result = house.result_for(house.rule) or (house.results[0] if house.results else None)
    payload = result.payload if result else None
    room = rent = None
    if payload:
        room = payload["assignment"].get(p.name)
        rent = payload["prices"].get(room) if room is not None else None
    return render(
        request, "bid_result.html", house=house, participant=p,
        room=room, rent=rent, rule=result.rule if result else None,
        results_url=str(request.url_for("results_page", admin_token=house.admin_token)),
    )


@router.get("/b/{token}", name="bid_page")
def bid_page(request: Request, token: str, edit: bool = False,
             db: Session = Depends(get_db)):
    p = participant_by_token(db, token)
    house = p.house
    if house.is_solved:
        return _personal_result(request, p)
    existing = p.bid_by_room()
    if p.submitted_at is not None and not edit:
        return render(
            request, "bid_confirm.html", house=house, participant=p,
            rows=[(room, existing.get(room.id)) for room in house.rooms],
        )
    prefill = {rid: _plain(v) for rid, v in existing.items()}
    return _bid_form(request, p, prefill)


def _plain(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:.2f}"


@router.post("/b/{token}", name="submit_bids")
def submit_bids(
    request: Request,
    token: str,
    room_ids: list[str] = Form([]),
    values: list[str] = Form([]),
    db: Session = Depends(get_db),
):
    p = participant_by_token(db, token)
    house = p.house
    raw = dict(zip(room_ids, values))
    echo = {}
    for rid in room_ids:
        try:
            echo[int(rid)] = raw[rid]
        except ValueError:
            pass

    def reject(message: str):
        return _bid_form(request, p, echo, status_code=400, error=message)

    if house.is_solved:
        return reject("Values are locked: the split has already been computed.")

    expected = {room.id for room in house.rooms}
    if len(room_ids) != len(values) or set(echo) != expected or len(echo) != len(room_ids):
        return reject("Please enter a value for every room.")

    parsed: dict[int, float] = {}
    for rid, text in echo.items():
        try:
            v = float(str(text).replace(",", "").replace("$", "").strip())
        except ValueError:
            return reject("Every value has to be a number.")
        if not math.isfinite(v) or v < 0:
            return reject("Values must be zero or more.")
        parsed[rid] = v

    # Same rule as rent_division.validate_bids, applied to this one row.
    total = sum(parsed.values())
    floor = house.floor
    if total < floor - TOL:
        return reject(
            f"Your values add up to {money(total)}, which is below the minimum "
            f"of {money(floor)} for this house."
        )

    # Replace the whole submission in one transaction.
    p.bids.clear()
    db.flush()
    for room in house.rooms:
        db.add(Bid(participant_id=p.id, room_id=room.id, value=parsed[room.id]))
    p.submitted_at = utcnow()
    db.commit()
    return RedirectResponse(request.url_for("bid_page", token=p.token), status_code=303)
