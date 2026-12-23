"""Contratos de entrada e saída da API (Pydantic v2).

A entrada é o "retrato" de um título na data do score: o valor e o dia do vencimento
do próprio título, mais o histórico de pagamento do cliente até ali. Além das faixas
de cada campo, valido a coerência entre eles (um cliente sem títulos anteriores não
pode ter atraso, por exemplo). Entrada incoerente volta com 422.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

RiskClass = Literal["alto", "médio", "baixo"]


class Titulo(BaseModel):
    """Um título a vencer + o histórico do cliente na data do score."""

    model_config = ConfigDict(
        extra="forbid",  # campo desconhecido = erro (pega typo de quem chama a API)
        json_schema_extra={
            "example": {
                "valor_titulo": 4900, "dia_vencimento": 20, "titulos_anteriores": 6,
                "pct_titulos_atrasados": 0.83, "atraso_maximo_dias": 66, "atraso_ultimo_dias": 20,
                "titulos_em_aberto": 3, "saldo_em_aberto": 14700,
            }
        },
    )

    # --- O próprio título (conhecido na emissão) ---
    valor_titulo: float = Field(..., gt=0, le=1_000_000, description="Valor do título em R$")
    dia_vencimento: int = Field(..., ge=1, le=31, description="Dia do mês do vencimento")

    # --- Histórico do cliente até a data do score ---
    titulos_anteriores: int = Field(..., ge=0, le=600, description="Títulos que já venceram (0 = cliente novo)")
    pct_titulos_atrasados: float = Field(..., ge=0, le=1, description="Fração dos títulos vencidos que atrasaram")
    atraso_maximo_dias: float = Field(..., ge=0, le=3650, description="Maior atraso já registrado, em dias")
    atraso_ultimo_dias: float = Field(..., ge=0, le=3650, description="Atraso do título vencido mais recente")
    titulos_em_aberto: int = Field(..., ge=0, le=600, description="Títulos vencidos ainda com saldo")
    saldo_em_aberto: float = Field(..., ge=0, le=100_000_000, description="Soma do saldo vencido em aberto (R$)")

    @model_validator(mode="after")
    def coerente(self) -> "Titulo":
        if self.titulos_anteriores == 0 and (
            self.pct_titulos_atrasados or self.atraso_maximo_dias or self.atraso_ultimo_dias
            or self.titulos_em_aberto or self.saldo_em_aberto
        ):
            raise ValueError("cliente sem títulos anteriores não pode ter histórico de atraso nem saldo em aberto")
        if self.titulos_em_aberto > self.titulos_anteriores:
            raise ValueError("titulos_em_aberto não pode ser maior que titulos_anteriores")
        if self.atraso_ultimo_dias > self.atraso_maximo_dias:
            raise ValueError("atraso_ultimo_dias não pode ser maior que atraso_maximo_dias")
        if (self.titulos_em_aberto > 0) != (self.saldo_em_aberto > 0):
            raise ValueError("titulos_em_aberto e saldo_em_aberto precisam ser os dois zero ou os dois positivos")
        return self


class Motivo(BaseModel):
    feature: str
    label: str
    contribution: float = Field(..., description="Quanto a variável soma no log-odds do risco")


class Prediction(BaseModel):
    probability: float = Field(..., description="Probabilidade de o título não ser quitado até 15 dias após o vencimento")
    late: bool = Field(..., description="probability >= threshold")
    risk_class: RiskClass
    threshold: float
    reasons: list[Motivo] = Field(default_factory=list, description="O que mais puxou o risco pra cima")


class BatchRequest(BaseModel):
    # 1000 por chamada: muito acima de uma carteira mensal e impede alguém de travar a API.
    titulos: list[Titulo] = Field(..., min_length=1, max_length=1000)


class BatchSummary(BaseModel):
    total: int
    predicted_late: int
    mean_probability: float
    by_class: dict[str, int]


class BatchResponse(BaseModel):
    predictions: list[Prediction]
    summary: BatchSummary


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    model_loaded: bool
    model_version: str | None = None
    reference_date: str | None = None
    uptime_seconds: float
