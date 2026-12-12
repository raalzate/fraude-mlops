# Ciclo MLOps

```
generate_data.py ─► train.csv / test.csv / production.csv (sintéticos, semilla fija)
        │
        ▼
src.train ─► Pipeline (HistGradientBoosting, class_weight=balanced)
        │     métricas: ROC-AUC, PR-AUC, recall en el umbral de revisión
        ▼
models/<versión>/  model.joblib · metrics.json · reference.json
        │
        ▼  ¿el retador empeora PR-AUC más de 0,5 pts?  no → se promueve a champion
models/registry.json  ──►  la API lo recarga en caliente
        │
        ▼
monitor.drift ─► PSI por variable contra reference.json ─► reporte HTML + métrica + alerta
```

## Datos

`proyect/data/generate_data.py` genera transacciones con patrones de fraude plausibles (montos
atípicos, madrugada, dispositivo nuevo, intentos fallidos) y un lote de **producción con drift**
(más Bre-B, otra mezcla de canales) para que el monitoreo tenga algo que detectar.

Los CSV y el registro de modelos son **derivados**: se regeneran, no se editan. El arnés los
protege (`protectedPaths`): un CSV tocado a mano rompe la reproducibilidad y un champion editado a
mano es un modelo que nadie evaluó.

## Champion / challenger

`proyect/config.yml` → `promotion.metric: pr_auc`, `promotion.min_improvement: -0.005`. PR-AUC y no
accuracy: con 1,8 % de fraude, un modelo que aprueba todo tiene 98 % de accuracy.

Además, ningún modelo llega a champion bajo el **piso de calidad** (`quality` en config.yml:
ROC-AUC ≥ 0,90, PR-AUC ≥ 0,45, recall al revisar ≥ 0,70) — ver [[Validaciones y pruebas]].

## Drift

PSI (*Population Stability Index*) por variable contra el perfil de referencia del champion.
`monitoring.psi_threshold: 0.1` (relevante) y `monitoring.drift_share_alert: 0.15` (alerta si más
del 15 % de las variables derivan). En el despliegue del 28-nov-2026, el drift sobre 5.341
predicciones reales puso la alarma en ALARM con 22 % de variables con PSI > 0,1.

## Comandos

```bash
cd proyect
python data/generate_data.py     # datos
python -m src.train              # entrena y registra
python -m monitor.drift          # reporte en reports/latest.html
```
