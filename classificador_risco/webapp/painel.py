"""Contas do painel de inadimplência (Task 1), separadas da interface.

Funções puras de pandas: recebem a carteira que vem da API e devolvem tabelas.
Assim dá pra testar cada número do painel sem abrir o Streamlit.

Definições (as mesmas do slide de premissas):
  saldo                 = valor - valor pago (título pago em parte continua com saldo)
  vencido               = vencimento antes da data de referência e saldo > 0
  taxa de inadimplência = saldo vencido / valor dos títulos que já venceram
  atraso grave          = título não quitado integralmente até 15 dias após o vencimento
"""

from __future__ import annotations

import pandas as pd

AGING_ORDER = ["01-15 dias", "16-30 dias", "31-60 dias", "61-90 dias", "Mais de 90 dias"]
MONTHS_PT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
MONTHS_FULL = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
               "outubro", "novembro", "dezembro"]
GRACE_DAYS = 15
LOSS_DAYS = 60  # vencido há mais que isso: risco real de perda


# ------------------------------------------------------------- formatação
def brl(v: float, dec: int = 0) -> str:
    """R$ no padrão brasileiro: 107538.95 -> R$ 107.539 (ou R$ 107.538,95 com dec=2)."""
    s = f"{v:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def brl_k(v: float) -> str:
    """Versão curta para cartões e rótulos: R$ 107,5 mil."""
    if abs(v) >= 1_000_000:
        return f"R$ {v / 1_000_000:,.2f} mi".replace(".", ",")
    if abs(v) >= 1_000:
        return f"R$ {v / 1_000:,.1f} mil".replace(".", ",")
    return brl(v)


def month_label(ts: pd.Timestamp) -> str:
    return f"{MONTHS_PT[ts.month - 1]}/{str(ts.year)[2:]}"


# ------------------------------------------------------------------ base
def to_frame(portfolio: dict) -> tuple[pd.DataFrame, pd.Timestamp]:
    df = pd.DataFrame(portfolio["titulos"])
    for c in ["emissao", "vencimento", "dt_pagamento"]:
        df[c] = pd.to_datetime(df[c])
    df["valor_pago"] = df["valor_pago"].fillna(0.0)
    return df, pd.Timestamp(portfolio["data_referencia"])


def overdue(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["situacao"] == "Vencido"]


def matured(df: pd.DataFrame, ref: pd.Timestamp) -> pd.DataFrame:
    """Títulos cuja janela de 15 dias já fechou na data de referência, com a marca de atraso grave."""
    grace = pd.Timedelta(days=GRACE_DAYS)
    d = df[df["vencimento"] + grace <= ref].copy()
    settled = (d["tipo_pagamento"].eq("Integral") & d["dt_pagamento"].notna()
               & (d["dt_pagamento"] <= d["vencimento"] + grace))
    d["atraso_grave"] = ~settled
    return d


# ------------------------------------------------------------------ KPIs
def kpis(df: pd.DataFrame, ref: pd.Timestamp) -> dict:
    due = df[df["vencimento"] < ref]
    od = overdue(df)
    upcoming = df[df["situacao"] == "A vencer"]
    saldo_vencido = float(od["saldo"].sum())
    carteira_vencida = float(due["valor"].sum())
    over15 = od[od["dias_vencido"] > GRACE_DAYS]
    return {
        "saldo_vencido": saldo_vencido,
        "carteira_vencida": carteira_vencida,
        "taxa_inadimplencia": saldo_vencido / carteira_vencida if carteira_vencida else 0.0,
        "titulos_vencidos": int(len(od)),
        "clientes_inadimplentes": int(od["cnpj"].nunique()),
        "clientes_total": int(df["cnpj"].nunique()),
        "saldo_a_vencer": float(upcoming["saldo"].sum()),
        "titulos_a_vencer": int(len(upcoming)),
        "pct_saldo_mais_15_dias": float(over15["saldo"].sum() / saldo_vencido) if saldo_vencido else 0.0,
        "saldo_risco_perda": float(od.loc[od["dias_vencido"] > LOSS_DAYS, "saldo"].sum()),
        "atraso_medio_ponderado": float((od["dias_vencido"] * od["saldo"]).sum() / saldo_vencido) if saldo_vencido else 0.0,
        "primeiro_vencimento": due["vencimento"].min(),
    }


# ----------------------------------------------------------------- aging
def aging(df: pd.DataFrame) -> pd.DataFrame:
    od = overdue(df)
    g = od.groupby("faixa_aging").agg(titulos=("id", "size"), saldo=("saldo", "sum"),
                                      clientes=("cnpj", "nunique"))
    g = g.reindex(AGING_ORDER).fillna(0)
    g["pct_saldo"] = g["saldo"] / g["saldo"].sum() if g["saldo"].sum() else 0.0
    return g.reset_index().rename(columns={"faixa_aging": "faixa"})


# --------------------------------------------- estoque vencido mês a mês
def overdue_stock(df: pd.DataFrame, ref: pd.Timestamp) -> pd.DataFrame:
    """Foto do saldo vencido e em aberto no fim de cada mês (o último ponto é a data de referência).

    Reconstruída pelas datas de pagamento: em cada data, conta o que já tinha vencido menos o que já
    tinha sido pago até ali. Um pagamento parcial abate só o valor pago.
    """
    first = df["vencimento"].min()
    ends = list(pd.date_range(first, ref, freq="ME"))
    if not ends or ends[-1] < ref:
        ends.append(ref)
    rows = []
    for m in ends:
        due = df[df["vencimento"] < m]
        paid = due["valor_pago"].where(due["dt_pagamento"].notna() & (due["dt_pagamento"] <= m), 0.0)
        saldo = (due["valor"] - paid).clip(lower=0)
        rows.append({"data": m, "saldo_vencido": float(saldo.sum()), "titulos": int((saldo > 0).sum()),
                     "valor_vencido": float(due["valor"].sum())})
    out = pd.DataFrame(rows)
    out["taxa"] = out["saldo_vencido"] / out["valor_vencido"].where(out["valor_vencido"] > 0)
    out["rotulo"] = out["data"].map(month_label)
    return out


def partials(df: pd.DataFrame) -> dict:
    """Títulos pagos em parte: pela regra do enunciado, continuam com saldo."""
    p = df[df["tipo_pagamento"] == "Parcial"]
    return {"titulos": int(len(p)), "valor": float(p["valor"].sum()), "pago": float(p["valor_pago"].sum()),
            "saldo": float(p["saldo"].sum())}


# ------------------------------------------- tendência: mesmos dias do mês
def like_for_like(df: pd.DataFrame, ref: pd.Timestamp) -> pd.DataFrame:
    """% do valor em atraso grave por mês de vencimento, comparando os MESMOS dias do mês.

    No último mês, só os vencimentos até o dia (referência − 15) completaram a janela. O dia de
    vencimento é do cliente, e quem vence no começo do mês atrasa mais. Comparar esse pedaço com
    meses inteiros exagerava a alta (41% contra 20% dos títulos). Aqui todo mês entra só com os vencimentos até
    o mesmo dia de corte.
    """
    d = matured(df, ref)
    if d.empty:
        return pd.DataFrame()
    d["mes"] = d["vencimento"].dt.to_period("M").dt.to_timestamp()
    last = d["mes"].max()
    cut = int(d.loc[d["mes"] == last, "vencimento"].dt.day.max())
    d = d[d["vencimento"].dt.day <= cut]
    d["valor_grave"] = d["valor"].where(d["atraso_grave"], 0.0)
    g = d.groupby("mes").agg(titulos=("id", "size"), atrasos=("atraso_grave", "sum"),
                             valor=("valor", "sum"), valor_grave=("valor_grave", "sum")).reset_index()
    g["taxa_valor"] = g["valor_grave"] / g["valor"]
    g["taxa_titulos"] = g["atrasos"] / g["titulos"]
    g["rotulo"] = g["mes"].map(month_label)
    g.attrs["dia_corte"] = cut
    return g


# --------------------------------------------- concentração e recorrência
def concentration(df: pd.DataFrame) -> pd.DataFrame:
    od = overdue(df)
    g = (od.groupby(["cliente", "cnpj", "responsavel"])
         .agg(saldo=("saldo", "sum"), titulos=("id", "size"), dias_max=("dias_vencido", "max"))
         .reset_index().sort_values("saldo", ascending=False).reset_index(drop=True))
    total = g["saldo"].sum()
    g["pct"] = g["saldo"] / total if total else 0.0
    g["pct_acumulado"] = g["pct"].cumsum()
    return g


def recurrence(df: pd.DataFrame, ref: pd.Timestamp) -> pd.DataFrame:
    """Um registro por cliente: quantos títulos já fecharam a janela, quantos viraram atraso grave
    e o saldo vencido hoje. Recorrente = dois atrasos graves ou mais."""
    d = matured(df, ref)
    cl = (d.groupby(["cnpj", "cliente", "responsavel"])
          .agg(titulos=("id", "size"), atrasos=("atraso_grave", "sum")).reset_index())
    cl["saldo_vencido"] = cl["cnpj"].map(overdue(df).groupby("cnpj")["saldo"].sum()).fillna(0.0)
    cl["recorrente"] = cl["atrasos"] >= 2
    return cl.sort_values(["atrasos", "saldo_vencido"], ascending=False).reset_index(drop=True)


def by_owner(df: pd.DataFrame, ref: pd.Timestamp) -> pd.DataFrame:
    rec = recurrence(df, ref)
    rows = []
    for owner, part in df.groupby("responsavel"):
        k = kpis(part, ref)
        r = rec[rec["responsavel"] == owner]
        rows.append({"responsavel": owner, "clientes": k["clientes_total"],
                     "clientes_inadimplentes": k["clientes_inadimplentes"],
                     "clientes_recorrentes": int(r["recorrente"].sum()),
                     "titulos_vencidos": k["titulos_vencidos"], "carteira_vencida": k["carteira_vencida"],
                     "saldo_vencido": k["saldo_vencido"], "taxa": k["taxa_inadimplencia"],
                     "taxa_atraso_grave": float(r["atrasos"].sum() / r["titulos"].sum()) if len(r) else 0.0})
    out = pd.DataFrame(rows)
    out["pct_saldo_vencido"] = out["saldo_vencido"] / out["saldo_vencido"].sum() if out["saldo_vencido"].sum() else 0.0
    return out


# ------------------------------------------------------------ recuperação
def recovery(df: pd.DataFrame, ref: pd.Timestamp, min_age: int = LOSS_DAYS) -> dict:
    """O atraso vira caixa? Olha os atrasos graves que já tiveram pelo menos `min_age` dias para
    serem pagos e mede quanto do valor entrou e em quantos dias."""
    d = matured(df, ref)
    old = d[d["atraso_grave"] & (d["vencimento"] + pd.Timedelta(days=min_age) <= ref)]
    total = float(old["valor"].sum())
    received = float((old["valor"] - old["saldo"]).sum())
    paid = old[old["dt_pagamento"].notna()]
    od = overdue(df)
    return {
        "titulos": int(len(old)), "valor": total, "recebido": received,
        "pct_recebido": received / total if total else 0.0,
        "quitados": int((old["saldo"] <= 0).sum()),
        "dias_mediana": float((paid["dt_pagamento"] - paid["vencimento"]).dt.days.median()) if len(paid) else float("nan"),
        "primeiro": old["vencimento"].min(), "ultimo": old["vencimento"].max(),
        "saldo_risco_perda": float(od.loc[od["dias_vencido"] > min_age, "saldo"].sum()),
        "titulos_risco_perda": int((od["dias_vencido"] > min_age).sum()),
    }


# ------------------------------------------------------ status registrado
def status_check(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Status que estava na planilha x situação recalculada pela regra do saldo."""
    table = pd.crosstab(df["status_original"], df["situacao"])
    divergent = df[df["flag_status_divergente"]][
        ["id", "cliente", "vencimento", "valor", "valor_pago", "saldo", "status_original", "situacao"]]
    return table, divergent


# ------------------------------------------------- as três conclusões
def _trend_title(ratio: float, month: str) -> str:
    if ratio >= 2:
        return f"O atraso dobrou em {month}"
    if ratio >= 1.8:
        return f"O atraso quase dobrou em {month}"
    if ratio >= 1.2:
        return f"O atraso subiu em {month}"
    if ratio <= 0.8:
        return f"O atraso caiu em {month}"
    return f"O atraso ficou estável em {month}"


def conclusions(df: pd.DataFrame, ref: pd.Timestamp) -> list[dict]:
    """As três conclusões para a diretoria, cada uma com a frase e o número que a sustenta.
    Tudo calculado: se a base mudar, as frases mudam junto."""
    out: list[dict] = []

    # 1. tendência, comparando os mesmos dias do mês
    lf = like_for_like(df, ref)
    if len(lf) >= 2:
        last, prev = lf.iloc[-1], lf.iloc[:-1]
        base = float(prev["valor_grave"].sum() / prev["valor"].sum())
        ratio = last["taxa_valor"] / base if base else float("inf")
        m_last = MONTHS_FULL[last["mes"].month - 1]
        span = f"{MONTHS_FULL[prev['mes'].iloc[0].month - 1]} a {MONTHS_FULL[prev['mes'].iloc[-1].month - 1]}"
        out.append({
            "tema": "tendência", "titulo": _trend_title(ratio, m_last), "numero": f"{last['taxa_valor']:.0%}",
            "frase": f"do valor que venceu de 1 a {lf.attrs['dia_corte']}/{last['mes'].month:02d} não foi pago em "
                     f"{GRACE_DAYS} dias ({brl_k(last['valor_grave'])}), contra {base:.0%} nos mesmos dias de "
                     f"vencimento de {span}.",
            "base": base, "atual": float(last["taxa_valor"]),
        })

    # 2. recorrência
    rec = recurrence(df, ref)
    if len(rec) and rec["atrasos"].sum():
        r = rec[rec["recorrente"]]
        share = float(r["atrasos"].sum() / rec["atrasos"].sum())
        od_total = rec["saldo_vencido"].sum()
        share_od = float(r["saldo_vencido"].sum() / od_total) if od_total else 0.0
        never = int((rec["atrasos"] == 0).sum())
        out.append({
            "tema": "concentração", "titulo": "O atraso é hábito de poucos clientes", "numero": f"{share:.0%}",
            "frase": f"dos atrasos graves vieram de {len(r)} dos {len(rec)} clientes, que atrasaram duas vezes ou "
                     f"mais. Eles carregam {share_od:.0%} do saldo vencido, e {never} clientes nunca passaram de "
                     f"{GRACE_DAYS} dias.",
            "recorrentes": int(len(r)), "nunca": never,
        })

    # 3. recuperação
    rv = recovery(df, ref)
    if rv["titulos"]:
        span = f"{MONTHS_FULL[rv['primeiro'].month - 1]} a {MONTHS_FULL[rv['ultimo'].month - 1]}"
        title = ("Quase todo atraso vira caixa, um mês depois" if rv["pct_recebido"] >= 0.75
                 else "Boa parte do atraso não volta para o caixa")
        out.append({
            "tema": "recuperação", "titulo": title, "numero": f"{rv['pct_recebido']:.0%}",
            "frase": f"do valor que atrasou mais de {GRACE_DAYS} dias de {span} já foi recebido, com mediana de "
                     f"{rv['dias_mediana']:.0f} dias após o vencimento. A perda provável está nos "
                     f"{brl_k(rv['saldo_risco_perda'])} vencidos há mais de {LOSS_DAYS} dias.",
        })
    return out
