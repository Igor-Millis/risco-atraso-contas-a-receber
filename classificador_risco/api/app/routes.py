"""Endpoints da API. Tudo sob /v1 pra poder evoluir sem quebrar quem já usa."""

from __future__ import annotations

import time
from collections import Counter

from fastapi import APIRouter, Query

from app.predictor import ModelNotLoadedError, predictor
from app.schemas import BatchRequest, BatchResponse, Health, Prediction, Titulo

router = APIRouter(prefix="/v1")

_STARTED_AT = time.monotonic()


@router.get("/health", response_model=Health, tags=["infra"])
def health() -> Health:
    """Usado pelo healthcheck do Docker e pela web app antes de chamar o modelo."""
    return Health(
        status="ok" if predictor.is_loaded else "degraded",
        model_loaded=predictor.is_loaded,
        model_version=predictor.metadata.get("model_version"),
        reference_date=predictor.metadata.get("reference_date"),
        uptime_seconds=round(time.monotonic() - _STARTED_AT, 1),
    )


@router.get("/model/info", tags=["modelo"])
def model_info() -> dict:
    """Metadados do treino: backtest mês a mês, métricas, threshold, calibração,
    efeitos das variáveis e as faixas de cada campo (o simulador usa isso)."""
    if not predictor.is_loaded:
        raise ModelNotLoadedError("Modelo não carregado")
    return predictor.metadata


@router.get("/carteira", tags=["carteira"])
def carteira(
    situacao: str | None = Query(None, description="Filtra por situação: Quitado, A vencer ou Vencido"),
) -> dict:
    """Todos os títulos da base na data de referência, com situação, aging e o risco do
    cliente. É daqui que a web app monta o painel de inadimplência."""
    data = predictor.portfolio
    if situacao is None:
        return data
    return {**data, "titulos": [t for t in data["titulos"] if t["situacao"] == situacao]}


@router.get("/clientes", tags=["carteira"])
def clientes(
    classe: str | None = Query(None, description="Filtra por classe de risco: alto, médio ou baixo"),
) -> list[dict]:
    """Um registro por cliente: histórico na data de referência, risco do próximo título
    e os motivos. Ordenado do maior risco para o menor."""
    data = predictor.clients
    return data if classe is None else [c for c in data if c["classe_risco"] == classe]


@router.post("/predict", response_model=Prediction, tags=["predição"])
def predict_one(titulo: Titulo) -> Prediction:
    """Risco de UM título não ser quitado até 15 dias após o vencimento."""
    return Prediction(**predictor.predict([titulo.model_dump()])[0])


@router.post("/predict/batch", response_model=BatchResponse, tags=["predição"])
def predict_batch(body: BatchRequest) -> BatchResponse:
    """Até 1000 títulos por chamada. A ordem da resposta é a mesma da entrada."""
    results = predictor.predict([t.model_dump() for t in body.titulos])
    probs = [r["probability"] for r in results]
    classes = Counter(r["risk_class"] for r in results)
    return BatchResponse(
        predictions=[Prediction(**r) for r in results],
        summary={
            "total": len(results),
            "predicted_late": sum(r["late"] for r in results),
            "mean_probability": round(sum(probs) / len(probs), 4),
            "by_class": {k: classes.get(k, 0) for k in ["alto", "médio", "baixo"]},
        },
    )
