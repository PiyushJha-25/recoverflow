import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from database import Base, ROOT, Session, engine
from mcp_server import mcp
from services import (
    Action, ClaimError, ClaimInput, ResponseInput, Status, change_status,
    create_claim, edit_claim, get_claim, list_claims, seed_demo, shared_claim, summary,
)

mcp_http = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    if os.getenv("SEED_DEMO", "true").lower() == "true":
        seed_demo()
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="RecoverFlow", lifespan=lifespan)


@app.exception_handler(ClaimError)
def claim_error(request: Request, exc: ClaimError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status_code)


@app.get("/health")
def health():
    with Session() as session:
        session.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/api/config")
def config():
    return {"public_base_url": os.getenv("PUBLIC_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or ""}


@app.get("/api/summary")
def dashboard_summary():
    return summary()


@app.get("/api/claims")
def claims(search: str = Query("", max_length=150), status: Status | None = None,
           limit: int = Query(100, ge=1, le=100), offset: int = Query(0, ge=0)):
    return list_claims(search, status, limit, offset)


@app.post("/api/claims", status_code=201)
def new_claim(details: ClaimInput):
    return create_claim(details)


@app.get("/api/claims/{claim_id}")
def claim(claim_id: str):
    return get_claim(claim_id, include_share=True)


@app.put("/api/claims/{claim_id}")
def update_claim(claim_id: str, details: ClaimInput):
    return edit_claim(claim_id, details)


@app.post("/api/claims/{claim_id}/{action}")
def update_status(claim_id: str, action: Action):
    return change_status(claim_id, action)


def portal_headers():
    return {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"}


@app.get("/api/shared/{token}")
def get_shared(token: str):
    return JSONResponse(shared_claim(token), headers=portal_headers())


@app.post("/api/shared/{token}")
def respond(token: str, response: ResponseInput):
    return JSONResponse(shared_claim(token, response), headers=portal_headers())


@app.get("/claim/{token}", include_in_schema=False)
def portal(token: str):
    shared_claim(token)
    return FileResponse(ROOT / "static" / "portal.html", headers=portal_headers())


@app.get("/", include_in_schema=False)
def homepage():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/demo/{filename}", include_in_schema=False)
def demo_file(filename: str):
    if filename not in {"contract.txt", "receipts.txt"}:
        raise ClaimError(404, "Demo file not found.")
    return FileResponse(ROOT / "demo" / filename, media_type="text/plain")


app.mount("/static", StaticFiles(directory=ROOT / "static", check_dir=False), name="static")
# The SDK owns the /mcp route. Mount its ASGI application after the FastAPI routes.
app.mount("/", mcp_http)
