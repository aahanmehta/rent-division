"""Jinja environment, filters and shared display helpers."""

import hashlib
from functools import lru_cache
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context

from app.models import DEFAULT_RULE, RULES

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

RULE_LABELS = {
    "lexislack": "Lexislack",
    "maximin": "Maximin",
}
RULE_BLURBS = {
    "lexislack": (
        "The robust rule. Among all envy-free prices it pushes every roommate "
        "as far from envy as possible, tightest pair first, so the split "
        "survives small changes in values."
    ),
    "maximin": (
        "Spliddit's rule. Among all envy-free prices it makes the worst-off "
        "roommate as well off as possible."
    ),
}

# Anything below half a cent is treated as zero for display purposes.
CENT_TOL = 0.005


def money(x) -> str:
    """$1,000 / $333.33 / −$150. Uses U+2212 for the minus sign."""
    x = float(x)
    if abs(x) < CENT_TOL:
        x = 0.0
    s = f"{abs(x):,.2f}"
    if s.endswith(".00"):
        s = s[:-3]
    return ("−" if x < 0 else "") + "$" + s


def slack_note(min_slack) -> str:
    if min_slack is None:
        return "With a single roommate there is nobody to envy."
    if min_slack < CENT_TOL:
        return (
            "Someone is exactly indifferent between their room and another; "
            "small changes in valuations could create envy."
        )
    return (
        "This split stays envy-free even if any one person's values shift by "
        f"up to {money(min_slack)} in total."
    )


@lru_cache(maxsize=64)
def _digest(path: Path, mtime: float) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:10]


@pass_context
def asset(context, path: str) -> str:
    """Static URL with a content hash, so a deploy never pairs new pages with
    a stylesheet or script the browser cached from the previous one."""
    file = STATIC_DIR / path
    url = context["request"].url_for("static", path=path)
    return f"{url}?v={_digest(file, file.stat().st_mtime)}"


templates.env.filters["money"] = money
templates.env.globals.update(
    asset=asset,
    RULES=RULES,
    DEFAULT_RULE=DEFAULT_RULE,
    RULE_LABELS=RULE_LABELS,
    RULE_BLURBS=RULE_BLURBS,
    slack_note=slack_note,
    CENT_TOL=CENT_TOL,
)


def render(request: Request, name: str, status_code: int = 200, **context):
    return templates.TemplateResponse(request, name, context, status_code=status_code)
