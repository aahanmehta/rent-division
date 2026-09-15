"""Jinja environment, filters and shared display helpers."""

from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.models import RULES

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

RULE_LABELS = {
    "maximin": "Maximin",
    "lexislack": "Lexislack",
}
RULE_BLURBS = {
    "maximin": (
        "Spliddit's rule. Among all envy-free prices it makes the worst-off "
        "roommate as well off as possible."
    ),
    "lexislack": (
        "The robust rule. Among all envy-free prices it pushes every roommate "
        "as far from envy as possible, tightest pair first, so the split "
        "survives small changes in bids."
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
        "This split stays envy-free even if any one person's bids shift by up "
        f"to {money(min_slack)} in total."
    )


templates.env.filters["money"] = money
templates.env.globals.update(
    RULES=RULES,
    RULE_LABELS=RULE_LABELS,
    RULE_BLURBS=RULE_BLURBS,
    slack_note=slack_note,
    CENT_TOL=CENT_TOL,
)


def render(request: Request, name: str, status_code: int = 200, **context):
    return templates.TemplateResponse(request, name, context, status_code=status_code)
