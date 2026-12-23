"""Testes da web app: cliente HTTP (com a API simulada) e as contas do painel.

As contas do painel são testadas contra números que eu conferi à mão na limpeza
em R (saldo vencido, taxa de inadimplência, aging), usando a carteira que o modelo
gera. Se a carteira não existir (modelo ainda não treinado), esses testes são pulados.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pandas as pd
import pytest

from client import BATCH_LIMIT, ApiClient, ApiError
from painel import (
    aging, by_owner, conclusions, concentration, kpis, like_for_like, overdue_stock, partials, recovery, recurrence,
    status_check, to_frame,
)

ARTIFACTS = Path(__file__).resolve().parents[2] / "model" / "artifacts"


# ============================================================ cliente HTTP
def make_client(handler) -> ApiClient:
    return ApiClient(base_url="http://api.test", transport=httpx.MockTransport(handler))


def test_health_ok():
    c = make_client(lambda req: httpx.Response(200, json={"status": "ok", "model_loaded": True}))
    assert c.is_up() is True


def test_api_fora_tem_mensagem_amigavel():
    def boom(req):
        raise httpx.ConnectError("recusado", request=req)

    assert make_client(boom).is_up() is False
    with pytest.raises(ApiError, match="Não consegui conectar"):
        make_client(boom).portfolio()


def test_erro_de_validacao_lista_os_campos():
    body = {"detail": "Dados inválidos", "errors": [{"field": "titulo", "message": "histórico incoerente"}]}
    c = make_client(lambda req: httpx.Response(422, json=body))
    with pytest.raises(ApiError, match="titulo: histórico incoerente"):
        c.predict({})


def test_modelo_nao_carregado():
    c = make_client(lambda req: httpx.Response(503, json={"detail": "x"}))
    with pytest.raises(ApiError, match="modelo não foi carregado"):
        c.clients()


def test_lote_em_pedacos_mantendo_a_ordem():
    calls = []

    def handler(req):
        titulos = json.loads(req.content)["titulos"]
        calls.append(len(titulos))
        return httpx.Response(200, json={"predictions": [{"probability": t["i"] / 10_000} for t in titulos],
                                         "summary": {}})

    out = make_client(handler).predict_many([{"i": i} for i in range(2300)])
    assert calls == [BATCH_LIMIT, BATCH_LIMIT, 300]
    assert [p["probability"] for p in out] == [i / 10_000 for i in range(2300)]


def test_api_url_vem_do_ambiente(monkeypatch):
    monkeypatch.setenv("API_URL", "http://minha-api:9000/")
    assert ApiClient().base_url == "http://minha-api:9000"


# ============================================================ contas do painel
@pytest.fixture(scope="module")
def carteira():
    path = ARTIFACTS / "carteira.json"
    if not path.exists():
        pytest.skip("rode o treino antes (python -m riscoar.train em model/)")
    return to_frame(json.loads(path.read_text(encoding="utf-8")))


@pytest.fixture(scope="module")
def clientes():
    path = ARTIFACTS / "clientes.json"
    if not path.exists():
        pytest.skip("rode o treino antes")
    return json.loads(path.read_text(encoding="utf-8"))


def test_kpis_batem_com_a_limpeza_em_r(carteira):
    df, ref = carteira
    k = kpis(df, ref)
    assert k["saldo_vencido"] == pytest.approx(107_538.95, abs=0.01)
    assert k["taxa_inadimplencia"] == pytest.approx(0.0857, abs=0.0001)
    assert k["titulos_vencidos"] == 25
    assert k["saldo_a_vencer"] == pytest.approx(194_324.15, abs=0.01)


def test_aging_soma_o_saldo_vencido(carteira):
    df, ref = carteira
    ag = aging(df)
    assert ag["saldo"].sum() == pytest.approx(kpis(df, ref)["saldo_vencido"])
    assert ag.set_index("faixa").loc["16-30 dias", "saldo"] == pytest.approx(48_087.45)
    assert ag["titulos"].sum() == 25


def test_concentracao_acumula_ate_100(carteira):
    df, _ = carteira
    c = concentration(df)
    assert c["pct_acumulado"].iloc[-1] == pytest.approx(1.0)
    assert c["saldo"].is_monotonic_decreasing


def test_responsaveis_somam_o_total(carteira):
    df, ref = carteira
    bo = by_owner(df, ref)
    assert bo["saldo_vencido"].sum() == pytest.approx(kpis(df, ref)["saldo_vencido"])
    assert bo["clientes"].sum() == df["cnpj"].nunique()


def test_tendencia_compara_os_mesmos_dias_do_mes(carteira):
    df, ref = carteira
    lf = like_for_like(df, ref)
    assert lf.attrs["dia_corte"] == 15  # em 30/11 só os vencimentos até 15/11 fecharam a janela
    assert len(lf) == 6 and lf["taxa_valor"].between(0, 1).all()
    nov = lf.iloc[-1]
    assert (nov["atrasos"], nov["titulos"]) == (11, 27)
    assert nov["taxa_valor"] == pytest.approx(0.4577, abs=0.001)
    prev = lf.iloc[:-1]
    assert prev["valor_grave"].sum() / prev["valor"].sum() == pytest.approx(0.2329, abs=0.001)


def test_estoque_vencido_fecha_com_o_saldo_de_hoje(carteira):
    df, ref = carteira
    s = overdue_stock(df, ref)
    assert list(s["rotulo"]) == ["jun/26", "jul/26", "ago/26", "set/26", "out/26", "nov/26"]
    # a foto da data de referência tem que bater com o saldo vencido do painel
    assert s["saldo_vencido"].iloc[-1] == pytest.approx(kpis(df, ref)["saldo_vencido"])
    assert s["titulos"].iloc[-1] == 25
    assert s["saldo_vencido"].iloc[1:].is_monotonic_increasing  # subiu todo mês desde julho
    assert s["saldo_vencido"].iloc[1] == pytest.approx(17_806, abs=1)


def test_pagamentos_parciais_seguem_com_saldo(carteira):
    df, _ = carteira
    p = partials(df)
    assert p["titulos"] == 6
    assert p["valor"] - p["pago"] == pytest.approx(p["saldo"])
    assert p["saldo"] == pytest.approx(9_201.50)


def test_recorrencia_concentra_os_atrasos(carteira):
    df, ref = carteira
    rec = recurrence(df, ref)
    assert len(rec) == 44
    assert rec["recorrente"].sum() == 14
    assert rec.loc[rec["recorrente"], "atrasos"].sum() / rec["atrasos"].sum() == pytest.approx(49 / 55)
    assert (rec["atrasos"] == 0).sum() == 24
    assert rec["saldo_vencido"].sum() == pytest.approx(kpis(df, ref)["saldo_vencido"])


def test_recuperacao_dos_atrasos_antigos(carteira):
    df, ref = carteira
    rv = recovery(df, ref)
    assert rv["titulos"] == 34
    assert rv["pct_recebido"] == pytest.approx(125_575.85 / 146_570.85)
    assert rv["dias_mediana"] == 27
    assert rv["saldo_risco_perda"] == pytest.approx(20_995.0)


def test_tres_conclusoes_com_numero_e_frase(carteira):
    df, ref = carteira
    c = conclusions(df, ref)
    assert [x["numero"] for x in c] == ["46%", "89%", "86%"]
    assert c[0]["titulo"] == "O atraso quase dobrou em novembro"
    assert all(x["frase"] and x["titulo"] for x in c)


def test_responsaveis_dividem_os_recorrentes(carteira):
    df, ref = carteira
    bo = by_owner(df, ref).set_index("responsavel")
    assert bo["clientes_recorrentes"].sum() == 14
    assert bo.loc["Carla", "taxa"] == pytest.approx(0.118, abs=0.001)


def test_status_divergente(carteira):
    df, _ = carteira
    table, divergent = status_check(df)
    assert len(divergent) == 5
    assert table.loc["Em aberto", "Quitado"] == 5


def test_contas_nao_quebram_com_parte_da_carteira(carteira):
    df, ref = carteira
    for owner in df["responsavel"].unique():
        part = df[df["responsavel"] == owner]
        assert kpis(part, ref)["saldo_vencido"] >= 0
        assert isinstance(like_for_like(part, ref), pd.DataFrame)
        assert len(conclusions(part, ref)) == 3
