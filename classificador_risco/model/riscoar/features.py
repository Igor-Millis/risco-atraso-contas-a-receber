"""Variáveis do modelo e pré-processamento.

A regra de ouro aqui é o "ponto no tempo": o score de um título é calculado numa
data t (alguns dias antes do vencimento), e as variáveis só podem usar o que já era
conhecido em t. Um pagamento feito depois de t, por exemplo, ainda não existe para
o modelo. Sem esse cuidado o modelo "vê o futuro" e a validação fica otimista.

Todas as variáveis descrevem o HISTÓRICO do cliente. Na análise exploratória, quase
todo atraso longo veio de clientes que já atrasavam antes ("um ciclo atrás"), então
o passado de pagamento é o que mais informa. Do próprio título entram só o valor e
o dia de vencimento, que são conhecidos na emissão.

O pré-processamento usa só transformadores nativos do scikit-learn: assim o .joblib
carrega na API sem ela importar nada deste pacote.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import MissingIndicator
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

# Ordem fixa: é a mesma que a API recebe.
FEATURE_COLUMNS = [
    "valor_titulo",
    "dia_vencimento",
    "titulos_anteriores",
    "pct_titulos_atrasados",
    "atraso_maximo_dias",
    "atraso_ultimo_dias",
    "titulos_em_aberto",
    "saldo_em_aberto",
]

LOG_COLUMNS = ["valor_titulo", "saldo_em_aberto"]  # cauda longa em reais
PLAIN_COLUMNS = [
    "dia_vencimento", "pct_titulos_atrasados", "atraso_maximo_dias", "atraso_ultimo_dias",
    "titulos_em_aberto",
]
# Duas variáveis que eu testei e tirei (comparação fora do tempo, mesma AUC, calibração pior):
#  - titulos_anteriores como número: a inadimplência subiu mês a mês, e "quantos títulos o
#    cliente já teve" virou um relógio disfarçado. O modelo extrapolava a tendência e
#    inflava todas as probabilidades. Fica só a flag "sem histórico".
#  - atraso médio: quase a mesma informação do maior atraso e do % de atrasos.

# Rótulos para a interface e para as explicações.
FEATURE_LABELS = {
    "valor_titulo": "Valor do título",
    "dia_vencimento": "Dia do vencimento",
    "titulos_anteriores": "Títulos anteriores (0 = cliente novo)",
    "sem_historico": "Cliente sem histórico",
    "pct_titulos_atrasados": "% de títulos pagos com atraso",
    "atraso_medio_dias": "Atraso médio (dias)",
    "atraso_maximo_dias": "Maior atraso (dias)",
    "atraso_ultimo_dias": "Atraso do último título (dias)",
    "titulos_em_aberto": "Títulos vencidos em aberto",
    "saldo_em_aberto": "Saldo vencido em aberto",
}


def client_history(history: pd.DataFrame, cnpj: str, as_of: pd.Timestamp) -> dict:
    """Resumo do histórico de um cliente, do jeito que ele estava na data `as_of`.

    Considera os títulos do cliente que venceram antes de `as_of`. Para cada um:
      - pago até as_of: atraso = data do pagamento - vencimento (mínimo 0);
        saldo = valor - valor pago (sobra se o pagamento foi parcial);
      - não pago até as_of: atraso = as_of - vencimento (ainda correndo);
        saldo = valor inteiro.
    """
    h = history[(history["cnpj"] == cnpj) & (history["vencimento"] < as_of)]
    if h.empty:
        return {
            "titulos_anteriores": 0, "pct_titulos_atrasados": 0.0, "atraso_medio_dias": 0.0,
            "atraso_maximo_dias": 0.0, "atraso_ultimo_dias": 0.0, "titulos_em_aberto": 0,
            "saldo_em_aberto": 0.0,
        }

    h = h.sort_values("vencimento")
    paid = h["dt_pagamento"].notna() & (h["dt_pagamento"] <= as_of)
    end = h["dt_pagamento"].where(paid, as_of)
    delay = (end - h["vencimento"]).dt.days.clip(lower=0).astype(float)
    balance = np.where(paid, h["valor"] - h["valor_pago"], h["valor"])
    open_ = balance > 0.005  # tolerância de centavo

    return {
        "titulos_anteriores": int(len(h)),
        "pct_titulos_atrasados": round(float((delay > 0).mean()), 4),
        "atraso_medio_dias": round(float(delay.mean()), 2),
        "atraso_maximo_dias": float(delay.max()),
        "atraso_ultimo_dias": float(delay.iloc[-1]),
        "titulos_em_aberto": int(open_.sum()),
        "saldo_em_aberto": round(float(balance[open_].sum()), 2),
    }


def build_features(titles: pd.DataFrame, history: pd.DataFrame, as_of: pd.Series) -> pd.DataFrame:
    """Monta a matriz de variáveis de cada título na sua data de score (`as_of`)."""
    rows = []
    for (idx, row), t in zip(titles.iterrows(), as_of):
        feats = client_history(history, row["cnpj"], t)
        feats["valor_titulo"] = float(row["valor"])
        feats["dia_vencimento"] = int(row["vencimento"].day)
        rows.append(feats)
    return pd.DataFrame(rows, index=titles.index)[FEATURE_COLUMNS]


def build_preprocessor() -> ColumnTransformer:
    # titulos_anteriores = 0 quer dizer "cliente novo, sem histórico". Aí todas as outras
    # variáveis de histórico valem zero sem que isso signifique "bom pagador". O
    # MissingIndicator transforma isso numa flag 0/1 (o mesmo truque do pdays=999 no projeto
    # de telemarketing). features="all" garante a coluna mesmo numa amostra sem clientes novos.
    log_pipe = Pipeline([
        ("log1p", FunctionTransformer(np.log1p, feature_names_out="one-to-one")),
        ("scale", StandardScaler()),
    ])
    return ColumnTransformer(
        transformers=[
            ("no_history", MissingIndicator(missing_values=0, features="all"), ["titulos_anteriores"]),
            ("log", log_pipe, LOG_COLUMNS),
            ("num", StandardScaler(), PLAIN_COLUMNS),
        ],
        verbose_feature_names_out=False,
    )


def transformed_name(name: str) -> str:
    """Nome amigável de uma coluna depois do pré-processamento."""
    if name.startswith("missingindicator_") or name == "titulos_anteriores":
        return "sem_historico"
    return name
