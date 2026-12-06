"""Monitoreo de data drift / prediction drift (tarea programada diaria en ECS Fargate).

1. Toma las transacciones recientes guardadas por la API en DynamoDB
   (si hay pocas, usa el lote de producción simulado data/production.csv).
2. Calcula el PSI (Population Stability Index) de cada variable contra el perfil de
   referencia guardado junto al modelo champion.
3. Publica un reporte HTML/JSON en S3, envía la métrica DataDriftShare a CloudWatch
   y alerta por SNS si el drift supera el umbral (señal para reentrenar).
"""
from __future__ import annotations

import html
import logging
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import yaml

from src import storage
from src.features import FEATURES, RAW_INPUT, prepare

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("drift")
EPS = 1e-4


def psi(expected: np.ndarray, actual: np.ndarray) -> float:
    e = np.clip(np.asarray(expected, float), EPS, None)
    a = np.clip(np.asarray(actual, float), EPS, None)
    return float(np.sum((a - e) * np.log(a / e)))


def feature_psi(ref: dict, s: pd.Series) -> float:
    if ref["type"] == "cat":
        cats = list(ref["freq"].keys())
        cur = s.astype(str).value_counts(normalize=True)
        return psi([ref["freq"][c] for c in cats], [cur.get(c, 0.0) for c in cats])
    edges = np.array(ref["edges"], float)
    counts, _ = np.histogram(np.clip(s.astype(float), edges[0], edges[-1]), bins=edges)
    return psi(ref["freq"], counts / max(counts.sum(), 1))


def recent_from_dynamo(limit: int = 20_000) -> pd.DataFrame:
    table_name = os.getenv("TABLE_NAME")
    if not table_name:
        return pd.DataFrame()
    import boto3
    table = boto3.resource("dynamodb").Table(table_name)
    items, kwargs = [], {}
    while len(items) < limit:
        resp = table.scan(**kwargs)
        items += resp["Items"]
        if "LastEvaluatedKey" not in resp:
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    df = pd.DataFrame(items)
    for c in df.columns:
        if c not in ("canal", "tipo_comercio", "ciudad", "decision", "transaction_id",
                     "model_version", "created_at"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def render_html(rows, share, source, n, version, alert) -> str:
    trs = "".join(
        f"<tr><td>{html.escape(f)}</td><td>{v:.3f}</td>"
        f"<td style='color:{'#b42318' if v > t else '#1d7a46'}'>{'DRIFT' if v > t else 'OK'}</td></tr>"
        for f, v, t in rows)
    return f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>Drift FraudGuard</title>
<style>body{{font-family:system-ui;margin:24px;max-width:760px}}td,th{{padding:4px 12px;border-bottom:1px solid #ddd;text-align:left}}</style></head>
<body><h1>Reporte de drift — FraudGuard</h1>
<p>Fecha: {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} · Modelo: {html.escape(version)} · Fuente: {source} ({n} transacciones)</p>
<h2 style="color:{'#b42318' if alert else '#1d7a46'}">Variables con drift: {share:.0%} {'— SE RECOMIENDA REENTRENAR' if alert else ''}</h2>
<table><tr><th>Variable</th><th>PSI</th><th>Estado</th></tr>{trs}</table>
<p>PSI &lt; 0.1 estable · 0.1–0.2 moderado · &gt; 0.2 drift significativo.</p></body></html>"""


def run(config_path: str = "config.yml") -> dict:
    cfg = yaml.safe_load(open(config_path))
    models = cfg["model"]["store_path"].rstrip("/")
    version = storage.read_json(f"{models}/registry.json")["champion"]
    reference = storage.read_json(f"{models}/{version}/reference.json")

    cur = recent_from_dynamo()
    source = "DynamoDB (tráfico real de la API)"
    min_rows = int(os.getenv("MIN_ROWS", "500"))
    if len(cur) < min_rows:
        cur = storage.read_csv(cfg["data"]["production_path"])
        source = "lote de producción simulado (data/production.csv)"
    X = prepare(cur[RAW_INPUT])

    t = cfg["monitoring"]["psi_threshold"]
    rows = [(f, feature_psi(reference[f], X[f]), t) for f in FEATURES]
    rows.sort(key=lambda r: -r[1])
    share = sum(v > t for _, v, _ in rows) / len(rows)
    alert = share > cfg["monitoring"]["drift_share_alert"]
    log.info("Drift share=%.2f alerta=%s fuente=%s n=%d", share, alert, source, len(X))

    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    report = {"timestamp": ts, "model_version": version, "source": source, "rows": len(X),
              "drift_share": share, "alert": alert, "psi": {f: v for f, v, _ in rows}}
    storage.write_json(f"reports/drift-{ts}.json", report)
    storage.write_bytes(f"reports/drift-{ts}.html",
                        render_html(rows, share, source, len(X), version, alert).encode(), "text/html")
    storage.write_bytes("reports/latest.html",
                        render_html(rows, share, source, len(X), version, alert).encode(), "text/html")

    ns, topic = os.getenv("METRICS_NS"), os.getenv("TOPIC_ARN")
    if ns or topic:
        import boto3
        if ns:
            boto3.client("cloudwatch").put_metric_data(Namespace=ns, MetricData=[
                {"MetricName": "DataDriftShare", "Value": share, "Unit": "None"},
                {"MetricName": "MaxFeaturePSI", "Value": rows[0][1], "Unit": "None"}])
        if topic and alert:
            top = ", ".join(f"{f} ({v:.2f})" for f, v, _ in rows[:5])
            boto3.client("sns").publish(
                TopicArn=topic, Subject="FraudGuard: data drift detectado",
                Message=f"{share:.0%} de las variables con PSI>{t}. Top: {top}.\n"
                        f"Reporte: s3://{os.getenv('BUCKET')}/reports/drift-{ts}.html\n"
                        f"Se recomienda ejecutar el reentrenamiento.")
    return report


if __name__ == "__main__":
    r = run()
    print({k: v for k, v in r.items() if k != "psi"})
