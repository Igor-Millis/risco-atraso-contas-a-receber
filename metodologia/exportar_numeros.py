"""Exporta para numeros.json todos os números citados no PDF de metodologia.

As contas não são refeitas aqui: o script chama as mesmas funções do painel
(classificador_risco/webapp/painel.py) sobre a mesma carteira que a API serve
(model/artifacts/carteira.json). Assim o PDF e o app não têm como divergir.
O que só existe no PDF (distribuição do atraso, sensibilidade do corte de 15 dias,
teste binomial de novembro) é calculado a partir das mesmas tabelas.

Rodar da raiz do repositório, depois de treinar o modelo:
    python metodologia/exportar_numeros.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest, fisher_exact

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "classificador_risco"
sys.path.insert(0, str(APP / "webapp"))

from painel import (  # noqa: E402
    GRACE_DAYS, LOSS_DAYS, aging, by_owner, concentration, conclusions, kpis, like_for_like, matured,
    overdue_stock, partials, recovery, recurrence, status_check, to_frame,
)

ART = APP / "model" / "artifacts"
OUT = Path(__file__).resolve().parent / "numeros.json"


def r(x, n=4):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), n)


def records(d: pd.DataFrame) -> list[dict]:
    d = d.copy()
    for c in d.columns:
        if pd.api.types.is_datetime64_any_dtype(d[c]):
            d[c] = d[c].dt.strftime("%Y-%m-%d")
    return json.loads(d.to_json(orient="records", force_ascii=False))


def main() -> None:
    portfolio = json.loads((ART / "carteira.json").read_text(encoding="utf-8"))
    df, ref = to_frame(portfolio)
    out: dict = {"data_referencia": ref.strftime("%Y-%m-%d"), "grace_days": GRACE_DAYS, "loss_days": LOSS_DAYS}

    # ---- base
    out["base"] = {
        "titulos": int(len(df)), "clientes": int(df["cnpj"].nunique()),
        "responsaveis": sorted(df["responsavel"].unique().tolist()),
        "primeiro_vencimento": df["vencimento"].min().strftime("%Y-%m-%d"),
        "ultimo_vencimento": df["vencimento"].max().strftime("%Y-%m-%d"),
        "valor_total": r(df["valor"].sum(), 2),
        "situacao": df["situacao"].value_counts().to_dict(),
        "tipo_pagamento": df["tipo_pagamento"].value_counts().to_dict(),
    }

    # ---- KPIs do topo
    k = kpis(df, ref)
    k["primeiro_vencimento"] = k["primeiro_vencimento"].strftime("%Y-%m-%d")
    out["kpis"] = {key: (r(v, 4) if isinstance(v, float) else v) for key, v in k.items()}
    out["parciais"] = {key: r(v, 2) if isinstance(v, float) else v for key, v in partials(df).items()}
    table, divergent = status_check(df)
    out["status"] = {"divergentes": int(len(divergent)), "valor_divergente": r(divergent["valor"].sum(), 2),
                     "tabela": {str(i): {str(c): int(v) for c, v in row.items()} for i, row in table.iterrows()}}

    # ---- conclusão 1: tendência
    st = overdue_stock(df, ref)
    out["estoque"] = records(st[["data", "rotulo", "saldo_vencido", "titulos", "valor_vencido", "taxa"]])
    lf = like_for_like(df, ref)
    out["mesmos_dias"] = {"dia_corte": int(lf.attrs["dia_corte"]),
                          "tabela": records(lf[["rotulo", "titulos", "atrasos", "valor", "valor_grave",
                                                "taxa_valor", "taxa_titulos"]])}
    last, prev = lf.iloc[-1], lf.iloc[:-1]
    base_titulos = prev["atrasos"].sum() / prev["titulos"].sum()
    bt = binomtest(int(last["atrasos"]), int(last["titulos"]), base_titulos, alternative="greater")
    ft = fisher_exact([[int(last["atrasos"]), int(last["titulos"] - last["atrasos"])],
                       [int(prev["atrasos"].sum()), int((prev["titulos"] - prev["atrasos"]).sum())]],
                      alternative="greater")
    out["mesmos_dias"].update({
        "nov_atrasos": int(last["atrasos"]), "nov_titulos": int(last["titulos"]),
        "base_atrasos": int(prev["atrasos"].sum()), "base_titulos": int(prev["titulos"].sum()),
        "base_taxa_titulos": r(base_titulos), "base_taxa_valor": r(prev["valor_grave"].sum() / prev["valor"].sum()),
        "p_binomial": r(bt.pvalue), "p_fisher": r(ft.pvalue),
    })
    # a comparação que eu usava antes (enviesada): o pedaço de novembro contra meses inteiros
    m = matured(df, ref)
    m["mes"] = m["vencimento"].dt.to_period("M")
    last_m = m["mes"].max()
    full = m[m["mes"] < last_m]
    early = full[full["vencimento"].dt.day <= lf.attrs["dia_corte"]]
    late_days = full[full["vencimento"].dt.day > lf.attrs["dia_corte"]]
    g_full = full.assign(vg=full["valor"].where(full["atraso_grave"], 0.0))
    out["comparacao_ingenua"] = {
        "nov_taxa_titulos": r(last["taxa_titulos"]),
        "meses_inteiros_taxa_titulos": r(full["atraso_grave"].mean()),
        "meses_inteiros_taxa_valor": r(g_full["vg"].sum() / g_full["valor"].sum()),
        "dias_1_corte_taxa_titulos": r(early["atraso_grave"].mean()), "dias_1_corte_n": int(len(early)),
        "dias_depois_corte_taxa_titulos": r(late_days["atraso_grave"].mean()), "dias_depois_corte_n": int(len(late_days)),
    }

    # ---- conclusão 2: concentração
    rec = recurrence(df, ref)
    rr = rec[rec["recorrente"]]
    out["recorrencia"] = {
        "clientes": int(len(rec)), "recorrentes": int(len(rr)), "atrasos_total": int(rec["atrasos"].sum()),
        "atrasos_recorrentes": int(rr["atrasos"].sum()), "nunca": int((rec["atrasos"] == 0).sum()),
        "um_atraso": int((rec["atrasos"] == 1).sum()),
        "saldo_recorrentes": r(rr["saldo_vencido"].sum(), 2), "saldo_total": r(rec["saldo_vencido"].sum(), 2),
        "titulos_por_cliente_min": int(rec["titulos"].min()), "titulos_por_cliente_max": int(rec["titulos"].max()),
        "distribuicao": {str(int(a)): int(n) for a, n in rec["atrasos"].value_counts().sort_index().items()},
    }
    conc = concentration(df)
    out["concentracao"] = {"top": records(conc.head(5)[["cliente", "saldo", "pct", "pct_acumulado"]]),
                           "clientes_com_saldo": int(len(conc))}
    out["responsaveis"] = records(by_owner(df, ref))

    # ---- conclusão 3: recuperação
    rv = recovery(df, ref)
    rv["primeiro"], rv["ultimo"] = rv["primeiro"].strftime("%Y-%m-%d"), rv["ultimo"].strftime("%Y-%m-%d")
    out["recuperacao"] = {key: (r(v, 4) if isinstance(v, float) else v) for key, v in rv.items()}
    out["aging"] = records(aging(df))
    out["conclusoes"] = [{key: (r(v) if isinstance(v, float) else v) for key, v in c.items()}
                         for c in conclusions(df, ref)]

    # ---- por que 15 dias
    paid = df[df["dt_pagamento"].notna() & (df["tipo_pagamento"] == "Integral")].copy()
    paid["atraso"] = (paid["dt_pagamento"] - paid["vencimento"]).dt.days
    bins, labels = [-10_000, 0, 5, 15, 30, 60, 10_000], ["até o vencimento", "1 a 5 dias", "6 a 15 dias",
                                                         "16 a 30 dias", "31 a 60 dias", "mais de 60 dias"]
    dist = pd.cut(paid["atraso"], bins, labels=labels).value_counts(sort=False)
    out["atraso_quitados"] = {"n": int(len(paid)), "faixas": {str(i): int(v) for i, v in dist.items()}}
    sens = []
    for g in [5, 10, 15, 20, 30]:
        gd = pd.Timedelta(days=g)
        d = df[df["vencimento"] + gd <= ref].copy()
        ok = d["tipo_pagamento"].eq("Integral") & d["dt_pagamento"].notna() & (d["dt_pagamento"] <= d["vencimento"] + gd)
        d["grave"] = ~ok
        cl = d.groupby("cnpj")["grave"].sum()
        rc = cl[cl >= 2]
        nov = d[d["vencimento"].dt.to_period("M") == ref.to_period("M")]
        sens.append({"corte": g, "titulos": int(len(d)), "atrasos": int(d["grave"].sum()),
                     "taxa": r(d["grave"].mean()), "recorrentes": int(len(rc)),
                     "pct_recorrentes": r(rc.sum() / d["grave"].sum()), "titulos_novembro": int(len(nov))})
    out["sensibilidade_corte"] = sens

    # ---- classificador: dezembro
    up = df[df["situacao"] == "A vencer"].copy()
    up["valor_em_risco"] = up["prob_atraso"] * up["saldo"]
    out["dezembro"] = {
        "boletos": int(len(up)), "clientes": int(up["cnpj"].nunique()), "valor": r(up["saldo"].sum(), 2),
        "atraso_esperado": r(up["valor_em_risco"].sum(), 2),
        "por_classe": {c: {"boletos": int((up["classe_risco_cliente"] == c).sum()),
                           "valor": r(up.loc[up["classe_risco_cliente"] == c, "saldo"].sum(), 2)}
                       for c in ["alto", "médio", "baixo"]},
    }

    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"ok: {OUT}")


if __name__ == "__main__":
    main()
