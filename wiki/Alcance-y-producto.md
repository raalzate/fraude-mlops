# Alcance y producto

## Qué decide

Por cada transacción, la API devuelve una probabilidad de fraude y una decisión:

| Probabilidad | Decisión | Acción del banco |
|---|---|---|
| < 0,60 | **APROBAR** | pasa |
| ≥ 0,60 | **REVISAR** | *step-up*: OTP o llamada |
| ≥ 0,90 | **BLOQUEAR** | se bloquea y se alerta por SNS |

Los umbrales viven en `proyect/config.yml` (`decision.review_threshold`, `decision.block_threshold`) y
el código los lee por clave: lo hace cumplir la regla **FUENTEUNICA** del arnés.

## Endpoints

| Ruta | Qué hace |
|---|---|
| `POST /predict` | una transacción → probabilidad + decisión |
| `POST /predict/batch` | lote de transacciones |
| `GET /health` | estado y versión del champion cargado |
| `GET /model` | métricas del champion |
| `GET /` | demo web |

## Variables

Monto y monto promedio a 30 días, hora y día, canal (APP, PSE, BREB, POS), tipo de comercio, ciudad,
dispositivo nuevo, intentos fallidos de login, distancia, transacciones en 24 h, antigüedad de la
cuenta e internacional. Las define `proyect/src/features.py`.

## Resultados del prototipo

Test con 30.000 transacciones (1,8 % fraude): **ROC-AUC 0,944 · PR-AUC 0,537 · recall 79 %** en el
umbral de revisión; 57 % de los fraudes bloqueados automáticamente con precisión del 47 %.

## Fuera de alcance

Datos reales, explicabilidad por transacción, umbrales por canal. Lo que viene está en los
milestones de GitHub (ver [[Trabajo en GitHub]]).
