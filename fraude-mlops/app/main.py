"""FraudGuard API — scoring de fraude en tiempo real para transacciones digitales.

Endpoints:
  GET  /            demo web
  GET  /health      health check (lo usa el ALB)
  GET  /model       versión y métricas del modelo en uso
  POST /predict     score de una transacción -> APROBAR / REVISAR / BLOQUEAR
  POST /predict/batch

El modelo se recarga en caliente: cada RELOAD_SECONDS se consulta el registro y,
si el reentrenamiento programado promovió un nuevo champion, se carga sin reiniciar.

Integraciones AWS (activas solo si existen las variables de entorno):
  BUCKET      S3 con el registro de modelos
  TABLE_NAME  DynamoDB donde se guarda cada predicción (auditoría + monitoreo)
  TOPIC_ARN   SNS para alertas de transacciones bloqueadas
  METRICS_NS  namespace de métricas de negocio en CloudWatch
"""
from __future__ import annotations

import io
import logging
import os
import threading
import time
import uuid
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal

import joblib
import pandas as pd
import yaml
from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from src import storage
from src.features import prepare

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("api")

CFG = yaml.safe_load(open(os.getenv("CONFIG", "config.yml")))
MODELS = CFG["model"]["store_path"].rstrip("/")
TABLE_NAME = os.getenv("TABLE_NAME")
TOPIC_ARN = os.getenv("TOPIC_ARN")
METRICS_NS = os.getenv("METRICS_NS")
TTL_DAYS = int(os.getenv("PREDICTION_TTL_DAYS", "90"))
RELOAD_SECONDS = int(os.getenv("RELOAD_SECONDS", "300"))

STATE: dict = {"model": None, "version": None, "metrics": {}}
COUNTS: Counter = Counter()
LOCK = threading.Lock()


def load_champion():
    registry = storage.read_json(f"{MODELS}/registry.json")
    if not registry or not registry.get("champion"):
        raise RuntimeError("No hay modelo champion en el registro")
    version = registry["champion"]
    model = joblib.load(io.BytesIO(storage.read_bytes(f"{MODELS}/{version}/model.joblib")))
    STATE.update(model=model, version=version,
                 metrics=storage.read_json(f"{MODELS}/{version}/metrics.json", default={}))
    log.info("Modelo cargado: %s", version)


def _flush_metrics_loop():
    """Publica cada 60 s los conteos de decisiones como métricas de CloudWatch."""
    import boto3
    cw = boto3.client("cloudwatch")
    while True:
        time.sleep(60)
        with LOCK:
            snap = dict(COUNTS)
            COUNTS.clear()
        if not snap:
            continue
        try:
            cw.put_metric_data(Namespace=METRICS_NS, MetricData=[
                {"MetricName": "Decisions", "Dimensions": [{"Name": "Decision", "Value": k}],
                 "Value": v, "Unit": "Count"} for k, v in snap.items()])
        except Exception as e:  # nunca tumbar la API por métricas
            log.warning("No se pudieron publicar métricas: %s", e)


def _hot_reload_loop():
    while True:
        time.sleep(RELOAD_SECONDS)
        try:
            reg = storage.read_json(f"{MODELS}/registry.json") or {}
            if reg.get("champion") and reg["champion"] != STATE["version"]:
                load_champion()
        except Exception as e:
            log.warning("Hot reload falló: %s", e)


@asynccontextmanager
async def lifespan(_app):
    load_champion()
    threading.Thread(target=_hot_reload_loop, daemon=True).start()
    if METRICS_NS:
        threading.Thread(target=_flush_metrics_loop, daemon=True).start()
    yield


app = FastAPI(title="FraudGuard API", version="1.0", lifespan=lifespan)


class Transaction(BaseModel):
    transaction_id: str | None = None
    monto: float = Field(..., gt=0, description="Monto en COP")
    monto_promedio_30d: float = Field(..., gt=0)
    hora: int = Field(..., ge=0, le=23)
    dia_semana: int = Field(..., ge=0, le=6)
    canal: Literal["APP", "WEB", "PSE", "BREB", "POS", "ATM"]
    tipo_comercio: Literal["ecommerce", "supermercado", "transferencia_p2p", "combustible",
                           "entretenimiento", "servicios_publicos", "apuestas"]
    ciudad: str = "Otra"
    dispositivo_nuevo: int = Field(0, ge=0, le=1)
    intentos_fallidos_login: int = Field(0, ge=0)
    distancia_km: float = Field(0, ge=0)
    txn_ultimas_24h: int = Field(0, ge=0)
    antiguedad_cuenta_dias: int = Field(..., ge=0)
    es_internacional: int = Field(0, ge=0, le=1)

    model_config = {"json_schema_extra": {"example": {
        "monto": 4_800_000, "monto_promedio_30d": 150_000, "hora": 2, "dia_semana": 5,
        "canal": "BREB", "tipo_comercio": "transferencia_p2p", "ciudad": "Bogota",
        "dispositivo_nuevo": 1, "intentos_fallidos_login": 3, "distancia_km": 120,
        "txn_ultimas_24h": 6, "antiguedad_cuenta_dias": 400, "es_internacional": 0}}}


class Prediction(BaseModel):
    transaction_id: str
    fraud_probability: float
    decision: Literal["APROBAR", "REVISAR", "BLOQUEAR"]
    model_version: str
    latency_ms: float


def decide(p: float) -> str:
    if p >= CFG["decision"]["block_threshold"]:
        return "BLOQUEAR"
    if p >= CFG["decision"]["review_threshold"]:
        return "REVISAR"
    return "APROBAR"


def score(txs: list[Transaction]) -> list[Prediction]:
    t0 = time.perf_counter()
    df = pd.DataFrame([t.model_dump(exclude={"transaction_id"}) for t in txs])
    proba = STATE["model"].predict_proba(prepare(df))[:, 1]
    ms = (time.perf_counter() - t0) * 1000
    out = []
    for t, p in zip(txs, proba):
        d = decide(float(p))
        out.append(Prediction(transaction_id=t.transaction_id or f"TX-{uuid.uuid4().hex[:12]}",
                              fraud_probability=round(float(p), 4), decision=d,
                              model_version=STATE["version"], latency_ms=round(ms, 2)))
    with LOCK:
        COUNTS.update(o.decision for o in out)
    return out


_AWS: dict = {}


def aws(kind: str, name: str):
    """Clientes boto3 reutilizables (crearlos en cada request cuesta ~100 ms de CPU)."""
    key = (kind, name)
    if key not in _AWS:
        import boto3
        _AWS[key] = getattr(boto3, kind)(name)
    return _AWS[key]


def persist(txs: list[Transaction], preds: list[Prediction]):
    """Guarda predicción + features en DynamoDB y alerta por SNS si se bloquea."""
    try:
        now = datetime.now(timezone.utc)
        if TABLE_NAME:
            table = aws("resource", "dynamodb").Table(TABLE_NAME)
            with table.batch_writer() as bw:
                for t, p in zip(txs, preds):
                    item = {k: (Decimal(str(v)) if isinstance(v, float) else v)
                            for k, v in t.model_dump(exclude={"transaction_id"}).items()}
                    item.update(transaction_id=p.transaction_id,
                                fraud_probability=Decimal(str(p.fraud_probability)),
                                decision=p.decision, model_version=p.model_version,
                                created_at=now.isoformat(),
                                expires_at=int(now.timestamp()) + TTL_DAYS * 86400)
                    bw.put_item(Item=item)
        if TOPIC_ARN:
            sns = aws("client", "sns")
            for t, p in zip(txs, preds):
                if p.decision == "BLOQUEAR":
                    sns.publish(TopicArn=TOPIC_ARN, Subject="FraudGuard: transacción bloqueada",
                                Message=(f"Transacción {p.transaction_id} bloqueada.\n"
                                         f"Probabilidad de fraude: {p.fraud_probability:.1%}\n"
                                         f"Canal: {t.canal} | Monto: ${t.monto:,.0f} COP | "
                                         f"Ciudad: {t.ciudad}\nModelo: {p.model_version}"))
    except Exception as e:
        log.warning("Persistencia/alerta falló (la respuesta ya se entregó): %s", e)


@app.get("/health")
def health():
    return {"status": "ok", "model_version": STATE["version"],
            "task": os.getenv("HOSTNAME", "local")}


@app.get("/model")
def model_info():
    return {"version": STATE["version"], "metrics": STATE["metrics"],
            "thresholds": CFG["decision"]}


@app.post("/predict", response_model=Prediction)
def predict(tx: Transaction, bg: BackgroundTasks):
    pred = score([tx])
    bg.add_task(persist, [tx], pred)
    return pred[0]


@app.post("/predict/batch", response_model=list[Prediction])
def predict_batch(txs: list[Transaction], bg: BackgroundTasks):
    if not 0 < len(txs) <= 500:
        raise HTTPException(400, "Envíe entre 1 y 500 transacciones")
    preds = score(txs)
    bg.add_task(persist, txs, preds)
    return preds


@app.get("/", include_in_schema=False)
def demo():
    return FileResponse(Path(__file__).parent / "static" / "index.html")
