import hmac
import os
from pathlib import Path
from secrets import token_urlsafe
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from apps.api.documents import LIMIT, extract
from apps.api.service import Chat, Message, Start, Turn, detail, process
from modules.ai.provider import ProviderError
from modules.data import store
from modules.export.estimate import export
from modules.planning.plan import Plan

app = FastAPI(title="Амбитика")
demo = os.getenv("AMBITICA_MODE") == "demo"
if os.getenv("AMBITICA_AI", "local") not in ("local", "gigachat"):
    raise RuntimeError("Укажите режим AMBITICA_AI local или gigachat.")
if demo and os.getenv("AMBITICA_AI") == "gigachat":
    raise RuntimeError("Используйте GigaChat только в закрытом режиме пилота.")


def auth(request: Request, response: Response):
    token = request.headers.get("Authorization", "").removeprefix("Bearer ")
    tg = request.headers.get("X-Telegram-Id")
    if tg:
        secret = os.getenv("BOT_API_SECRET")
        if (
            secret
            and hmac.compare_digest(secret, token)
            and tg in os.getenv("TELEGRAM_USERS", "").split(",")
        ):
            return "tg/" + tg
        raise HTTPException(403, "Нет доступа.")
    if demo:
        session = request.cookies.get("ambi_demo")
        if not session:
            session = token_urlsafe(32)
            response.set_cookie(
                "ambi_demo", session, httponly=True, samesite="strict", max_age=2592000
            )
        return "demo/" + session
    secret = os.getenv("WEB_TOKEN")
    if secret and hmac.compare_digest(secret, token):
        return "web/pilot"
    raise HTTPException(401, "Введите ключ доступа байера.")


Owner = Annotated[str, Depends(auth)]


@app.middleware("http")
async def private(request, call_next):
    if request.url.path.startswith("/v1/"):
        size = request.headers.get("content-length", "0")
        if not size.isdecimal() or len(size) > 10 or int(size) > LIMIT + 65536:
            return JSONResponse({"detail": "Превышен лимит загрузки."}, 413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "private, no-store"
        return response
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Проверьте поля запроса."}, 422)


@app.exception_handler(ValueError)
@app.exception_handler(ProviderError)
@app.exception_handler(store.Missing)
@app.exception_handler(store.Conflict)
async def error(request, exc):
    if isinstance(exc, store.Conflict):
        return JSONResponse(
            {"detail": "Конфликт версий. Откройте актуальный план в истории и повторите правку."},
            409,
        )
    status = (
        404 if isinstance(exc, store.Missing) else 503 if isinstance(exc, ProviderError) else 422
    )
    return JSONResponse({"detail": str(exc)}, status)


@app.get("/v1/config")
def config(owner: Owner):
    return {
        "demo": demo,
        "ai": os.getenv("AMBITICA_AI", "local"),
        "catalog": store.catalog().report,
    }


@app.post("/v1/documents")
def document(owner: Owner, file: UploadFile):
    return {"text": extract(file.filename or "", file.file.read(LIMIT + 1))}


@app.post("/v1/conversations")
def create(owner: Owner, body: Start):
    return {"id": store.create(owner, body.request_id, body.title)}


@app.get("/v1/conversations")
def history(owner: Owner):
    return store.history(owner)


@app.get("/v1/conversations/{cid}")
def conversation(cid: str, owner: Owner) -> Chat:
    return detail(owner, cid)


@app.post("/v1/conversations/{cid}/messages")
@app.post("/v1/conversations/{cid}/edits")
def message(cid: str, owner: Owner, body: Message) -> Turn:
    return process(owner, cid, body)


@app.get("/v1/revisions/{rid}")
def revision(rid: str, owner: Owner) -> Plan:
    return store.revision(owner, rid)


@app.post("/v1/revisions/{rid}/complete")
def complete(rid: str, owner: Owner) -> dict[str, str]:
    return {"case_id": store.complete(owner, rid)}


@app.get("/v1/revisions/{rid}/estimate.xlsx")
def estimate(rid: str, owner: Owner):
    plan = Plan.model_validate(store.revision(owner, rid))
    if not plan.lines:
        raise ValueError("Добавьте хотя бы одну позицию.")
    return Response(
        export(plan, os.getenv("ESTIMATE_TEMPLATE")),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="Ambitica-v{plan.number}.xlsx"'},
    )


dist = Path(__file__).parents[1] / "web" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="web")
