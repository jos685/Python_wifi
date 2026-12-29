from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import current_user
from app.models import Operator

router = APIRouter(tags=["operator-pages"])
templates = Jinja2Templates(directory=Path(__file__).resolve().parent.parent / "templates")


@router.get("/operator/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(request, "operator/operator_login.html", {})


@router.get("/operator/signup", response_class=HTMLResponse)
async def signup_page(request: Request):
    return templates.TemplateResponse(request, "operator/operator_signup.html", {})


async def _private(request: Request, session: AsyncSession, template: str):
    try:
        user = await current_user(request, session)
    except HTTPException:
        return RedirectResponse("/operator/login", status_code=303)
    operator = await session.get(Operator, user.operator_id)
    return templates.TemplateResponse(request, template, {"operator": operator, "user": user})


@router.get("/operator/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request, session: AsyncSession = Depends(get_session)):
    return await _private(request, session, "operator/operator_dashboard.html")


@router.get("/operator/settings-page", response_class=HTMLResponse)
async def settings_page(request: Request, session: AsyncSession = Depends(get_session)):
    return await _private(request, session, "operator/operator_settings.html")

@router.get("/operator/setup", response_class=HTMLResponse)
async def setup_page(request: Request, session: AsyncSession = Depends(get_session)):
    return await _private(request, session, "operator/operator_setup.html")

@router.get("/operator/forgot", response_class=HTMLResponse)
async def forgot_page(request: Request):
    return templates.TemplateResponse(request, "operator/operator_forgot.html", {})   