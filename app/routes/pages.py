from fastapi import APIRouter, Request

from app.templating import render

router = APIRouter()


@router.get("/", name="landing")
def landing(request: Request):
    return render(request, "index.html")


@router.get("/how-it-works", name="how_it_works")
def how_it_works(request: Request):
    return render(request, "how_it_works.html")
