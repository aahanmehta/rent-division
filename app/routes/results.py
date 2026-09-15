"""Shareable results page. Shows rents and rooms, never bids."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import RULES
from app.routes.lookup import house_by_admin_token
from app.templating import render

router = APIRouter()


@router.get("/r/{admin_token}", name="results_page")
def results_page(request: Request, admin_token: str, db: Session = Depends(get_db)):
    house = house_by_admin_token(db, admin_token)
    results = {r.rule: r.payload for r in house.results} if house.is_solved else {}

    # House rule first, then the other rule if it has been computed.
    order = [house.rule] + [r for r in RULES if r != house.rule]
    shown = [r for r in order if r in results]
    same_assignment = (
        len(shown) == 2 and results[shown[0]]["assignment"] == results[shown[1]]["assignment"]
    )
    return render(
        request, "results.html",
        house=house, results=results, shown=shown, same_assignment=same_assignment,
        computed_at={r.rule: r.computed_at for r in house.results},
    )
