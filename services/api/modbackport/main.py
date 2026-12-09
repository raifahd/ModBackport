from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from . import auth, errors, inspections, modrinth
from .db import engine

app = FastAPI(title="ModBackport", version="1.0.0")
errors.install(app)
app.include_router(auth.router, prefix="/v1")
app.include_router(inspections.router, prefix="/v1")
app.include_router(modrinth.router, prefix="/v1")
app.add_middleware(inspections.LimitMultipart)


@app.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "live"}


@app.get("/health/ready")
def ready() -> dict[str, str]:
    try:
        with engine.connect() as db:
            db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise errors.ApiError(503, "database_unavailable", "Database unavailable.") from None
    return {"status": "ready"}
