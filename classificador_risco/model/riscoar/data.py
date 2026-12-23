"""Carregamento da base limpa e definição do alvo.

A base vem do script de limpeza em R (limpeza/01_limpeza.R): 304 títulos de
contas a receber, um por cliente por mês, já sem duplicidades e com as correções
registradas. Aqui eu só leio, tipo as colunas e marco quais títulos já têm
desfecho conhecido na data de referência.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

DATE_COLUMNS = ["emissao", "vencimento", "dt_pagamento"]

# Colunas que o resto do projeto usa. Se o CSV não tiver alguma, paro com erro claro.
REQUIRED_COLUMNS = [
    "id", "cliente", "cnpj", "responsavel", "emissao", "vencimento", "valor",
    "dt_pagamento", "valor_pago", "saldo", "situacao", "dias_vencido", "faixa_aging",
    "tipo_pagamento", "atraso_pagamento_dias", "status_original", "flag_status_divergente",
]

TARGET = "atraso_grave"


def load_titles(path: str | Path) -> pd.DataFrame:
    """Lê o CSV da limpeza e garante os tipos."""
    df = pd.read_csv(path, encoding="utf-8")
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Colunas faltando na base: {missing}")

    for c in DATE_COLUMNS:
        df[c] = pd.to_datetime(df[c], errors="raise")
    # Na base, título sem pagamento vem com valor pago vazio. Para a conta do saldo é zero.
    df["valor_pago"] = df["valor_pago"].fillna(0.0)
    for c in ["flag_status_divergente"]:
        df[c] = df[c].astype(str).str.upper().eq("TRUE")
    return df.sort_values(["vencimento", "id"]).reset_index(drop=True)


def label_titles(df: pd.DataFrame, reference_date: pd.Timestamp, grace_days: int) -> pd.DataFrame:
    """Marca o alvo nos títulos cujo desfecho já é conhecido.

    atraso_grave = 1 quando o título NÃO foi quitado integralmente até `grace_days`
    depois do vencimento. Só dá pra saber isso se vencimento + grace_days <= data de
    referência. Os outros títulos ficam com o alvo vazio (desfecho ainda aberto).
    """
    out = df.copy()
    grace = pd.Timedelta(days=grace_days)
    known = out["vencimento"] + grace <= reference_date
    settled_in_time = (
        out["tipo_pagamento"].eq("Integral")
        & out["dt_pagamento"].notna()
        & (out["dt_pagamento"] <= out["vencimento"] + grace)
    )
    out[TARGET] = np.where(known, (~settled_in_time).astype(int), np.nan)
    out["desfecho_conhecido"] = known
    return out
