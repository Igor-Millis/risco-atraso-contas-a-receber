"""Testes do pacote de modelo.

O mais importante aqui é o teste de vazamento: a variável de um título não pode
mudar quando eu altero o próprio título ou qualquer coisa que aconteceu depois da
data do score.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from riscoar.data import TARGET, label_titles, load_titles
from riscoar.features import FEATURE_COLUMNS, build_features, build_preprocessor, client_history
from riscoar.train import best_f1_threshold, lift_table, risk_class, train

MODEL_DIR = Path(__file__).resolve().parents[1]
DATA = MODEL_DIR / "data" / "base_limpa.csv"
REF = pd.Timestamp("2026-11-30")


def ledger(rows):
    """Base mínima em memória: (id, cnpj, vencimento, valor, dt_pagamento, valor_pago)."""
    df = pd.DataFrame(rows, columns=["id", "cnpj", "vencimento", "valor", "dt_pagamento", "valor_pago"])
    df["vencimento"] = pd.to_datetime(df["vencimento"])
    df["dt_pagamento"] = pd.to_datetime(df["dt_pagamento"])
    df["valor_pago"] = df["valor_pago"].fillna(0.0)
    df["tipo_pagamento"] = np.select(
        [df["valor_pago"] <= 0, df["valor_pago"] < df["valor"]], ["Sem pagamento", "Parcial"], "Integral")
    return df


@pytest.fixture(scope="module")
def titles():
    return load_titles(DATA)


# ----------------------------------------------------------------- dados
def test_base_tem_um_titulo_por_cliente_por_mes(titles):
    assert len(titles) == 304
    assert titles["id"].is_unique
    per_month = titles.groupby([titles["cnpj"], titles["vencimento"].dt.to_period("M")]).size()
    assert per_month.max() == 1


def test_alvo_so_existe_com_desfecho_conhecido():
    df = ledger([
        ("A", "1", "2026-11-10", 100, "2026-11-12", 100),   # conhecido (10/11 + 15 = 25/11), pago em dia
        ("B", "1", "2026-11-20", 100, None, None),          # 20/11 + 15 = 05/12 > 30/11: desconhecido
    ])
    out = label_titles(df, REF, 15)
    assert out.loc[0, TARGET] == 0
    assert np.isnan(out.loc[1, TARGET])


def test_parcial_conta_como_atraso_e_pagamento_tardio_tambem():
    df = ledger([
        ("A", "1", "2026-09-05", 100, "2026-09-06", 60),    # parcial no prazo: saldo fica -> atraso
        ("B", "1", "2026-09-05", 100, "2026-09-25", 100),   # integral, mas 20 dias depois -> atraso
        ("C", "1", "2026-09-05", 100, "2026-09-20", 100),   # integral com 15 dias -> ok
    ])
    out = label_titles(df, REF, 15)
    assert out[TARGET].tolist() == [1, 1, 0]


# ------------------------------------------------------------- variáveis
def test_historico_nao_enxerga_pagamento_futuro():
    df = ledger([("A", "1", "2026-09-05", 100, "2026-10-20", 100)])
    # Em 01/10 o título de 05/09 ainda estava em aberto, com 26 dias de atraso
    h = client_history(df, "1", pd.Timestamp("2026-10-01"))
    assert h["titulos_em_aberto"] == 1
    assert h["saldo_em_aberto"] == 100
    assert h["atraso_ultimo_dias"] == 26
    # Em 30/10 já tinha sido pago, com 45 dias de atraso
    h = client_history(df, "1", pd.Timestamp("2026-10-30"))
    assert h["titulos_em_aberto"] == 0
    assert h["atraso_maximo_dias"] == 45


def test_sem_vazamento_do_proprio_titulo_nem_do_futuro(titles):
    target = titles[titles["vencimento"].dt.month == 10].iloc[[0]]
    as_of = target["vencimento"] - pd.Timedelta(days=5)
    before = build_features(target, titles, as_of)

    altered = titles.copy()
    mask_self = altered["id"] == target["id"].iloc[0]
    mask_future = altered["vencimento"] >= as_of.iloc[0]
    altered.loc[mask_self | mask_future, "dt_pagamento"] = pd.NaT
    altered.loc[mask_self | mask_future, "valor_pago"] = 0.0
    after = build_features(target, altered, as_of)
    pd.testing.assert_frame_equal(before, after)


def test_cliente_novo_tem_historico_zerado():
    df = ledger([("A", "9", "2026-06-05", 100, None, None)])
    h = client_history(df, "9", pd.Timestamp("2026-06-01"))
    assert h["titulos_anteriores"] == 0 and h["saldo_em_aberto"] == 0


def test_flag_sem_historico_existe_mesmo_sem_clientes_novos():
    X = pd.DataFrame({c: [1.0, 2.0, 3.0] for c in FEATURE_COLUMNS})
    prep = build_preprocessor().fit(X)
    names = list(prep.get_feature_names_out())
    assert any(n.startswith("missingindicator_") for n in names)
    assert prep.transform(X).shape[1] == len(FEATURE_COLUMNS)


# --------------------------------------------------------------- helpers
def test_threshold_f1_separa_um_caso_perfeito():
    y = np.array([0, 0, 0, 1, 1])
    p = np.array([0.1, 0.2, 0.3, 0.8, 0.9])
    assert 0.3 < best_f1_threshold(y, p) <= 0.8


def test_lift_cresce_e_termina_em_100():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 200)
    p = y * 0.5 + rng.random(200) * 0.5
    rows = lift_table(y, p, np.full(200, 100.0), steps=tuple(i / 10 for i in range(1, 11)))
    caps = [r["late_captured_pct"] for r in rows]
    assert caps == sorted(caps) and caps[-1] == 100.0


def test_classes_de_risco():
    assert risk_class(0.30, 0.2) == "alto"
    assert risk_class(0.15, 0.2) == "médio"
    assert risk_class(0.05, 0.2) == "baixo"


# ------------------------------------------------------ ponta a ponta
def test_treino_ponta_a_ponta(tmp_path):
    meta = train(MODEL_DIR / "config.yaml", output_dir=tmp_path)
    for f in ["model.joblib", "metadata.json", "carteira.json", "clientes.json"]:
        assert (tmp_path / f).exists()
    assert 0 < meta["threshold"] < 1
    # o modelo tem que ganhar da regra simples na validação, senão não se justifica
    assert meta["candidates"][meta["model_name"]]["val_pr_auc"] > meta["candidates"]["regra_historico"]["val_pr_auc"]

    clients = json.loads((tmp_path / "clientes.json").read_text(encoding="utf-8"))
    assert len(clients) == 44
    assert {c["classe_risco"] for c in clients} <= {"alto", "médio", "baixo"}
    probs = [c["prob_atraso"] for c in clients]
    assert probs == sorted(probs, reverse=True)

    cart = json.loads((tmp_path / "carteira.json").read_text(encoding="utf-8"))
    assert len(cart["titulos"]) == 304
    assert cart["data_referencia"] == "2026-11-30"
