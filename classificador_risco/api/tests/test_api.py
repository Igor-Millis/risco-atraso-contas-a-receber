"""Testes da API: endpoints, validação, limites do lote e sanidade do modelo."""

from __future__ import annotations


# ----------------------------------------------------------------- infra
def test_health(client):
    r = client.get("/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["model_loaded"] is True
    assert body["reference_date"] == "2026-11-30"


def test_headers_de_rastreio(client):
    r = client.get("/v1/health", headers={"X-Request-ID": "abc123"})
    assert r.headers["X-Request-ID"] == "abc123"
    assert float(r.headers["X-Process-Time-ms"]) >= 0


def test_model_info(client):
    info = client.get("/v1/model/info").json()
    for key in ["threshold", "metrics_test", "backtest", "lift", "calibration", "feature_schema"]:
        assert key in info
    assert 0 < info["threshold"] < 1


# --------------------------------------------------------------- carteira
def test_carteira_completa_e_filtrada(client):
    full = client.get("/v1/carteira").json()
    assert full["data_referencia"] == "2026-11-30"
    assert len(full["titulos"]) == 304
    vencidos = client.get("/v1/carteira", params={"situacao": "Vencido"}).json()["titulos"]
    assert vencidos and all(t["situacao"] == "Vencido" for t in vencidos)
    # regra do enunciado: saldo = valor - valor pago
    for t in full["titulos"]:
        assert abs(t["saldo"] - (t["valor"] - (t["valor_pago"] or 0))) < 0.01


def test_clientes(client):
    clientes = client.get("/v1/clientes").json()
    assert len(clientes) == 44
    altos = client.get("/v1/clientes", params={"classe": "alto"}).json()
    assert altos and all(c["classe_risco"] == "alto" for c in altos)


def test_score_da_carteira_bate_com_o_predict(client):
    """O mesmo cliente tem que receber o mesmo risco pelos dois caminhos."""
    c = client.get("/v1/clientes").json()[0]
    body = {
        "valor_titulo": c["valor_proximo"], "dia_vencimento": int(c["proximo_vencimento"][-2:]),
        **{k: c[k] for k in ["titulos_anteriores", "pct_titulos_atrasados", "atraso_maximo_dias",
                             "atraso_ultimo_dias", "titulos_em_aberto", "saldo_em_aberto"]},
    }
    p = client.post("/v1/predict", json=body).json()
    assert abs(p["probability"] - c["prob_atraso"]) < 1e-3
    assert p["risk_class"] == c["classe_risco"]


# --------------------------------------------------------------- predição
def test_predict_ok(client, titulo):
    r = client.post("/v1/predict", json=titulo)
    assert r.status_code == 200
    body = r.json()
    assert 0 <= body["probability"] <= 1
    assert body["risk_class"] in {"alto", "médio", "baixo"}
    assert body["late"] == (body["probability"] >= body["threshold"])


def test_historico_ruim_tem_mais_risco_que_bom_pagador(client, titulo, bom_pagador):
    ruim = client.post("/v1/predict", json=titulo).json()
    bom = client.post("/v1/predict", json=bom_pagador).json()
    assert ruim["probability"] > bom["probability"]
    assert ruim["risk_class"] == "alto" and bom["risk_class"] == "baixo"
    assert ruim["reasons"], "um cliente de alto risco precisa vir com motivos"


def test_mais_atraso_nunca_baixa_o_risco(client, bom_pagador):
    probs = []
    for dias in [0, 10, 30, 60]:
        body = {**bom_pagador, "pct_titulos_atrasados": 0.5 if dias else 0,
                "atraso_maximo_dias": dias, "atraso_ultimo_dias": dias}
        probs.append(client.post("/v1/predict", json=body).json()["probability"])
    assert probs == sorted(probs)


def test_cliente_novo(client):
    novo = {"valor_titulo": 3000, "dia_vencimento": 10, "titulos_anteriores": 0, "pct_titulos_atrasados": 0,
            "atraso_maximo_dias": 0, "atraso_ultimo_dias": 0, "titulos_em_aberto": 0, "saldo_em_aberto": 0}
    r = client.post("/v1/predict", json=novo)
    assert r.status_code == 200
    assert any(m["feature"] == "sem_historico" for m in r.json()["reasons"])


# --------------------------------------------------------------- validação
def test_campo_fora_da_faixa(client, titulo):
    r = client.post("/v1/predict", json={**titulo, "pct_titulos_atrasados": 1.5})
    assert r.status_code == 422
    assert any(e["field"] == "pct_titulos_atrasados" for e in r.json()["errors"])


def test_campo_desconhecido(client, titulo):
    r = client.post("/v1/predict", json={**titulo, "responsavel": "Carla"})
    assert r.status_code == 422


def test_campo_faltando(client, titulo):
    titulo.pop("valor_titulo")
    assert client.post("/v1/predict", json=titulo).status_code == 422


def test_historico_incoerente(client, titulo):
    # cliente "novo" com atraso no histórico
    r = client.post("/v1/predict", json={**titulo, "titulos_anteriores": 0})
    assert r.status_code == 422
    assert "sem títulos anteriores" in r.json()["errors"][0]["message"]
    # último atraso maior que o maior atraso
    r = client.post("/v1/predict", json={**titulo, "atraso_ultimo_dias": 100})
    assert r.status_code == 422
    # título em aberto sem saldo
    r = client.post("/v1/predict", json={**titulo, "saldo_em_aberto": 0})
    assert r.status_code == 422


# -------------------------------------------------------------------- lote
def test_batch_mantem_ordem_e_resume(client, titulo, bom_pagador):
    r = client.post("/v1/predict/batch", json={"titulos": [titulo, bom_pagador, titulo]})
    assert r.status_code == 200
    body = r.json()
    p = [x["probability"] for x in body["predictions"]]
    assert p[0] == p[2] and p[0] > p[1]
    assert body["summary"]["total"] == 3
    assert sum(body["summary"]["by_class"].values()) == 3


def test_batch_vazio_e_grande_demais(client, titulo):
    assert client.post("/v1/predict/batch", json={"titulos": []}).status_code == 422
    assert client.post("/v1/predict/batch", json={"titulos": [titulo] * 1001}).status_code == 422
