"""Aba 2 · Classificador de risco de atraso (interativo).

Fila preventiva dos boletos de dezembro, ficha de cada cliente, simulador e, recolhido, como o
modelo foi validado.
"""

from __future__ import annotations

import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from client import ApiError
from painel import GRACE_DAYS
from ui import (
    INK, INK_2, INK_3, LATE, LINE_STRONG, ORANGE, PAID_OK, PLOT_CONFIG, RISK_ORDER, UPCOMING,
    brl, brl_k, dt, footer, get_client, get_clients, get_portfolio, hero, kpis as kpi_row, money, note, pct,
    require_api, risk_pill, section, swatch,
)

ACTIONS = {
    "alto": "contato humano",
    "médio": "lembrete reforçado",
    "baixo": "régua automática",
}
ACTIONS_LONG = {
    "alto": "ligação ou contato do responsável antes do vencimento",
    "médio": "lembrete reforçado por e-mail e WhatsApp",
    "baixo": "régua automática padrão",
}

info = require_api()
df, ref = get_portfolio()
clients = pd.DataFrame(get_clients())
lift = {r["top_pct"]: r for r in info["lift"]}
lift_b = {r["top_pct"]: r for r in info["lift_baseline"]}
thr = info["threshold"]

hero(
    "classificador de risco · boletos de dezembro",
    "Quem vai <em>atrasar</em> o próximo boleto?",
    f"Para cada boleto, o modelo estima a chance de ele não ser pago até {GRACE_DAYS} dias após o vencimento, "
    "usando só o histórico de pagamento do cliente. A previsão sai 5 dias antes do vencimento, a tempo de a "
    "cobrança agir.",
)

# ------------------------------------------------------------ dados de dezembro
up = df[df["situacao"] == "A vencer"].copy()
up = up.merge(clients[["cnpj", "motivos"]], on="cnpj", how="left")
up["classe"] = up["classe_risco_cliente"]
up["valor_em_risco"] = up["prob_atraso"] * up["saldo"]
up["acao"] = up["classe"].map(ACTIONS)
up["motivo"] = up["motivos"].map(lambda m: " · ".join(r["label"] for r in m) if isinstance(m, list) and m else "—")
up = up.sort_values(["prob_atraso", "saldo"], ascending=False)
high = up[up["classe"] == "alto"]

kpi_row([
    ("a vencer em dezembro", brl_k(up["saldo"].sum()), f"{len(up)} boletos de {up['cnpj'].nunique()} clientes", False),
    ("risco alto", f"{len(high)} boletos", f"{brl_k(high['saldo'].sum())}: pedem contato humano", True),
    ("atraso esperado", brl_k(up["valor_em_risco"].sum()), "soma de probabilidade × valor", False),
    ("acerto na validação", f"{lift[30]['late_captured_pct']:.0f}%",
     f"dos atrasos estavam nos 30% de maior risco (regra simples: {lift_b[30]['late_captured_pct']:.0f}%)", False),
])

# ------------------------------------------------------------ fila preventiva
section("fila preventiva · dezembro", "Do maior <em>risco</em> para o menor",
        "Cada boleto com a probabilidade de atraso, a classe do cliente, a ação sugerida e o que mais pesou na "
        "previsão. Filtre pela classe e baixe a fila.")
counts = up.groupby("classe").agg(n=("id", "size"), saldo=("saldo", "sum"))
st.markdown("<div style='display:flex;flex-wrap:wrap;gap:10px 26px;margin-bottom:6px'>" + "".join(
    f"<div>{risk_pill(c)} <span class='av-note' style='font-size:14px'>&nbsp;{int(counts.loc[c, 'n']) if c in counts.index else 0} "
    f"boletos · {ACTIONS_LONG[c]}</span></div>" for c in RISK_ORDER) + "</div>", unsafe_allow_html=True)
picked = st.pills("classes", RISK_ORDER, selection_mode="multi", default=RISK_ORDER, label_visibility="collapsed")
view = up[up["classe"].isin(picked or RISK_ORDER)].copy()
view.insert(0, "fila", range(1, len(view) + 1))
view["vencimento_fmt"] = view["vencimento"].dt.strftime("%d/%m")
view["prob_pct"] = view["prob_atraso"] * 100
st.dataframe(
    money(view[["fila", "cliente", "vencimento_fmt", "saldo", "prob_pct", "classe", "acao", "motivo"]], ["saldo"], 0),
    hide_index=True, use_container_width=True, height=430,
    column_config={
        "fila": st.column_config.NumberColumn("#", width=40), "cliente": st.column_config.TextColumn("cliente", width=230),
        "vencimento_fmt": st.column_config.TextColumn("vence", width=60), "saldo": st.column_config.TextColumn("valor", width=90),
        "prob_pct": st.column_config.ProgressColumn("prob. de atraso", format="%.0f%%", min_value=0, max_value=100, width=150),
        "classe": st.column_config.TextColumn("risco", width=60), "acao": st.column_config.TextColumn("ação", width=140),
        "motivo": st.column_config.TextColumn("o que mais pesou", width=420),
    },
)
st.download_button(
    "Baixar fila preventiva (CSV)",
    view.drop(columns=["motivos", "vencimento_fmt", "prob_pct"]).to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
    file_name="fila_preventiva_dezembro.csv", mime="text/csv", type="primary",
)

# ------------------------------------------------------------ ficha do cliente
section("ficha do cliente", "Por que esse <em>risco</em>?",
        "Escolha um cliente para ver a probabilidade do próximo boleto, o que puxa o risco e o histórico de pagamento.")
name = st.selectbox("cliente", clients["cliente"].tolist(), index=0)
c = clients[clients["cliente"] == name].iloc[0]
hist = df[df["cnpj"] == c["cnpj"]].sort_values("vencimento")

col_card, col_hist = st.columns([1, 1.6], gap="large")
with col_card:
    st.markdown(
        f"{risk_pill(c['classe_risco'])}"
        f"<div style='font:800 56px/1 Nunito,sans-serif;letter-spacing:-.03em;margin:16px 0 8px;color:{INK}'>"
        f"{c['prob_atraso']:.0%}</div>"
        f"<div class='av-note' style='font-size:15px'>de chance de o boleto {html.escape(c['proximo_titulo'])} "
        f"({brl(c['valor_proximo'])}, vence {dt(c['proximo_vencimento'])}) não ser pago em {GRACE_DAYS} dias.</div>",
        unsafe_allow_html=True,
    )
    st.write("")
    st.markdown("<span class='av-eyebrow'>o que puxa o risco para cima</span>", unsafe_allow_html=True)
    if c["motivos"]:
        st.markdown("".join(f"<div class='av-reason'><span>{html.escape(m['label'])}</span><b>+{m['contribution']:.2f}</b></div>"
                            for m in c["motivos"]), unsafe_allow_html=True)
        note("Número = quanto a variável soma no log-odds do modelo (quanto maior, mais pesa).", 12.5)
    else:
        note("Nenhum sinal de risco no histórico: o cliente paga em dia.", 14)
    st.write("")
    note(f"<b>Histórico até {ref:%d/%m}:</b> {int(c['titulos_anteriores'])} títulos vencidos, "
         f"{pct(c['pct_titulos_atrasados'], 0)} pagos com atraso, maior atraso de {c['atraso_maximo_dias']:.0f} dias, "
         f"último de {c['atraso_ultimo_dias']:.0f} dias, {int(c['titulos_em_aberto'])} em aberto "
         f"({brl(c['saldo_em_aberto'])}). Responsável: {html.escape(c['responsavel'])}.", 14)

with col_hist:
    st.markdown("<span class='av-eyebrow'>histórico de pagamento · dias de atraso por boleto</span>", unsafe_allow_html=True)
    h = hist.copy()
    h["dias"] = h["atraso_pagamento_dias"].where(h["dt_pagamento"].notna(), h["dias_vencido"]).fillna(0).clip(lower=0)
    color, pattern = [], []
    for _, r in h.iterrows():
        late = r["situacao"] == "Vencido" or r["dias"] > GRACE_DAYS or r["tipo_pagamento"] == "Parcial"
        color.append(UPCOMING if r["situacao"] == "A vencer" else LATE if late else PAID_OK)
        pattern.append("/" if r["situacao"] == "Vencido" else "")
    status_txt = [
        "a vencer" if r["situacao"] == "A vencer" else
        f"em aberto há {r['dias']:.0f} d" if r["situacao"] == "Vencido" else
        "parcial" if r["tipo_pagamento"] == "Parcial" else
        "em dia" if r["dias"] == 0 else f"pago com {r['dias']:.0f} d"
        for _, r in h.iterrows()
    ]
    fig = go.Figure(go.Bar(
        x=h["vencimento"].dt.strftime("%d/%m"), y=h["dias"],
        marker=dict(color=color, line=dict(width=0), cornerradius=3,
                    pattern=dict(shape=pattern, fillmode="overlay", fgcolor="#FFFFFF", size=7, solidity=0.35)),
        text=status_txt, textposition="outside", textfont=dict(size=12, color=INK_2), constraintext="none",
        cliponaxis=False,
        customdata=h[["id", "valor", "saldo"]],
        hovertemplate="%{customdata[0]} · vence %{x}<br>valor: R$ %{customdata[1]:,.0f} · saldo: R$ %{customdata[2]:,.0f}"
                      "<extra></extra>",
    ))
    fig.add_hline(y=GRACE_DAYS, line=dict(color=INK_3, width=1, dash="dot"), annotation_text=f"{GRACE_DAYS} dias",
                  annotation_font=dict(size=11.5, color=INK_3))
    fig.update_layout(height=340, bargap=0.35, xaxis=dict(title="vencimento", type="category"),
                      yaxis=dict(title="dias de atraso", range=[0, max(h["dias"].max() * 1.3, 25)]))
    st.plotly_chart(fig, use_container_width=True, config=PLOT_CONFIG)
    note(f"{swatch(PAID_OK, 'pago em até 15 dias')} &nbsp;&nbsp; {swatch(LATE, 'pago com +15 dias ou em parte')} "
         f"&nbsp;&nbsp; {swatch(LATE, 'vencido em aberto (hachurado)')} &nbsp;&nbsp; {swatch(UPCOMING, 'a vencer')}", 13)

# ------------------------------------------------------------ simulador
section("simulador", "E se o cliente <em>atrasar</em> mais?",
        "Monte o histórico de um cliente (ou parta de um perfil pronto) e veja a previsão na hora. Cada cálculo "
        "é uma chamada à API do modelo.")
PRESETS = {
    "pontual": dict(valor_titulo=4500.0, dia_vencimento=10, titulos_anteriores=6, pct_titulos_atrasados=0.0,
                    atraso_maximo_dias=0, atraso_ultimo_dias=0, titulos_em_aberto=0, saldo_em_aberto=0.0),
    "atrasa às vezes": dict(valor_titulo=4500.0, dia_vencimento=10, titulos_anteriores=6, pct_titulos_atrasados=0.33,
                            atraso_maximo_dias=8, atraso_ultimo_dias=3, titulos_em_aberto=0, saldo_em_aberto=0.0),
    "um ciclo atrás": dict(valor_titulo=4900.0, dia_vencimento=20, titulos_anteriores=6, pct_titulos_atrasados=1.0,
                           atraso_maximo_dias=35, atraso_ultimo_dias=20, titulos_em_aberto=1, saldo_em_aberto=4900.0),
    "cliente novo": dict(valor_titulo=4500.0, dia_vencimento=10, titulos_anteriores=0, pct_titulos_atrasados=0.0,
                         atraso_maximo_dias=0, atraso_ultimo_dias=0, titulos_em_aberto=0, saldo_em_aberto=0.0),
}
preset = st.segmented_control("perfil pronto", list(PRESETS), default="um ciclo atrás")
base = PRESETS[preset or "um ciclo atrás"]

form_col, out_col = st.columns([1.25, 1], gap="large")
with form_col:
    with st.form("titulo"):
        a, b = st.columns(2)
        valor = a.number_input("valor do boleto (R$)", min_value=1.0, max_value=1_000_000.0,
                               value=float(base["valor_titulo"]), step=100.0)
        dia = b.selectbox("dia do vencimento", [5, 10, 15, 20, 25], index=[5, 10, 15, 20, 25].index(base["dia_vencimento"]))
        a, b = st.columns(2)
        anteriores = a.number_input("boletos que já venceram (0 = cliente novo)", 0, 600, int(base["titulos_anteriores"]))
        pct_atr = b.slider("% desses pagos com atraso", 0, 100, int(round(base["pct_titulos_atrasados"] * 100)), step=5)
        a, b = st.columns(2)
        max_atr = a.number_input("maior atraso (dias)", 0, 3650, int(base["atraso_maximo_dias"]))
        ult_atr = b.number_input("atraso do último boleto (dias)", 0, 3650, int(base["atraso_ultimo_dias"]))
        a, b = st.columns(2)
        abertos = a.number_input("boletos vencidos em aberto", 0, 600, int(base["titulos_em_aberto"]))
        saldo = b.number_input("saldo vencido em aberto (R$)", 0.0, 100_000_000.0, float(base["saldo_em_aberto"]), step=100.0)
        st.form_submit_button("Calcular risco", type="primary", use_container_width=True)

payload = dict(valor_titulo=valor, dia_vencimento=int(dia), titulos_anteriores=int(anteriores),
               pct_titulos_atrasados=pct_atr / 100, atraso_maximo_dias=float(max_atr),
               atraso_ultimo_dias=float(ult_atr), titulos_em_aberto=int(abertos), saldo_em_aberto=float(saldo))

with out_col:
    try:
        res = get_client().predict(payload)
    except ApiError as exc:
        res = None
        st.error(str(exc))
        note("A API confere a coerência do histórico: cliente novo não tem atraso, o último atraso não passa do "
             "maior, e boleto em aberto vem com saldo (e vice-versa).", 13)
    if res:
        st.markdown(
            f"<span class='av-eyebrow'>resultado</span>{risk_pill(res['risk_class'])}"
            f"<div style='font:800 64px/1 Nunito,sans-serif;letter-spacing:-.03em;margin:16px 0 8px;color:{INK}'>"
            f"{res['probability']:.0%}</div>"
            f"<div class='av-note' style='font-size:15px'>de chance de não ser pago até {GRACE_DAYS} dias após o "
            f"vencimento. O risco alto começa em {res['threshold']:.0%}.</div>",
            unsafe_allow_html=True,
        )
        st.write("")
        st.markdown("<span class='av-eyebrow'>o que puxa o risco para cima</span>", unsafe_allow_html=True)
        if res["reasons"]:
            st.markdown("".join(f"<div class='av-reason'><span>{html.escape(m['label'])}</span>"
                                f"<b>+{m['contribution']:.2f}</b></div>" for m in res["reasons"]), unsafe_allow_html=True)
        else:
            note("Nada relevante: o histórico não mostra sinais de atraso.", 14)

if res and anteriores > 0:
    days = list(range(0, 61, 5))
    scenarios = [{**payload, "atraso_ultimo_dias": float(d), "atraso_maximo_dias": float(max(max_atr, d)),
                  "pct_titulos_atrasados": max(pct_atr / 100, (1 / anteriores) if d > 0 else 0)} for d in days]
    try:
        curve = get_client().predict_many(scenarios)
    except ApiError:
        curve = []
    if curve:
        st.markdown("<span class='av-eyebrow' style='margin-top:18px'>e se o último boleto atrasasse mais?</span>",
                    unsafe_allow_html=True)
        fig = go.Figure(go.Scatter(
            x=days, y=[p["probability"] * 100 for p in curve], mode="lines+markers",
            line=dict(color=ORANGE, width=2.5), marker=dict(size=9, color=ORANGE, line=dict(color="#fff", width=2)),
            hovertemplate="último atraso de %{x} dias → %{y:.0f}%<extra></extra>",
        ))
        fig.add_hline(y=thr * 100, line=dict(color=INK_3, width=1, dash="dot"), annotation_text="início do risco alto",
                      annotation_font=dict(size=12, color=INK_2))
        fig.add_vline(x=ult_atr, line=dict(color=LINE_STRONG, width=1.5), annotation_text="valor atual",
                      annotation_font=dict(size=12, color=INK_2))
        fig.update_layout(height=300, xaxis=dict(title="atraso do último boleto (dias)"),
                          yaxis=dict(title="prob. de atraso", ticksuffix="%", range=[0, 100]))
        st.plotly_chart(fig, use_container_width=True, config=PLOT_CONFIG)

# ------------------------------------------------------------ validação
st.write("")
with st.expander("Como o modelo foi validado"):
    m, mb = info["metrics_test"], info["metrics_test_baseline"]
    oot, ootb = info["metrics_oot"], info["metrics_oot_baseline"]
    ds = info["dataset"]
    br = lambda x, d=2: f"{x:.{d}f}".replace(".", ",")  # noqa: E731
    note(f"<b>Sem olhar o futuro.</b> Para cada mês, o modelo treinou só com os boletos cujo desfecho já era "
         f"conhecido antes dele e previu o mês. Agosto a outubro escolheram o modelo e o corte; novembro ficou "
         f"guardado como teste. Sempre comparo com uma <b>regra simples</b> (\"já atrasou ou tem boleto em aberto\"), "
         "porque o modelo só se justifica se ganhar dela.", 14)
    v1, v2 = st.columns(2, gap="large")
    with v1:
        lifts = info["lift"]
        x = [0] + [r["top_pct"] for r in lifts]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=[0, 100], y=[0, 100], mode="lines", name="ordem aleatória",
                                 line=dict(color=LINE_STRONG, dash="dot", width=1.5), hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=x, y=[0] + [r["late_captured_pct"] for r in info["lift_baseline"]], mode="lines",
                                 name="regra simples", line=dict(color=INK_3, width=2),
                                 hovertemplate="regra: %{x}% → %{y:.0f}% dos atrasos<extra></extra>"))
        fig.add_trace(go.Scatter(x=x, y=[0] + [r["late_captured_pct"] for r in lifts], mode="lines+markers",
                                 name="modelo", line=dict(color=ORANGE, width=2.5), marker=dict(size=7),
                                 hovertemplate="modelo: %{x}% → %{y:.0f}% dos atrasos<extra></extra>"))
        fig.update_layout(height=320, title=dict(text="Atrasos encontrados olhando os de maior risco primeiro",
                                                 font=dict(size=14, color=INK, family="Nunito")),
                          legend=dict(orientation="h", y=-0.25, x=0),
                          xaxis=dict(title="% dos boletos olhados", ticksuffix="%", range=[0, 100]),
                          yaxis=dict(title="% dos atrasos graves", ticksuffix="%", range=[0, 103]))
        st.plotly_chart(fig, use_container_width=True, config=PLOT_CONFIG)
    with v2:
        bt = info["backtest"]
        months = {"08": "ago", "09": "set", "10": "out", "11": "nov"}
        fig = go.Figure()
        for key, name_, col in [("regra_historico", "regra simples", INK_3), ("logistic_regression", "modelo", ORANGE)]:
            fig.add_trace(go.Bar(x=[months.get(f["month"][5:7], f["month"]) for f in bt], y=[f[f"auc_{key}"] for f in bt],
                                 name=name_, marker=dict(color=col, line=dict(color="#fff", width=2), cornerradius=3),
                                 hovertemplate=f"{name_} · %{{x}}: AUC %{{y:.2f}}<extra></extra>"))
        fig.update_layout(barmode="group", height=320, bargap=0.3,
                          title=dict(text="ROC-AUC mês a mês (1 = perfeito, 0,5 = sorteio)",
                                     font=dict(size=14, color=INK, family="Nunito")),
                          legend=dict(orientation="h", y=-0.25, x=0), yaxis=dict(range=[0.5, 1.0]))
        st.plotly_chart(fig, use_container_width=True, config=PLOT_CONFIG)
    wins = sum(f["auc_logistic_regression"] > f["auc_regra_historico"] for f in bt)
    note(f"<b>Resultado.</b> No teste (novembro, {m['n']} boletos), ROC-AUC {br(m['roc_auc'])} contra {br(mb['roc_auc'])} "
         f"da regra simples. Juntando todas as previsões fora do tempo (ago–nov, {oot['n']} boletos): "
         f"{br(oot['roc_auc'])} contra {br(ootb['roc_auc'])}, e o modelo ganha em {wins} de {len(bt)} meses. Os "
         f"intervalos de confiança se sobrepõem: o ganho é consistente, mas a base é pequena ({ds['labeled']} "
         f"boletos com desfecho, {ds['clients']} clientes).", 14)
    note(f"<b>Modelo.</b> Regressão logística, escolhida contra gradient boosting e a regra simples pela PR-AUC na "
         f"validação. Variáveis: % de boletos pagos com atraso, maior atraso, atraso do último boleto, boletos e "
         f"saldo vencidos em aberto, cliente novo, valor e dia do vencimento. Risco alto a partir de "
         f"{pct(thr, 1)} (melhor F1 na validação), médio a partir da metade disso. É uma ferramenta para "
         "priorizar a cobrança, não para conceder crédito.", 14)

footer()
