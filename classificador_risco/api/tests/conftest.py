"""Fixtures da API.

Os testes precisam de um modelo de verdade. A ordem de busca é:
1. MODEL_DIR do ambiente (no Docker, o volume com o modelo treinado);
2. ../model/artifacts, se já treinei localmente;
3. se nenhum existir, treino numa pasta temporária (a base é pequena: leva segundos).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

API_DIR = Path(__file__).resolve().parents[1]
MODEL_PKG_DIR = API_DIR.parent / "model"


def _resolve_model_dir(tmp_factory) -> str:
    env_dir = os.getenv("MODEL_DIR")
    if env_dir and (Path(env_dir) / "model.joblib").exists():
        return env_dir

    local = MODEL_PKG_DIR / "artifacts"
    if (local / "model.joblib").exists():
        return str(local)

    sys.path.insert(0, str(MODEL_PKG_DIR))
    from riscoar.train import train  # noqa: E402

    out = tmp_factory.mktemp("artifacts")
    train(MODEL_PKG_DIR / "config.yaml", output_dir=out)
    return str(out)


@pytest.fixture(scope="session")
def client(tmp_path_factory):
    os.environ["MODEL_DIR"] = _resolve_model_dir(tmp_path_factory)
    from app.main import app

    with TestClient(app) as c:  # o "with" dispara o lifespan (carrega o modelo)
        yield c


@pytest.fixture
def titulo() -> dict:
    """Um título válido de um cliente com histórico de atraso."""
    return {
        "valor_titulo": 4900, "dia_vencimento": 20, "titulos_anteriores": 6,
        "pct_titulos_atrasados": 0.83, "atraso_maximo_dias": 66, "atraso_ultimo_dias": 20,
        "titulos_em_aberto": 3, "saldo_em_aberto": 14700,
    }


@pytest.fixture
def bom_pagador() -> dict:
    return {
        "valor_titulo": 4900, "dia_vencimento": 20, "titulos_anteriores": 6,
        "pct_titulos_atrasados": 0.0, "atraso_maximo_dias": 0, "atraso_ultimo_dias": 0,
        "titulos_em_aberto": 0, "saldo_em_aberto": 0,
    }
