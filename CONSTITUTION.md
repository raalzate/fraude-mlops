# Constitución — FraudGuard

**Versión 1.1.0** · Principios que no se negocian. Lo demás (convenciones, dominio, cómo se hacen
las cosas) vive en `CLAUDE.md`; el arnés que los hace cumplir, en `docs/arnes.md`.

Cada principio dice su **fuerza**:

- **BLOCKING** — hay un comando que falla si se viola. No hay excepción por prisa.
- **REVIEW** — no es verificable por máquina todavía; lo evalúa el subagente `reviewer`.

> **Regla de honestidad:** un principio BLOCKING **nombra el comando** que falla. Si no podés
> nombrarlo, el principio es REVIEW. Etiquetar de BLOCKING lo que nadie verifica es la forma más
> rápida de que nadie crea en esta constitución.

Enmendar esta constitución es un commit propio, con el número de versión subido y el motivo en el
cuerpo. Un principio que nadie hace cumplir se borra o se convierte en mecanismo.

---

## P1 — Nada se entrega sin gate verde · BLOCKING

Test verde ≠ lint verde ≠ entregable. El entregable es el gate completo: self-test del arnés,
link-check, lint de convenciones, ruff, pytest y los mocks de infra. Una señal **omitida** no es verde.

*Mecanismo:* `node scripts/gate.mjs`, el hook `Stop` (`.claude/hooks/gate-stop.mjs`) y el job
`gate` de `.github/workflows/ci.yml`.

## P2 — Integridad de aserciones · BLOCKING

Jamás se ajusta una aserción para que un test pase. Si el test es correcto, se arregla producción.
Si el test es incorrecto, se corrige **en un commit aparte** con la justificación en el mensaje.

*Mecanismo:* el propio test + revisión del diff (`reviewer`). Falsear esto exige mentir en un commit.

## P3 — Cambio de comportamiento con prueba · BLOCKING (piso) + REVIEW (cada función)

`proyect/src/`, `app/` y `monitor/` son el comportamiento del producto. Toda función nueva o
cambio de comportamiento llega con su prueba en `proyect/tests/`.

*Mecanismo:* la señal `pytest` del gate corre con `--cov-fail-under=75` sobre `src`, `app` y
`monitor` (`node scripts/gate.mjs`): bajar la cobertura total es rojo. Que **cada** función nueva
tenga su prueba sigue siendo REVIEW (`reviewer`): un piso global no ve una función sin probar
compensada por otra muy probada.

## P4 — Offline primero, datos sintéticos · BLOCKING

Entrenamiento, drift y API corren sin AWS: sin `BUCKET` el almacenamiento es disco local. El núcleo
`src/` no depende de la API ni de la nube. En el repo sólo hay datos sintéticos (Ley 1581 de 2012).

*Mecanismo:* regla PUREZA de `node scripts/repo-lint.mjs` (`src/` sin fastapi/boto3/pulumi salvo
`storage.py`) + `pytest`, que entrena, predice y mide drift sin credenciales
(`test_storage.py` verifica que sin `BUCKET` ni se importa boto3). Los datos reales: la forma
es BLOCKING (`test_datos.py` rechaza columnas de datos personales: nombre, cédula, correo,
teléfono…); el contenido es REVIEW (ninguna máquina distingue un CSV real de uno sintético).

## P5 — La configuración es la superficie de decisión · BLOCKING

Umbrales de decisión (revisar/bloquear), parámetros del modelo, promoción champion/challenger y
umbrales de drift se declaran en `proyect/config.yml`. El código los lee por clave.

*Mecanismo:* regla FUENTEUNICA `UMBRALES` de `node scripts/repo-lint.mjs`.

## P6 — Rutas protegidas · BLOCKING

`.env*`, `.git/`, el registro de modelos (`proyect/models/`), los CSV generados, la
configuración de stacks de Pulumi y los derivados no los edita el agente. Excepción legítima: la
pide el humano y el cambio lo hace él.

*Mecanismo:* `.claude/hooks/protected-paths.mjs` + `.githooks/pre-commit`.

## P7 — Acciones amplias e irreversibles: dry-run y confirmación · BLOCKING

Antes de borrar, mover o reescribir en lote: commit o backup previo, mostrar la lista, esperar
confirmación. Destruir la infraestructura (`deploy.sh destroy`, `pulumi destroy`) es del humano;
desplegar o lanzar jobs Fargate lo confirma el humano.

*Mecanismo:* `.claude/hooks/bash-guard.mjs` y `.claude/hooks/deploy-guard.mjs` (`bash.deny`,
`bash.ask` y `deploy` del config), con muestra por regla en `node scripts/harness-selftest.mjs`.

## P8 — Conducta ante el error · REVIEW

Leer la salida real (archivo, línea, mensaje) antes de reintentar; reintentar sólo con hipótesis
nueva; presupuesto de **2 intentos** sobre el mismo error, y al tercero se para y se escala con el
diagnóstico. Fallar rápido y con causa vale más que degradar en silencio.

## P9 — Cada incidente deja infraestructura · BLOCKING

Un problema que costó tiempo termina en el mecanismo más fuerte disponible (test > hook/lint >
comando > markdown), y esa mejora pasa el gate antes de quedar. `/lesson <incidente>` es el ciclo.

*Mecanismo:* regla INCIDENTE de `scripts/repo-lint.mjs` — todo gotcha declara
**Síntoma / Causa / Regla / Mecanismo**.

## P10 — Ningún modelo bajo el piso de calidad es champion · BLOCKING

Con 1,8 % de fraude, *accuracy* no dice nada: el modelo se juzga por ROC-AUC, PR-AUC y recall en
el umbral de revisión, contra el piso declarado en `proyect/config.yml → quality`. Un modelo bajo
el piso se registra (con su motivo) pero no se promueve, ni siquiera el primero.

*Mecanismo:* `proyect/tests/test_calidad_modelo.py` en la señal `pytest` de
`node scripts/gate.mjs` (rojo si el champion registrado no cumple el piso) + `decidir_promocion` en
`proyect/src/train.py` + regla FUENTEUNICA `CALIDAD` de `node scripts/repo-lint.mjs`. Que el piso
sea el correcto para el negocio: REVIEW del humano.

---

### Historial

| Versión | Fecha | Cambio |
|---|---|---|
| 1.0.0 | 2026-12-10 | Primera versión, al portar el arnés agent-harness. |
| 1.1.0 | 2026-12-10 | P3 gana mecanismo (piso de cobertura 75 %); P4 verifica columnas de datos personales; nuevo P10 (calidad del modelo). |
