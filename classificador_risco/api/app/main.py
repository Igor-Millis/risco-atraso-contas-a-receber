"""Ponto de entrada da API.

Rodar localmente (de dentro de api/):
    MODEL_DIR=../model/artifacts uvicorn app.main:app --reload

Swagger em /docs. Configuração toda por variável de ambiente:
    MODEL_DIR        pasta com os artefatos do treino   (padrão: /app/artifacts)
    ALLOWED_ORIGINS  origens liberadas no CORS, separadas por vírgula
    LOG_LEVEL        INFO, DEBUG...
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.predictor import ModelNotLoadedError, predictor
from app.routes import router

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
)
logger = logging.getLogger("riscoar.api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Carrego o modelo e a carteira uma vez só, quando a API sobe.
    predictor.load(os.getenv("MODEL_DIR", "/app/artifacts"))
    yield


app = FastAPI(
    title="Contas a Receber — API de Risco de Atraso",
    description=(
        "Estima a probabilidade de um título não ser quitado até 15 dias após o vencimento, "
        "a partir do histórico de pagamento do cliente. Também serve a carteira pontuada "
        "que alimenta o painel de inadimplência."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("ALLOWED_ORIGINS", "http://localhost:8501").split(","),
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    """Cada request ganha um ID e tem o tempo medido; os dois vão pro log e pros headers."""
    request_id = request.headers.get("X-Request-ID", uuid.uuid4().hex[:12])
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-ms"] = f"{elapsed_ms:.1f}"
    logger.info("%s %s -> %s (%.1f ms) id=%s", request.method, request.url.path,
                response.status_code, elapsed_ms, request_id)
    return response


# ---------------------------------------------------------------- erros
@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    # Simplifico o erro do Pydantic: só o campo e a mensagem.
    errors = [
        {"field": ".".join(str(p) for p in e["loc"] if p != "body") or "titulo",
         "message": e["msg"].removeprefix("Value error, ")}
        for e in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": "Dados inválidos", "errors": errors})


@app.exception_handler(ModelNotLoadedError)
async def model_not_loaded(_: Request, exc: ModelNotLoadedError):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(Exception)
async def unexpected_error(_: Request, exc: Exception):
    # Nunca devolvo stack trace pro cliente. Ele vai só pro log.
    logger.exception("Erro inesperado: %s", exc)
    return JSONResponse(status_code=500, content={"detail": "Erro interno"})


app.include_router(router)


@app.get("/", include_in_schema=False)
def root() -> dict:
    return {"message": "API no ar. Documentação em /docs", "health": "/v1/health"}
