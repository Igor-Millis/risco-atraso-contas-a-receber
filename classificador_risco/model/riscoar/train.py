"""Treino, validação fora do tempo, escolha do threshold e score da carteira.

Como rodar (de dentro da pasta model/):
    python -m riscoar.train
    python -m riscoar.train --config config.yaml

Saídas em artifacts/:
    model.joblib    pipeline completo (pré-processamento + classificador)
    metadata.json   métricas, backtest, threshold, calibração, efeitos e faixas de cada variável
    carteira.json   todos os títulos da base, com situação, aging e o risco calculado
    clientes.json   um registro por cliente: histórico na data de referência e classe de risco
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
import yaml
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline

from riscoar.data import TARGET, label_titles, load_titles
from riscoar.features import (
    FEATURE_COLUMNS,
    FEATURE_LABELS,
    build_features,
    build_preprocessor,
    client_history,
    transformed_name,
)

MODEL_DIR = Path(__file__).resolve().parents[1]  # pasta model/
MODEL_VERSION = "1.0.0"
BASELINE = "regra_historico"


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
def load_config(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_candidates(cfg: dict) -> dict[str, Pipeline]:
    # Sem class_weight: com ~25% de atrasos a classe não é tão rara, e assim a
    # probabilidade sai calibrada (dá pra ler "35%" como 35% mesmo).
    lr = LogisticRegression(**cfg["models"]["logistic_regression"])
    hgb = HistGradientBoostingClassifier(**cfg["models"]["hist_gradient_boosting"],
                                         random_state=cfg["split"]["random_state"])
    return {
        "logistic_regression": Pipeline([("prep", build_preprocessor()), ("clf", lr)]),
        "hist_gradient_boosting": Pipeline([("prep", build_preprocessor()), ("clf", hgb)]),
    }


def baseline_score(X: pd.DataFrame) -> np.ndarray:
    """A regra que qualquer analista usaria sem modelo: quem já atrasou e quem tem
    título vencido em aberto é mais arriscado. Serve de régua: o modelo só se justifica
    se for melhor que isso."""
    return (X["pct_titulos_atrasados"] + X["titulos_em_aberto"]).to_numpy(dtype=float)


def best_f1_threshold(y_true: np.ndarray, score: np.ndarray) -> float:
    precision, recall, thresholds = precision_recall_curve(y_true, score)
    f1 = 2 * precision[:-1] * recall[:-1] / np.clip(precision[:-1] + recall[:-1], 1e-12, None)
    return float(thresholds[int(np.argmax(f1))])


def classification_metrics(y_true, score, threshold: float, is_probability: bool = True) -> dict:
    y_true = np.asarray(y_true).astype(int)
    pred = (np.asarray(score) >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, pred, labels=[0, 1]).ravel()
    out = {
        "n": int(len(y_true)),
        "positives": int(y_true.sum()),
        "roc_auc": round(float(roc_auc_score(y_true, score)), 4),
        "pr_auc": round(float(average_precision_score(y_true, score)), 4),
        "f1": round(float(f1_score(y_true, pred, zero_division=0)), 4),
        "precision": round(float(precision_score(y_true, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, pred, zero_division=0)), 4),
        "accuracy": round(float(accuracy_score(y_true, pred)), 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }
    if is_probability:
        out["brier"] = round(float(brier_score_loss(y_true, score)), 4)
    return out


def bootstrap_auc(y_true, score, n_boot: int = 2000, seed: int = 42) -> list[float]:
    """Intervalo de 95% do ROC-AUC por bootstrap. Com poucas dezenas de títulos por mês,
    o número sozinho engana: o intervalo mostra o quanto ele poderia variar."""
    rng = np.random.default_rng(seed)
    y_true, score = np.asarray(y_true), np.asarray(score)
    aucs = []
    for _ in range(n_boot):
        idx = rng.integers(0, len(y_true), len(y_true))
        if y_true[idx].min() == y_true[idx].max():
            continue
        aucs.append(roc_auc_score(y_true[idx], score[idx]))
    return [round(float(np.percentile(aucs, 2.5)), 3), round(float(np.percentile(aucs, 97.5)), 3)]


def lift_table(y_true, score, value, steps) -> list[dict]:
    """Para o negócio: "olhando primeiro os X% de títulos com maior risco, eu encontro
    Y% dos atrasos graves (e Z% do valor desses atrasos)"."""
    order = np.argsort(-np.asarray(score), kind="stable")
    y_sorted = np.asarray(y_true)[order]
    v_sorted = np.asarray(value)[order] * y_sorted
    rows = []
    for frac in steps:
        k = max(int(round(len(y_sorted) * frac)), 1)
        rows.append({
            "top_pct": int(round(frac * 100)),
            "late_captured_pct": round(float(y_sorted[:k].sum() / y_sorted.sum() * 100), 1),
            "value_captured_pct": round(float(v_sorted[:k].sum() / v_sorted.sum() * 100), 1),
            "precision_pct": round(float(y_sorted[:k].mean() * 100), 1),
        })
    return rows


def calibration_table(y_true, proba, n_bins: int = 5) -> list[dict]:
    """Probabilidade média prevista x taxa observada, em grupos de tamanho parecido."""
    df = pd.DataFrame({"y": np.asarray(y_true), "p": np.asarray(proba)})
    df["bin"] = pd.qcut(df["p"].rank(method="first"), q=n_bins, labels=False)
    g = df.groupby("bin").agg(n=("y", "size"), predicted=("p", "mean"), observed=("y", "mean"))
    return [
        {"n": int(r.n), "predicted": round(float(r.predicted), 4), "observed": round(float(r.observed), 4)}
        for r in g.itertuples()
    ]


def risk_class(p: float, threshold: float) -> str:
    if p >= threshold:
        return "alto"
    if p >= threshold / 2:
        return "médio"
    return "baixo"


def explain(pipe: Pipeline, X: pd.DataFrame, top: int = 3) -> list[list[dict]]:
    """Motivos de cada score: contribuição de cada variável no log-odds da regressão
    logística (coeficiente x valor padronizado). Positivo = puxa o risco pra cima.
    Para modelos sem coeficientes (boosting), devolve listas vazias."""
    clf = pipe.named_steps["clf"]
    if not hasattr(clf, "coef_"):
        return [[] for _ in range(len(X))]
    prep = pipe.named_steps["prep"]
    Z = prep.transform(X[FEATURE_COLUMNS])
    names = [transformed_name(n) for n in prep.get_feature_names_out()]
    coef = clf.coef_[0]
    contrib = Z * coef
    out = []
    for row in contrib:
        order = np.argsort(-row)
        # Só entra como motivo o que puxa o risco pra cima de um jeito relevante (>= 0,2 no
        # log-odds) E vem de uma variável com efeito positivo. Sem o segundo filtro apareciam
        # motivos estranhos, tipo "saldo em aberto" pra cliente com saldo zero: o coeficiente
        # do saldo é negativo (ele divide informação com os atrasos), e "zero" vira "acima do esperado".
        out.append([
            {"feature": names[j], "label": FEATURE_LABELS.get(names[j], names[j]),
             "contribution": round(float(row[j]), 3)}
            for j in order[:top] if row[j] >= 0.2 and coef[j] > 0
        ])
    return out


def feature_schema(X: pd.DataFrame) -> dict:
    """Faixas de cada variável. A web app usa isso pra montar o simulador."""
    return {
        "order": FEATURE_COLUMNS,
        "labels": {c: FEATURE_LABELS[c] for c in FEATURE_COLUMNS},
        "numeric": {
            c: {"min": float(X[c].min()), "max": float(X[c].max()), "median": float(X[c].median())}
            for c in FEATURE_COLUMNS
        },
    }


# ----------------------------------------------------------------------------
# Validação fora do tempo
# ----------------------------------------------------------------------------
def backtest(labeled: pd.DataFrame, X: pd.DataFrame, months: list[str], cfg: dict,
             candidates: dict[str, Pipeline]) -> tuple[pd.DataFrame, list[dict], dict]:
    """Para cada mês de vencimento: treina só com títulos cujo desfecho já era conhecido
    na véspera do primeiro score daquele mês, e prevê o mês. Devolve as previsões de
    cada candidato, um resumo por mês e o modelo treinado em cada mês."""
    lead = pd.Timedelta(days=cfg["scoring"]["lead_days"])
    grace = pd.Timedelta(days=cfg["target"]["grace_days"])
    y = labeled[TARGET].astype(int)
    preds, folds, fitted = [], [], {}

    for month in months:
        start = pd.Timestamp(f"{month}-01")
        eval_mask = labeled["vencimento"].dt.strftime("%Y-%m") == month
        cutoff = start - lead
        train_mask = labeled["vencimento"] + grace <= cutoff
        if eval_mask.sum() == 0 or y[train_mask].nunique() < 2:
            continue

        fold = pd.DataFrame({"id": labeled.loc[eval_mask, "id"], "month": month,
                             "y": y[eval_mask], "valor": labeled.loc[eval_mask, "valor"]})
        fold[BASELINE] = baseline_score(X[eval_mask])
        info = {"month": month, "train_cutoff": cutoff.date().isoformat(),
                "n_train": int(train_mask.sum()), "n_eval": int(eval_mask.sum()),
                "positives_eval": int(y[eval_mask].sum())}
        for name, proto in candidates.items():
            pipe = clone(proto).fit(X[train_mask], y[train_mask])
            fold[name] = pipe.predict_proba(X[eval_mask])[:, 1]
            fitted[(name, month)] = pipe
        for name in [BASELINE, *candidates]:
            info[f"auc_{name}"] = (round(float(roc_auc_score(fold["y"], fold[name])), 4)
                                   if fold["y"].nunique() > 1 else None)
        preds.append(fold)
        folds.append(info)
        print(f"  {month}: treino {info['n_train']:>3} | prevê {info['n_eval']:>2} "
              f"({info['positives_eval']} atrasos) | AUC logística={info['auc_logistic_regression']}")

    return pd.concat(preds, ignore_index=True), folds, fitted


def oot_permutation_importance(fitted: dict, name: str, labeled: pd.DataFrame, X: pd.DataFrame,
                               months: list[str], seed: int) -> list[dict]:
    """Importância por permutação calculada FORA do tempo: em cada mês, embaralho uma
    variável no conjunto que o modelo daquele mês nunca viu e meço a queda do ROC-AUC."""
    y = labeled[TARGET].astype(int)
    total, weights = np.zeros(len(FEATURE_COLUMNS)), 0
    sq = np.zeros(len(FEATURE_COLUMNS))
    for month in months:
        pipe = fitted.get((name, month))
        mask = labeled["vencimento"].dt.strftime("%Y-%m") == month
        if pipe is None or y[mask].nunique() < 2:
            continue
        r = permutation_importance(pipe, X[mask], y[mask], scoring="roc_auc", n_repeats=30,
                                   random_state=seed, n_jobs=1)
        n = int(mask.sum())
        total += r.importances_mean * n
        sq += (r.importances_std ** 2) * n
        weights += n
    mean, std = total / weights, np.sqrt(sq / weights)
    return sorted(
        ({"feature": c, "label": FEATURE_LABELS[c], "importance": round(float(m), 4), "std": round(float(s), 4)}
         for c, m, s in zip(FEATURE_COLUMNS, mean, std)),
        key=lambda r: r["importance"], reverse=True,
    )


# ----------------------------------------------------------------------------
# Treino
# ----------------------------------------------------------------------------
def train(config_path: str | Path = MODEL_DIR / "config.yaml", output_dir: str | Path | None = None,
          data_path: str | Path | None = None) -> dict:
    cfg = load_config(config_path)
    ref = pd.Timestamp(cfg["data"]["reference_date"])
    lead = pd.Timedelta(days=cfg["scoring"]["lead_days"])
    seed = cfg["split"]["random_state"]

    titles = load_titles(Path(data_path) if data_path else MODEL_DIR / cfg["data"]["path"])
    titles = label_titles(titles, ref, cfg["target"]["grace_days"])
    labeled = titles[titles["desfecho_conhecido"]].reset_index(drop=True)
    y = labeled[TARGET].astype(int)
    as_of = labeled["vencimento"] - lead
    X = build_features(labeled, titles, as_of)
    print(f"Base: {len(titles)} títulos | com desfecho conhecido: {len(labeled)} "
          f"| atraso grave: {y.mean():.1%}")

    # 1) Validação fora do tempo, mês a mês
    candidates = build_candidates(cfg)
    val_months, test_months = cfg["split"]["validation_months"], cfg["split"]["test_months"]
    preds, folds, fitted = backtest(labeled, X, val_months + test_months, cfg, candidates)
    val, test = preds[preds["month"].isin(val_months)], preds[preds["month"].isin(test_months)]

    # 2) Escolha do modelo: maior PR-AUC na validação (agosto a outubro)
    comparison = {}
    for name in [BASELINE, *candidates]:
        comparison[name] = {
            "val_pr_auc": round(float(average_precision_score(val["y"], val[name])), 4),
            "val_roc_auc": round(float(roc_auc_score(val["y"], val[name])), 4),
        }
        if name != BASELINE:
            comparison[name]["val_brier"] = round(float(brier_score_loss(val["y"], val[name])), 4)
        print(f"  {name:<24} PR-AUC={comparison[name]['val_pr_auc']:.4f}  "
              f"ROC-AUC={comparison[name]['val_roc_auc']:.4f}")
    best = max(candidates, key=lambda n: comparison[n]["val_pr_auc"])
    print(f"Vencedor: {best}")

    # 3) Thresholds na validação (nunca no teste)
    threshold = best_f1_threshold(val["y"].to_numpy(), val[best].to_numpy())
    thr_base = best_f1_threshold(val["y"].to_numpy(), val[BASELINE].to_numpy())
    print(f"Threshold (melhor F1 na validação): {threshold:.3f}")

    # 4) Teste: novembro, olhado uma vez
    test_metrics = classification_metrics(test["y"], test[best], threshold)
    test_metrics["roc_auc_ci95"] = bootstrap_auc(test["y"], test[best], seed=seed)
    test_base = classification_metrics(test["y"], test[BASELINE], thr_base, is_probability=False)
    print(f"Teste ({test_months[0]}) -> ROC-AUC={test_metrics['roc_auc']} {test_metrics['roc_auc_ci95']}  "
          f"PR-AUC={test_metrics['pr_auc']}  recall={test_metrics['recall']}  precisão={test_metrics['precision']}")
    print(f"Regra simples no teste -> ROC-AUC={test_base['roc_auc']}  PR-AUC={test_base['pr_auc']}")

    # 5) Todas as previsões fora do tempo juntas (ago-nov): curvas com mais pontos
    oot = classification_metrics(preds["y"], preds[best], threshold)
    oot["roc_auc_ci95"] = bootstrap_auc(preds["y"], preds[best], seed=seed)
    oot_base = classification_metrics(preds["y"], preds[BASELINE], thr_base, is_probability=False)
    oot_base["roc_auc_ci95"] = bootstrap_auc(preds["y"], preds[BASELINE], seed=seed)
    steps = tuple(i / 10 for i in range(1, 11))

    # 6) Modelo final: o vencedor, retreinado com todos os títulos de desfecho conhecido
    final = clone(candidates[best]).fit(X, y)
    importance = oot_permutation_importance(fitted, best, labeled, X, val_months + test_months, seed)
    coefficients = []
    clf = final.named_steps["clf"]
    if hasattr(clf, "coef_"):
        names = [transformed_name(n) for n in final.named_steps["prep"].get_feature_names_out()]
        coefficients = sorted(
            ({"feature": n, "label": FEATURE_LABELS.get(n, n), "coef": round(float(c), 4),
              "odds_ratio": round(float(np.exp(c)), 3)} for n, c in zip(names, clf.coef_[0])),
            key=lambda r: abs(r["coef"]), reverse=True,
        )

    # 7) Score da carteira na data de referência
    portfolio, clients = score_portfolio(titles, final, threshold, ref, lead)
    n_alto = sum(c["classe_risco"] == "alto" for c in clients)
    print(f"Carteira: {len(clients)} clientes | classe alta: {n_alto}")

    metadata = {
        "model_name": best,
        "model_version": MODEL_VERSION,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sklearn_version": sklearn.__version__,
        "reference_date": ref.date().isoformat(),
        "target": {
            "name": TARGET, "grace_days": cfg["target"]["grace_days"],
            "lead_days": cfg["scoring"]["lead_days"],
            "definition": (f"Título não quitado integralmente até {cfg['target']['grace_days']} dias "
                           f"após o vencimento, com score calculado {cfg['scoring']['lead_days']} dias antes."),
        },
        "dataset": {
            "titles": int(len(titles)), "labeled": int(len(labeled)), "clients": int(titles["cnpj"].nunique()),
            "positive_rate": round(float(y.mean()), 4),
            "first_due": labeled["vencimento"].min().date().isoformat(),
            "last_labeled_due": labeled["vencimento"].max().date().isoformat(),
        },
        "candidates": comparison,
        "backtest": folds,
        "threshold": round(threshold, 4),
        "threshold_baseline": round(thr_base, 4),
        "risk_classes": {"alto": f"p >= {threshold:.3f}", "médio": f"{threshold / 2:.3f} <= p < {threshold:.3f}",
                         "baixo": f"p < {threshold / 2:.3f}"},
        "metrics_test": test_metrics,
        "metrics_test_baseline": test_base,
        "metrics_oot": oot,
        "metrics_oot_baseline": oot_base,
        "lift": lift_table(preds["y"], preds[best], preds["valor"], steps),
        "lift_baseline": lift_table(preds["y"], preds[BASELINE], preds["valor"], steps),
        "calibration": calibration_table(preds["y"], preds[best]),
        "feature_importance": importance,
        "coefficients": coefficients,
        "feature_schema": feature_schema(X),
    }

    out_dir = Path(output_dir) if output_dir else MODEL_DIR / cfg["output"]["dir"]
    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(final, out_dir / cfg["output"]["model_file"])
    for key, obj in [("metadata_file", metadata), ("portfolio_file", portfolio), ("clients_file", clients)]:
        with open(out_dir / cfg["output"][key], "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
    print(f"Artefatos salvos em: {out_dir}")
    return metadata


def score_portfolio(titles: pd.DataFrame, model: Pipeline, threshold: float, ref: pd.Timestamp,
                    lead: pd.Timedelta) -> tuple[dict, list[dict]]:
    """Calcula o risco do próximo título de cada cliente (os que vencem depois da data
    de referência) e leva a classe do cliente para todos os títulos dele."""
    upcoming = titles[titles["vencimento"] > ref].copy()
    # Score no dia (vencimento - lead), mas nunca depois da data de referência: o futuro
    # ainda não aconteceu. Para os vencimentos de dezembro isso dá sempre 30/11.
    as_of = (upcoming["vencimento"] - lead).clip(upper=ref)
    Xu = build_features(upcoming, titles, as_of)
    proba = model.predict_proba(Xu)[:, 1]
    reasons = explain(model, Xu)
    upcoming["prob_atraso"] = proba

    # Um cliente pode ter mais de um título futuro numa base maior: fico com o primeiro.
    nxt = upcoming.assign(_r=range(len(upcoming))).sort_values("vencimento").groupby("cnpj").head(1)

    clients = []
    for _, row in nxt.iterrows():
        cnpj = row["cnpj"]
        hist_now = client_history(titles, cnpj, ref)
        own = titles[titles["cnpj"] == cnpj]
        overdue = own[(own["situacao"] == "Vencido")]
        p = float(row["prob_atraso"])
        clients.append({
            "cliente": row["cliente"], "cnpj": cnpj, "responsavel": row["responsavel"],
            "proximo_titulo": row["id"], "proximo_vencimento": row["vencimento"].date().isoformat(),
            "valor_proximo": float(row["valor"]),
            "prob_atraso": round(p, 4), "classe_risco": risk_class(p, threshold),
            "motivos": reasons[int(row["_r"])],
            "saldo_vencido": round(float(overdue["saldo"].sum()), 2),
            "titulos_vencidos": int(len(overdue)),
            "titulos_total": int(len(own)),
            **hist_now,
        })
    clients.sort(key=lambda c: c["prob_atraso"], reverse=True)
    by_cnpj = {c["cnpj"]: c for c in clients}

    cols = ["id", "cliente", "cnpj", "responsavel", "emissao", "vencimento", "valor", "dt_pagamento",
            "valor_pago", "saldo", "situacao", "dias_vencido", "faixa_aging", "tipo_pagamento",
            "atraso_pagamento_dias", "status_original", "flag_status_divergente"]
    rows = []
    for _, t in titles[cols].iterrows():
        rec = {}
        for c in cols:
            v = t[c]
            if isinstance(v, pd.Timestamp):
                v = v.date().isoformat()
            elif pd.isna(v):
                v = None
            elif isinstance(v, (np.integer, np.floating)):
                v = float(v)
            elif isinstance(v, np.bool_):
                v = bool(v)
            rec[c] = v
        cl = by_cnpj.get(t["cnpj"])
        rec["classe_risco_cliente"] = cl["classe_risco"] if cl else None
        rec["prob_atraso_cliente"] = cl["prob_atraso"] if cl else None
        rec["prob_atraso"] = round(float(upcoming.loc[upcoming["id"] == t["id"], "prob_atraso"].iloc[0]), 4) \
            if t["id"] in set(upcoming["id"]) else None
        rows.append(rec)

    portfolio = {"data_referencia": ref.date().isoformat(), "threshold": round(threshold, 4), "titulos": rows}
    return portfolio, clients


def main() -> None:
    parser = argparse.ArgumentParser(description="Treina o classificador de risco de atraso.")
    parser.add_argument("--config", default=str(MODEL_DIR / "config.yaml"))
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--data", default=None, help="CSV da base limpa (padrão: o do config)")
    args = parser.parse_args()
    train(args.config, args.output_dir, args.data)


if __name__ == "__main__":
    main()
