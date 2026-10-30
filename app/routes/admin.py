"""Admin page: participant links, compute, preferred rule, reopen."""

import json

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import RULES, STATUS_OPEN, STATUS_SOLVED, House, Result, utcnow
from app.routes.lookup import house_by_admin_token
from app.solver_service import SolverError, compute
from app.templating import RULE_LABELS, render

router = APIRouter()

SLOW_LEXISLACK_ABOVE = 8  # people; lexislack is O(m^4) small LPs


def _admin(request: Request, house: House, status_code: int = 200,
           error: str | None = None, notice: str | None = None):
    links = {
        p.id: str(request.url_for("bid_page", token=p.token)) for p in house.participants
    }
    computed = {r.rule for r in house.results}
    return render(
        request, "admin.html", status_code=status_code,
        house=house, links=links, computed=computed, error=error, notice=notice,
        missing=[r for r in RULES if r not in computed],
        results_url=str(request.url_for("results_page", admin_token=house.admin_token)),
        slow_note=house.m > SLOW_LEXISLACK_ABOVE,
    )


def _store(db: Session, house: House, rule: str, payload: dict) -> None:
    result = house.result_for(rule)
    if result is None:
        result = Result(house_id=house.id, rule=rule)
        house.results.append(result)
    result.payload_json = json.dumps(payload)
    result.computed_at = utcnow()


@router.get("/h/{admin_token}", name="admin_page")
def admin_page(request: Request, admin_token: str, db: Session = Depends(get_db)):
    return _admin(request, house_by_admin_token(db, admin_token))


@router.post("/h/{admin_token}/solve", name="solve_house")
def solve_house(
    request: Request,
    admin_token: str,
    rule: str = Form(""),
    db: Session = Depends(get_db),
):
    house = house_by_admin_token(db, admin_token)
    if rule and rule not in RULES:
        return _admin(request, house, 400, "Unknown pricing rule.")
    if not house.all_submitted:
        missing = [p.name for p in house.participants if p.submitted_at is None]
        return _admin(
            request, house, 400,
            "Every roommate has to submit their values before you can compute. "
            f"Still waiting on: {', '.join(missing)}.",
        )

    # No rule named means both, so the results page can toggle between them
    # without recomputing. A named rule recomputes just that one.
    wanted = [rule] if rule else list(RULES)
    done, failed = [], []
    for r in wanted:
        try:
            _store(db, house, r, compute(house, r))
            done.append(r)
        except SolverError as exc:
            failed.append(f"{RULE_LABELS[r]}: {exc}")
        except Exception as exc:  # any other solver-side failure is not a 500
            failed.append(f"{RULE_LABELS[r]}: unexpected solver failure: {exc!r}")

    if not done:
        db.rollback()
        return _admin(request, house, 400, " ".join(failed))

    house.status = STATUS_SOLVED
    db.commit()
    if failed:
        return _admin(
            request, house, 200,
            notice="Results are ready, but one rule could not be computed. "
                   + " ".join(failed),
        )
    return RedirectResponse(
        request.url_for("results_page", admin_token=house.admin_token), status_code=303
    )


@router.post("/h/{admin_token}/rule", name="set_rule")
def set_rule(
    request: Request,
    admin_token: str,
    rule: str = Form(""),
    db: Session = Depends(get_db),
):
    """Switch the house's rule at any time, before or after solving."""
    house = house_by_admin_token(db, admin_token)
    if rule not in RULES:
        return _admin(request, house, 400, "Unknown pricing rule.")
    house.rule = rule
    db.commit()
    return RedirectResponse(
        request.url_for("admin_page", admin_token=house.admin_token), status_code=303
    )


@router.post("/h/{admin_token}/reopen", name="reopen_house")
def reopen_house(request: Request, admin_token: str, db: Session = Depends(get_db)):
    house = house_by_admin_token(db, admin_token)
    house.results.clear()  # delete-orphan cascade removes the rows
    house.status = STATUS_OPEN
    db.commit()
    return RedirectResponse(
        request.url_for("admin_page", admin_token=house.admin_token), status_code=303
    )
