# FraudGuard — detección de fraude con MLOps en AWS, con arnés de ingeniería

Detección de fraude en pagos digitales colombianos (APP, PSE, Bre-B, POS): una API que decide
**APROBAR / REVISAR / BLOQUEAR**, reentrenamiento semanal champion/challenger y monitoreo diario de
drift, desplegado en AWS con Pulumi. Prototipo del Taller 3 de la maestría (Univalle).

La documentación completa (contexto, arquitectura, ciclo MLOps, operación y arnés) vive en la
[wiki del proyecto](https://github.com/raalzate/fraude-mlops/wiki); su fuente versionada está en
[`wiki/`](wiki/Home.md) y el gate la verifica.

| Ruta | Qué es |
|---|---|
| [`proyect/`](proyect/README.md) | proyecto 1 — el producto: API, entrenamiento, drift, datos sintéticos |
| [`infra/`](infra/README.md) | proyecto 2 — la infraestructura como código (Pulumi), despliegue y jobs |
| [`wiki/`](wiki/Home.md) | la documentación del proyecto (se publica en la wiki de GitHub) |
| [`CONSTITUTION.md`](CONSTITUTION.md) · [`CLAUDE.md`](CLAUDE.md) | los principios y la guía del agente |
| [`docs/`](docs/arnes.md) | cómo está montado el arnés |

```bash
node scripts/gate.mjs        # el único entregable
```

Cada etapa de la instalación del arnés es un commit con su tag: `git tag -l 'etapa-*'`.
