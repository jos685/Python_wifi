from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_session
from app.routers import entitlements, operators, packages, radius, portal, payments


@asynccontextmanager
async def lifespan(app: FastAPI):
    url = None
    if settings.enable_tunnel and settings.ngrok_authtoken:
        from pyngrok import ngrok
        ngrok.set_auth_token(settings.ngrok_authtoken)
        url = ngrok.connect(8000).public_url
        settings.mpesa_callback_base_url = url      # Safaricom is told THIS address
        app.state.public_url = url
        print(f"\n🌐 Public base URL : {url}")
        print(f"   M-Pesa callback host: {settings.mpesa_callback_base_url}\n")
    else:
        print("\n⚠️  NO TUNNEL STARTED. enable_tunnel="
              f"{settings.enable_tunnel}, token set={bool(settings.ngrok_authtoken)}\n")
    yield
    if url:
        from pyngrok import ngrok
        ngrok.disconnect(url)


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.include_router(operators.router)
app.include_router(packages.router)
app.include_router(entitlements.router)
app.include_router(radius.router)
app.include_router(portal.router)
app.include_router(payments.router)

app.mount(
    "/static",
    StaticFiles(directory=Path(__file__).resolve().parent / "static"),
    name="static",
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/db")
async def health_db(session: AsyncSession = Depends(get_session)):
    result = await session.execute(text("select 1"))
    return {"db": result.scalar() == 1}