from fastapi import APIRouter, Request

from app.templating import render

router = APIRouter()


@router.get("/", name="landing")
def landing(request: Request):
    return render(request, "index.html")
