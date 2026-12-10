"""Pipeline de entrenamiento: ingesta -> limpieza -> features -> entrenamiento -> evaluación
-> registro versionado del modelo (champion/challenger) en S3 o disco local.

Se ejecuta localmente (`python -m src.train`) o como tarea programada de ECS Fargate
(EventBridge Scheduler) usando la misma imagen Docker que la API.
"""
from __future__ import annotations

import io
import logging
import os
import time
from datetime import datetime, timezone

import joblib
import numpy as np
import yaml
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (average_precision_score, classification_report, precision_score,
                             recall_score, roc_auc_score)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from src import storage
from src.features import CATEGORICAL, FEATURES, prepare

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("train")


def load_config(path: str = "config.yml") -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def build_pipeline(params: dict) -> Pipeline:
    pre = ColumnTransformer(
        [("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAL)],
        remainder="passthrough",
    )
    return Pipeline([("pre", pre), ("model", HistGradientBoostingClassifier(**params))])


def reference_profile(X) -> dict:
    """Perfil de referencia (bins por variable) para calcular PSI en el monitoreo."""
    prof = {}
    for col in FEATURES:
        s = X[col]
        if col in CATEGORICAL or s.nunique() <= 12:  # categóricas y binarias/discretas
            vc = s.astype(str).value_counts(normalize=True)
            prof[col] = {"type": "cat", "freq": vc.to_dict()}
        else:
            edges = np.unique(np.quantile(s.astype(float), np.linspace(0, 1, 11)))
            counts, _ = np.histogram(s.astype(float), bins=edges)
            prof[col] = {"type": "num", "edges": edges.tolist(),
                         "freq": (counts / counts.sum()).tolist()}
    return prof


def evaluate(pipe, X, y, cfg) -> dict:
    proba = pipe.predict_proba(X)[:, 1]
    review = cfg["decision"]["review_threshold"]
    block = cfg["decision"]["block_threshold"]
    pred = (proba >= review).astype(int)
    return {
        "roc_auc": float(roc_auc_score(y, proba)),
        "pr_auc": float(average_precision_score(y, proba)),
        "recall_at_review": float(recall_score(y, pred)),
        "precision_at_review": float(precision_score(y, pred, zero_division=0)),
        "recall_at_block": float(recall_score(y, proba >= block)),
        "precision_at_block": float(precision_score(y, proba >= block, zero_division=0)),
        "alert_rate": float(pred.mean()),
        "fraud_rate": float(y.mean()),
        "n_test": int(len(y)),
        "report": classification_report(y, pred, digits=3),
    }


def bajo_el_piso(metrics: dict, cfg: dict) -> list[str]:
    """Métricas por debajo del piso de `quality` (config.yml). Vacío = cumple."""
    pisos = {"roc_auc": "min_roc_auc", "pr_auc": "min_pr_auc", "recall_at_review": "min_recall_at_review"}
    q = cfg.get("quality", {})
    return [f"{m}={metrics[m]:.3f} < {q[k]}" for m, k in pisos.items() if k in q and metrics[m] < q[k]]


def decidir_promocion(metrics: dict, champ_score: float | None, cfg: dict) -> tuple[bool, str]:
    """Champion/challenger con piso: un retador bajo el piso no se promueve aunque no haya
    champion (antes, el primer modelo entraba siempre) ni aunque empate con uno malo."""
    fallas = bajo_el_piso(metrics, cfg)
    if fallas:
        return False, "bajo el piso de calidad: " + ", ".join(fallas)
    metric = cfg["promotion"]["metric"]
    if champ_score is None:
        return True, "primer modelo que cumple el piso"
    if metrics[metric] >= champ_score + cfg["promotion"]["min_improvement"]:
        return True, f"{metric} {metrics[metric]:.4f} vs champion {champ_score:.4f}"
    return False, f"{metric} {metrics[metric]:.4f} empeora al champion {champ_score:.4f}"


def run(config_path: str = "config.yml") -> dict:
    cfg = load_config(config_path)
    target = cfg["data"]["target"]
    t0 = time.time()

    train = storage.read_csv(cfg["data"]["train_path"])
    test = storage.read_csv(cfg["data"]["test_path"])
    log.info("Ingesta: train=%d test=%d", len(train), len(test))

    X_train, y_train = prepare(train), train[target]
    X_test, y_test = prepare(test), test[target]

    pipe = build_pipeline(cfg["model"]["params"])
    pipe.fit(X_train, y_train)
    metrics = evaluate(pipe, X_test, y_test, cfg)
    log.info("Evaluación: ROC-AUC=%.4f PR-AUC=%.4f recall@review=%.3f",
             metrics["roc_auc"], metrics["pr_auc"], metrics["recall_at_review"])
    print(metrics["report"])

    version = datetime.now(timezone.utc).strftime("v%Y%m%d-%H%M%S")
    prefix = f"{cfg['model']['store_path'].rstrip('/')}"
    buf = io.BytesIO()
    joblib.dump(pipe, buf)
    storage.write_bytes(f"{prefix}/{version}/model.joblib", buf.getvalue())
    storage.write_json(f"{prefix}/{version}/reference.json", reference_profile(X_train))
    metrics_out = {k: v for k, v in metrics.items() if k != "report"}
    metrics_out.update(version=version, model=cfg["model"]["name"], params=cfg["model"]["params"],
                       train_rows=len(train), train_seconds=round(time.time() - t0, 1))
    storage.write_json(f"{prefix}/{version}/metrics.json", metrics_out)

    # Champion / challenger
    registry = storage.read_json(f"{prefix}/registry.json", default={"champion": None, "history": []})
    metric = cfg["promotion"]["metric"]
    champ = registry.get("champion")
    champ_score = None
    if champ:
        champ_metrics = storage.read_json(f"{prefix}/{champ}/metrics.json", default={})
        champ_score = champ_metrics.get(metric)
    promoted, motivo = decidir_promocion(metrics, champ_score, cfg)
    registry["history"].append({"version": version, metric: metrics[metric], "promoted": promoted,
                                "motivo": motivo, "at": datetime.now(timezone.utc).isoformat()})
    if promoted:
        registry["champion"] = version
    storage.write_json(f"{prefix}/registry.json", registry)
    log.info("Versión %s registrada. Promovida=%s (%s; champion previo=%s)",
             version, promoted, motivo, champ)

    _log_mlflow(cfg, metrics_out)
    return {"version": version, "promoted": promoted, **metrics_out}


def _log_mlflow(cfg, metrics):
    """Tracking opcional con MLflow (como en el Taller 3) si está instalado."""
    if os.getenv("DISABLE_MLFLOW"):
        return
    try:
        import mlflow
    except ImportError:
        return
    mlflow.set_experiment("fraudguard")
    with mlflow.start_run(run_name=metrics["version"]):
        mlflow.log_params(cfg["model"]["params"])
        mlflow.log_metrics({k: v for k, v in metrics.items() if isinstance(v, float)})
        mlflow.set_tag("version", metrics["version"])


if __name__ == "__main__":
    run()
