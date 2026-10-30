"""Create a house: GET /new shows the form, POST /houses validates and saves."""

import math

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import DEFAULT_RULE, RULES, House, Participant, Room
from app.templating import render

router = APIRouter()

BLANK_ROWS = 3


def _clean_names(raw: list[str]) -> list[str]:
    return [s.strip() for s in raw if s and s.strip()]


def _duplicates(names: list[str]) -> list[str]:
    seen, dupes = set(), []
    for n in names:
        key = n.casefold()
        if key in seen and n not in dupes:
            dupes.append(n)
        seen.add(key)
    return dupes


def _form_context(name="", total_rent="", rooms=None, people=None, rule=DEFAULT_RULE):
    rooms = list(rooms or [])
    people = list(people or [])
    rooms += [""] * max(0, BLANK_ROWS - len(rooms))
    people += [""] * max(0, BLANK_ROWS - len(people))
    return {"name": name, "total_rent": total_rent, "rooms": rooms,
            "people": people, "rule": rule}


@router.get("/new", name="new_house")
def new_house(request: Request):
    return render(request, "new_house.html", form=_form_context())


@router.post("/houses", name="create_house")
def create_house(
    request: Request,
    name: str = Form(""),
    total_rent: str = Form(""),
    rooms: list[str] = Form([]),
    people: list[str] = Form([]),
    rule: str = Form(DEFAULT_RULE),
    db: Session = Depends(get_db),
):
    name = name.strip()
    room_names = _clean_names(rooms)
    people_names = _clean_names(people)
    form = _form_context(name, total_rent, room_names, people_names, rule)

    def reject(message: str):
        return render(request, "new_house.html", status_code=400,
                      form=form, error=message)

    if not name:
        return reject("Give the house a name.")
    try:
        rent = float(total_rent.replace(",", "").replace("$", "").strip())
    except ValueError:
        return reject("Total rent must be a number.")
    if not math.isfinite(rent) or rent <= 0:
        return reject("Total rent must be a positive number.")
    if rule not in RULES:
        return reject("Pick one of the two pricing rules.")
    if not room_names:
        return reject("Add at least one room.")
    if not people_names:
        return reject("Add at least one roommate.")
    if d := _duplicates(room_names):
        return reject(f"Room names must be unique (duplicate: {d[0]}).")
    if d := _duplicates(people_names):
        return reject(f"Roommate names must be unique (duplicate: {d[0]}).")
    if len(room_names) < len(people_names):
        return reject(
            f"This house has {len(people_names)} roommates but only "
            f"{len(room_names)} rooms. Room-sharing is not supported yet: "
            "every roommate needs a room of their own, so add a room or "
            "remove a roommate."
        )

    house = House(name=name, total_rent=rent, rule=rule)
    house.rooms = [Room(name=r, position=i) for i, r in enumerate(room_names)]
    house.participants = [
        Participant(name=p, position=i) for i, p in enumerate(people_names)
    ]
    db.add(house)
    db.commit()
    return RedirectResponse(
        request.url_for("admin_page", admin_token=house.admin_token), status_code=303
    )
