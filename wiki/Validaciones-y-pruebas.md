# Validaciones y pruebas

Antes del arnés había **5 pruebas** del camino feliz. La calidad del modelo, el esquema de los
datos y el contrato de la API los verificaba un humano mirando, o nadie. Ahora cada capa tiene su
prueba y el gate falla si algo de esto se rompe.

## La pirámide, por capa

| Capa | Archivo | Qué fija |
|---|---|---|
| Features | `proyect/tests/test_features.py` | limpieza sin NaN, features derivadas, orden de columnas, no muta la entrada |
| Storage | `proyect/tests/test_storage.py` | sin `BUCKET` todo va a disco y **ni se importa boto3** (P4) |
| Entrenamiento | `proyect/tests/test_entrenamiento.py` | `src.train` de punta a punta en un directorio temporal: registra versión, promueve o no según el piso |
| Calidad del modelo | `proyect/tests/test_calidad_modelo.py` | el champion registrado cumple el piso de `config.yml → quality`; champion/challenger en los bordes |
| Drift | `proyect/tests/test_drift.py` | propiedades del PSI, categorías ausentes, valores fuera de rango, el lote de producción dispara la alerta |
| API | `proyect/tests/test_api_contrato.py` | esquema de `/predict`, decisión en los bordes leída de config, `/model`, validación 422, límites del batch |
| Datos | `proyect/tests/test_datos.py` | esquema de los CSV, **sin columnas de datos personales** (Ley 1581), categorías que la API acepta, generador reproducible |
| Infraestructura | `infra/test_infra.py` | mocks de Pulumi: circuit breaker, multi-AZ, tareas no públicas, contrato entre proyectos |

## El piso de calidad del modelo

```yaml
# proyect/config.yml
quality:
  min_roc_auc: 0.90
  min_pr_auc: 0.45
  min_recall_at_review: 0.70
```

- `decidir_promocion` (en `proyect/src/train.py`) no promueve a champion un modelo bajo el piso,
  **ni siquiera el primero** (antes, el primer modelo entraba siempre).
- `test_el_champion_registrado_cumple_el_piso` pone el gate rojo si el champion de `models/` no lo
  cumple. Subir `min_pr_auc` a 0,60 con el champion actual (PR-AUC 0,537) lo demuestra: 3 rojos.
- La regla **FUENTEUNICA** `CALIDAD` impide que otro módulo cablee otro piso.

## Cobertura como señal

La señal `pytest` corre con `--cov-fail-under=75` sobre `src`, `app` y `monitor` (medido: 80 %).
El principio P3 (*cambio de comportamiento con prueba*) deja de ser sólo revisión: bajar la
cobertura pone el gate rojo.

## El entorno de las pruebas

`node scripts/en-app.mjs python …` usa `proyect/.venv` si existe (creado desde
`proyect/requirements-dev.txt`, igual que CI). Con el python del sistema, scikit-learn era 1.7.2 y el
modelo se serializó con 1.9.1: la advertencia `InconsistentVersionWarning` salía en cada corrida.

```bash
python3 -m venv proyect/.venv && proyect/.venv/bin/pip install -r proyect/requirements-dev.txt
node scripts/gate.mjs
```

## Seguridad, como señales del gate

| Señal | Qué atrapa | Comando |
|---|---|---|
| `secretos` | claves AWS, tokens de GitHub/Slack, claves privadas, contraseñas literales en archivos versionados (autoprueba con cebos, sin red) | `node scripts/secretos.mjs` |
| `bandit (SAST)` | patrones inseguros en `src/`, `app/`, `monitor/` (severidad media o más) | `node scripts/en-app.mjs python -m bandit -q -r src app monitor -ll` |
| `pip-audit (dependencias)` | versiones instaladas (las exactas de `requirements.txt` más las herramientas) con vulnerabilidades conocidas | `node scripts/en-app.mjs python -m pip_audit --cache-dir .cache/pip-audit` |
| `infra: pulumi mocks` | rol de la tarea con mínimo privilegio (sin `*` salvo con `Condition`), bucket cifrado y sin acceso público, ningún puerto de administración abierto a internet | `node scripts/en-app.mjs --proyecto infra venv-python -m pytest -q test_infra.py` |

Un falso positivo legítimo de `secretos` (un ejemplo en la documentación) se marca en la misma
línea con `secretos:ignorar`: queda visible en el diff y se revisa en el PR.

La imagen corre como usuario sin privilegios (`USER appuser` en `proyect/Dockerfile`).

Ver [[Arnés y proceso de desarrollo]].
