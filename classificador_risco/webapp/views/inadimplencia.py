"""Aba 1 · Painel de inadimplência (Task 1).

Organizado pelas três conclusões para a diretoria: cada uma tem um card no topo e, mais abaixo,
o gráfico que a sustenta.
"""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from painel import (
    GRACE_DAYS, LOSS_DAYS, MONTHS_FULL, aging, by_owner, conclusions, concentration, kpis, like_for_like, overdue,
    overdue_stock, partials, recovery, recurrence, status_check,
)
from ui import (
    AGING_RAMP, INK, INK_2, INK_3, LINE_STRONG, ORANGE, ORANGE_TEXT, PLOT_CONFIG, box, brl, brl_k,
    conclusion_cards, dt, footer, get_portfolio, hero, kpis as kpi_row, money, note, pct, premises, require_api,
    section,
)

require_api()
df, ref = get_portfolio()
k = kpis(df, ref)
concl = conclusions(df, ref)
first_month = MONTHS_FULL[k["primeiro_vencimento"].month - 1]
# "O atraso quase dobrou em novembro" -> "quase dobrou" vira o destaque do título
trend = concl[0]["titulo"].removeprefix("O atraso ") if concl else ""
verb, _, month = trend.rpartition(" em ")

hero(
    f"contas a receber · posição em {ref:%d/%m/%Y}",
    f"{brl_k(k['saldo_vencido'])} vencidos, e o atraso <em>{verb}</em> em {month}" if verb else
    f"{brl_k(k['saldo_vencido'])} <em>vencidos</em>",
    f"São {k['titulos_vencidos']} títulos de {k['clientes_inadimplentes']} dos {k['clientes_total']} clientes, "
    f"{pct(k['taxa_inadimplencia'])} de tudo o que venceu desde {first_month}. Abaixo, três conclusões para a "
    "diretoria financeira e os gráficos que as sustentam.",
)

kpi_row([
    ("saldo vencido", brl_k(k["saldo_vencido"]), f"{k['titulos_vencidos']} títulos em aberto", True),
    ("taxa de inadimplência", pct(k["taxa_inadimplencia"]), f"do valor vencido ({brl_k(k['carteira_vencida'])})", False),
    (f"vencido há +{LOSS_DAYS} dias", brl_k(k["saldo_risco_perda"]), "onde mora o risco de perda", False),
    ("atraso médio", f"{k['atraso_medio_ponderado']:.0f} dias", "ponderado pelo saldo vencido", False),
    ("a vencer em dezembro", brl_k(k["saldo_a_vencer"]), f"{k['titulos_a_vencer']} títulos · ver o classificador", False),
])

pt = partials(df)
_, divergent = status_check(df)
premises([
    ("Data de referência", f"{ref:%d/%m/%Y}. Tudo é calculado como se fosse esse dia."),
    ("Saldo", "valor − valor pago. Título pago em parte continua com saldo "
              f"({pt['titulos']} títulos, {brl_k(pt['saldo'])} ainda em aberto)."),
    ("Vencido", f"vencimento antes de {ref:%d/%m} e saldo maior que zero."),
    ("Taxa de inadimplência", f"saldo vencido ÷ valor de tudo o que já venceu ({brl_k(k['carteira_vencida'])}, "
                              f"desde {first_month})."),
    ("Atraso grave", f"título não quitado integralmente até {GRACE_DAYS} dias após o vencimento."),
    ("Base", f"limpa em R antes do painel. A situação de cada título foi recalculada pela regra do saldo: "
             f"{len(divergent)} estavam com o status errado na planilha (detalhes no fim da página)."),
])

section("três conclusões para a diretoria financeira", "O que os números <em>dizem</em>")
conclusion_cards(concl)

# ------------------------------------------------------------ 01 · tendência
c1 = concl[0]
lf = like_for_like(df, ref)
cut = lf.attrs["dia_corte"]
stock = overdue_stock(df, ref)
# início da sequência de altas que termina na data de referência
rise = len(stock) - 1
while rise > 0 and stock["saldo_vencido"].iloc[rise - 1] < stock["saldo_vencido"].iloc[rise]:
    rise -= 1
s_first, s_last = stock.iloc[0], stock.iloc[-1]
section("01 · tendência", f"{c1['titulo']}",
        "Dois jeitos de ver a mesma piora: quanto estava vencido e em aberto no fim de cada mês, e quanto de "
        f"cada mês de vencimento não foi pago em {GRACE_DAYS} dias.")
col_a, col_b = st.columns(2, gap="large")
with col_a:
    st.markdown("<span class='av-eyebrow'>saldo vencido em aberto no fim de cada mês</span>", unsafe_allow_html=True)
    last = len(stock) - 1
    fig = go.Figure(go.Bar(
        x=stock["rotulo"], y=stock["saldo_vencido"],
        marker=dict(color=[ORANGE if i == last else LINE_STRONG for i in range(len(stock))], line=dict(width=0),
                    cornerradius=4),
        text=[brl_k(v) for v in stock["saldo_vencido"]], textposition="outside",
        textfont=dict(size=12.5, color=INK, family="Nunito"), constraintext="none", cliponaxis=False,
        customdata=stock[["taxa", "titulos"]],
        hovertemplate="fim de %{x}: R$ %{y:,.0f} vencidos em aberto<br>%{customdata[0]:.1%} do que já tinha vencido"
                      " · %{customdata[1]} títulos<extra></extra>",
    ))
    # cada barra já tem o valor escrito: o eixo em "120k" só atrapalharia
    fig.update_layout(height=320, bargap=0.38, yaxis=dict(title=None, showticklabels=False,
                                                          range=[0, stock["saldo_vencido"].max() * 1.22]),
                      xaxis=dict(title=None), margin=dict(t=20, b=30, l=10, r=10))
    st.plotly_chart(fig, use_container_width=True, config=PLOT_CONFIG)
    note(f"<b>Subiu todo mês desde {MONTHS_FULL[stock['data'].iloc[rise].month - 1]}</b> e chegou a "
         f"{brl_k(s_last['saldo_vencido'])} ({pct(s_last['taxa'])} de tudo o que já venceu), "
         f"{s_last['saldo_vencido'] / s_first['saldo_vencido']:.1f}".replace(".", ",") +
         f" vezes o de {MONTHS_FULL[s_first['data'].month - 1]}. Quem atrasa costuma pagar, mas os atrasos novos "
         "entram mais rápido do que os antigos são recebidos.", 13.5)
with col_b:
    st.markdown(f"<span class='av-eyebrow'>% do valor não pago em {GRACE_DAYS} dias · vencimentos de 1 a {cut}</span>",
                unsafe_allow_html=True)
    last = len(lf) - 1
    fig = go.Figure(go.Bar(
        x=lf["rotulo"], y=lf["taxa_valor"] * 100,
        marker=dict(color=[ORANGE if i == last else LINE_STRONG for i in range(len(lf))], line=dict(width=0),
                    cornerradius=4),
        text=[f"{v:.0%}" for v in lf["taxa_valor"]], textposition="outside",
        textfont=dict(size=12.5, color=INK, family="Nunito"), constraintext="none", cliponaxis=False,
        customdata=lf[["valor_grave", "valor", "atrasos", "titulos"]],
        hovertemplate="%{x}: %{y:.0f}% do valor<br>R$ %{customdata[0]:,.0f} de R$ %{customdata[1]:,.0f}"
                      "<br>%{customdata[2]} de %{customdata[3]} títulos<extra></extra>",
    ))
    fig.add_hline(y=c1["base"] * 100, line=dict(color=INK_3, width=1.2, dash="dot"))
    fig.update_layout(height=320, bargap=0.38, yaxis=dict(title="% do valor", ticksuffix="%",
                      range=[0, max(lf["taxa_valor"].max() * 100 * 1.22, 10)]), xaxis=dict(title=None),
                      margin=dict(t=20, b=30, l=10, r=10))
    st.plotly_chart(fig, use_container_width=True, config=PLOT_CONFIG)
    lt = lf.iloc[-1]
    note(f"<b>{lt['taxa_valor']:.0%} em {lt['rotulo']}</b> ({brl_k(lt['valor_grave'])}, {int(lt['atrasos'])} de "
         f"{int(lt['titulos'])} títulos) contra {c1['base']:.0%} nos meses anteriores (linha pontilhada). Só os "
         f"vencimentos de 1 a {cut} entram em todos os meses: em {ref:%d/%m}, são os únicos de "
         f"{month or 'novembro'} com a janela de {GRACE_DAYS} dias fechada, e quem vence no começo do mês atrasa "
         "mais. Com tão poucos títulos, é um sinal forte, ainda não uma tendência confirmada.", 13.5)

# ------------------------------------------------------------ 02 · concentração
c2 = concl[1] if len(concl) > 1 else None
rec = recurrence(df, ref)
late = rec[rec["atrasos"] > 0].sort_values(["atrasos", "saldo_vencido"])
section("02 · concentração", c2["titulo"] if c2 else "Concentração",
        f"Atrasos graves por cliente, de {first_month} a {MONTHS_FULL[ref.month - 1]}. Em laranja, quem atrasou "
        f"duas vezes ou mais. Cada cliente teve de {rec['titulos'].min()} a {rec['titulos'].max()} títulos com a "
        f"janela de {GRACE_DAYS} dias fechada.")
col_chart, col_side = st.columns([1.5, 1], gap="large")
with col_chart:
    fig = go.Figure(go.Bar(
        y=late["cliente"], x=late["atrasos"], orientation="h",
        marker=dict(color=[ORANGE if r else LINE_STRONG for r in late["recorrente"]], line=dict(width=0), cornerradius=3),
        text=[f"{a} de {t}" + (f" · {brl_k(s)} vencido" if s else "")
              for a, t, s in zip(late["atrasos"], late["titulos"], late["saldo_vencido"])],
        textposition="outside", textfont=dict(size=12, color=INK_2),
        customdata=late[["responsavel", "saldo_vencido"]],
        hovertemplate="<b>%{y}</b><br>%{x} atrasos graves · responsável: %{customdata[0]}"
                      "<br>saldo vencido hoje: R$ %{customdata[1]:,.0f}<extra></extra>",
    ))
    fig.update_layout(height=max(360, 26 * len(late) + 60), bargap=0.32, margin=dict(t=10, b=40, l=10, r=10),
                      xaxis=dict(title="atrasos graves no período", range=[0, late["atrasos"].max() * 1.9],
                                 tickvals=list(range(0, int(late["atrasos"].max()) + 1))),
                      yaxis=dict(tickfont=dict(size=12.5, color=INK_2)))
    st.plotly_chart(fig, use_container_width=True, config=PLOT_CONFIG)
with col_side:
    if c2:
        box([
            ("clientes recorrentes", f"{c2['recorrentes']} de {len(rec)}"),
            ("saldo vencido deles", f"{brl_k(rec.loc[rec['recorrente'], 'saldo_vencido'].sum())}"),
            (f"nunca passaram de {GRACE_DAYS} dias", f"{c2['nunca']} clientes"),
        ], f"<span class='av-eyebrow'>dos atrasos graves</span><div class='big'>{c2['numero']}</div>"
           f"<div class='av-note' style='margin:6px 0 8px'>vieram dos clientes recorrentes</div>")
    st.write("")
    conc = concentration(df)
    if len(conc):
        n5 = min(5, len(conc))
        box([
            (f"{conc['cliente'].iloc[0]}", f"{conc['pct'].iloc[0]:.0%} · {brl_k(conc['saldo'].iloc[0])}"),
            (f"{n5} maiores devedores", f"{conc['pct'].head(n5).sum():.0%} · {brl_k(conc['saldo'].head(n5).sum())}"),
            ("clientes com saldo vencido", f"{len(conc)} de {k['clientes_total']}"),
        ], "<span class='av-eyebrow'>concentração do saldo vencido (R$)</span>")
    st.write("")
    bo = by_owner(df, ref).sort_values("saldo_vencido", ascending=False)
    st.markdown("<span class='av-eyebrow' style='margin-top:6px'>por responsável</span>", unsafe_allow_html=True)
    st.dataframe(
        money(bo[["responsavel", "clientes_recorrentes", "taxa", "saldo_vencido"]], ["saldo_vencido"], 0),
        hide_index=True, use_container_width=True,
        column_config={"responsavel": "responsável", "clientes_recorrentes": "recorrentes",
                       "taxa": st.column_config.NumberColumn("inadimplência", format="percent"),
                       "saldo_vencido": "saldo vencido"},
    )
    top = bo.iloc[0]
    note(f"A carteira de <b>{top['responsavel']}</b> tem {top['clientes_recorrentes']} dos {c2['recorrentes'] if c2 else 0} "
         f"recorrentes e {top['pct_saldo_vencido']:.0%} do saldo vencido. Cada cliente tem um só responsável, então "
         "os dados não separam o efeito da cobrança do efeito da carteira.", 13.5)

# ------------------------------------------------------------ 03 · recuperação
c3 = concl[2] if len(concl) > 2 else None
rv = recovery(df, ref)
ag = aging(df)
section("03 · recuperação", c3["titulo"] if c3 else "Recuperação",
        f"Saldo vencido hoje por tempo de atraso. Quem atrasa costuma pagar em cerca de um mês; o que passou de "
        f"{LOSS_DAYS} dias já saiu desse padrão e é onde está o risco de perda.")
col_chart, col_side = st.columns([1.5, 1], gap="large")
with col_chart:
    fig = go.Figure(go.Bar(
        y=ag["faixa"], x=ag["saldo"], orientation="h",
        marker=dict(color=AGING_RAMP, line=dict(width=0), cornerradius=3),
        text=[f"{brl_k(s)} · {int(n)} títulos" for s, n in zip(ag["saldo"], ag["titulos"])],
        textposition="outside", textfont=dict(size=12.5, color=INK_2),
        customdata=ag[["clientes", "pct_saldo"]],
        hovertemplate="%{y}: R$ %{x:,.0f}<br>%{customdata[1]:.0%} do saldo vencido · %{customdata[0]} clientes<extra></extra>",
    ))
    fig.add_hrect(y0=2.5, y1=4.5, fillcolor="#FEF1EA", line_width=0, layer="below")
    fig.add_annotation(x=ag["saldo"].max() * 1.62, y=3.5, text=f"<b>risco de perda</b><br>{brl_k(rv['saldo_risco_perda'])}",
                       showarrow=False, xanchor="right", font=dict(size=12.5, color=ORANGE_TEXT), align="right")
    fig.update_layout(height=320, bargap=0.3, margin=dict(t=10, b=40, l=10, r=10),
                      yaxis=dict(autorange="reversed", tickfont=dict(size=13, color=INK_2)),
                      xaxis=dict(title="saldo vencido (R$)", range=[0, ag["saldo"].max() * 1.65]))
    st.plotly_chart(fig, use_container_width=True, config=PLOT_CONFIG)
with col_side:
    box([
        ("valor que atrasou", brl_k(rv["valor"])),
        ("já recebido", brl_k(rv["recebido"])),
        ("títulos quitados", f"{rv['quitados']} de {rv['titulos']}"),
        ("atraso mediano de quem pagou", f"{rv['dias_mediana']:.0f} dias"),
    ], f"<span class='av-eyebrow'>atrasos graves de {MONTHS_FULL[rv['primeiro'].month - 1][:3]} a "
       f"{MONTHS_FULL[rv['ultimo'].month - 1][:3]}</span><div class='big'>{rv['pct_recebido']:.0%}</div>"
       f"<div class='av-note' style='margin:6px 0 8px'>do valor já voltou para o caixa</div>")
    st.write("")
    note(f"Para o caixa, o problema é mais de <b>prazo</b> que de perda: o dinheiro chega cerca de um mês depois. "
         f"A provisão deveria olhar para os {rv['titulos_risco_perda']} títulos acima de {LOSS_DAYS} dias "
         f"({brl_k(rv['saldo_risco_perda'])}).", 13.5)
    pt = partials(df)
    if pt["titulos"]:
        st.write("")
        note(f"<b>Pagamentos parciais:</b> {pt['titulos']} títulos ({brl_k(pt['valor'])}) foram pagos só em parte "
             f"({brl_k(pt['pago'])}). Pela regra do saldo, os {brl_k(pt['saldo'])} que faltam seguem vencidos e "
             "entram em todas as contas acima.", 13.5)

# ------------------------------------------------------------ títulos vencidos
section("títulos vencidos", "A lista para <em>cobrar agora</em>",
        "Do maior saldo para o menor. O risco do cliente vem do classificador (aba ao lado).")
od = overdue(df).sort_values(["saldo", "dias_vencido"], ascending=False).copy()
od["vencimento_fmt"] = od["vencimento"].map(dt)
st.dataframe(
    money(od[["id", "cliente", "vencimento_fmt", "saldo", "dias_vencido", "faixa_aging", "tipo_pagamento",
              "classe_risco_cliente", "responsavel"]], ["saldo"]),
    hide_index=True, use_container_width=True, height=420,
    column_config={"id": "título", "vencimento_fmt": "vencimento", "dias_vencido": "dias em atraso",
                   "faixa_aging": "faixa", "tipo_pagamento": "pagamento", "classe_risco_cliente": "risco do cliente",
                   "responsavel": "responsável"},
)
st.download_button("Baixar títulos vencidos (CSV)",
                   od.drop(columns=["vencimento_fmt"]).to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                   file_name="titulos_vencidos.csv", mime="text/csv", type="primary")

# ------------------------------------------------------------ qualidade da base
with st.expander("Qualidade da base: o status da planilha não é confiável"):
    table, divergent = status_check(df)
    note(f"Recalculei a situação de cada título pela regra do enunciado (saldo = valor − valor pago). "
         f"<b>{len(divergent)} títulos</b> estavam marcados como \"Em aberto\" na planilha, mas foram pagos "
         f"integralmente ({brl(divergent['valor'].sum())}). Quem filtrar a planilha pelo status vê inadimplência "
         "onde não há. O painel inteiro usa a situação recalculada.", 14)
    st.dataframe(money(divergent.assign(vencimento=divergent["vencimento"].map(dt)), ["valor", "valor_pago", "saldo"]),
                 hide_index=True, use_container_width=True,
                 column_config={"id": "título", "valor_pago": "valor pago", "status_original": "status na planilha",
                                "situacao": "situação recalculada"})
    st.markdown("<span class='av-eyebrow' style='margin-top:10px'>status da planilha x situação recalculada</span>",
                unsafe_allow_html=True)
    st.dataframe(table, use_container_width=True)
    note("A base passou por uma limpeza em R antes do painel: CNPJs, valores e datas corrigidos com regra "
         "explícita e log de cada alteração.", 13)

footer()
