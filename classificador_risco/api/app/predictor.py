"""Camada que conversa com o modelo e com a carteira já pontuada.

As rotas não sabem que existe joblib nem pandas: elas só chamam `predictor.predict(...)`
ou pedem a carteira. Se um dia o modelo virar ONNX ou um endpoint externo, só este
arquivo muda.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

logger = logging.getLogger("riscoar.api")

NO_HISTORY_LABEL = "Cliente sem histórico"


class ModelNotLoadedError(RuntimeError):
    """A API subiu, mas o modelo não está disponível (ex.: artefato faltando)."""


def _read_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


class Predictor:
    def __init__(self) -> None:
        self._pipeline = None
        self._metadata: dict[str, Any] = {}
        self._portfolio: dict[str, Any] = {}
        self._clients: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ load
    def load(self, model_dir: str | Path) -> None:
        model_dir = Path(model_dir)
        model_path = model_dir / "model.joblib"
        if not model_path.exists():
            # Não derrubo a API: ela sobe "degradada" e o /health mostra o problema.
            logger.error("Modelo não encontrado em %s", model_path)
            return

        self._pipeline = joblib.load(model_path)
        self._metadata = _read_json(model_dir / "metadata.json", {})
        self._portfolio = _read_json(model_dir / "carteira.json", {})
        self._clients = _read_json(model_dir / "clientes.json", [])
        logger.info("Modelo carregado: %s v%s (threshold=%s) | %d títulos | %d clientes",
                    self._metadata.get("model_name"), self._metadata.get("model_version"),
                    self.threshold, len(self._portfolio.get("titulos", [])), len(self._clients))

    # ------------------------------------------------------------ properties
    @property
    def is_loaded(self) -> bool:
        return self._pipeline is not None

    @property
    def metadata(self) -> dict[str, Any]:
        return self._metadata

    @property
    def portfolio(self) -> dict[str, Any]:
        self._require()
        return self._portfolio

    @property
    def clients(self) -> list[dict[str, Any]]:
        self._require()
        return self._clients

    @property
    def threshold(self) -> float:
        return float(self._metadata.get("threshold", 0.5))

    @property
    def feature_order(self) -> list[str]:
        return self._metadata.get("feature_schema", {}).get("order", [])

    def _require(self) -> None:
        if not self.is_loaded:
            raise ModelNotLoadedError("Modelo não carregado")

    # --------------------------------------------------------------- predict
    def risk_class(self, p: float) -> str:
        # Mesmas faixas do treino: acima do threshold = alto; entre a metade e ele = médio.
        if p >= self.threshold:
            return "alto"
        if p >= self.threshold / 2:
            return "médio"
        return "baixo"

    def _reasons(self, df: pd.DataFrame, top: int = 3) -> list[list[dict]]:
        """Contribuição de cada variável no log-odds (só para modelos lineares).
        Mesma regra do treino: só entra o que soma >= 0,2 e tem coeficiente positivo."""
        clf = self._pipeline.named_steps.get("clf")
        prep = self._pipeline.named_steps.get("prep")
        if clf is None or prep is None or not hasattr(clf, "coef_"):
            return [[] for _ in range(len(df))]
        labels = self._metadata.get("feature_schema", {}).get("labels", {})
        names = ["sem_historico" if n.startswith("missingindicator_") else n for n in prep.get_feature_names_out()]
        coef = clf.coef_[0]
        contrib = prep.transform(df) * coef
        out = []
        for row in contrib:
            order = np.argsort(-row)
            out.append([
                {"feature": names[j],
                 "label": NO_HISTORY_LABEL if names[j] == "sem_historico" else labels.get(names[j], names[j]),
                 "contribution": round(float(row[j]), 3)}
                for j in order[:top] if row[j] >= 0.2 and coef[j] > 0
            ])
        return out

    def predict(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        self._require()
        df = pd.DataFrame.from_records(records)
        if self.feature_order:
            df = df[self.feature_order]  # mesma ordem de colunas do treino
        proba = self._pipeline.predict_proba(df)[:, 1]
        reasons = self._reasons(df)
        return [
            {
                "probability": round(float(p), 4),
                "late": bool(p >= self.threshold),
                "risk_class": self.risk_class(float(p)),
                "threshold": round(self.threshold, 4),
                "reasons": r,
            }
            for p, r in zip(proba, reasons)
        ]


# Uma instância só, carregada uma vez no startup.
predictor = Predictor()
