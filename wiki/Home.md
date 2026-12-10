# FraudGuard — Wiki del proyecto

**FraudGuard** detecta fraude en pagos digitales colombianos (APP, PSE, Bre-B, POS) y lo opera con un
ciclo **MLOps completo en AWS**: una API que decide **APROBAR / REVISAR / BLOQUEAR** en milisegundos,
un reentrenamiento semanal con promoción *champion/challenger* y un monitoreo diario de *drift*.

Es el prototipo del **Taller 3** de la maestría (Universidad del Valle) y, además, el caso de estudio
de **ingeniería de arnés**: cómo un repo que el agente no podía tocar sin miedo pasa a tener
constitución, gate único, hooks y sandbox — una etapa por commit.

| Enlace | Qué es |
|---|---|
| https://github.com/raalzate/fraude-mlops | Código, issues y milestones |
| https://github.com/raalzate/fraude-mlops/milestones | El plan: un milestone por release o frente de trabajo |

## Mapa de la wiki

**Qué es y por qué**
- [[Contexto académico]] — el taller, el problema del fraude en Colombia y la restricción de datos (Ley 1581).
- [[Alcance y producto]] — qué decide la API, para quién, con qué umbrales.

**Cómo está hecho**
- [[Arquitectura]] — una imagen, tres roles; las capas `src/`, `app/`, `monitor/` y sus reglas.
- [[Ciclo MLOps]] — datos sintéticos, entrenamiento, champion/challenger, drift por PSI.
- [[Operación en AWS]] — ALB + ECS Fargate + S3 + DynamoDB + SNS + CloudWatch con Pulumi; la infra es un proyecto propio.
- [[Validaciones y pruebas]] — pruebas por capa, piso de calidad del modelo y cobertura como señal.

**Cómo se trabaja**
- [[Arnés y proceso de desarrollo]] — constitución, gate único, hooks, subagentes, lecciones.
- [[Trabajo en GitHub]] — milestones, issues con criterios, PR y la ruta SDD.
- [[Sandbox]] — la caja del agente: red, escritura y credenciales, en Claude Code y en un devcontainer.
- [[Demostración del arnés]] — 18 intentos reales contra los frenos y 4 autopruebas, sin red: prueba en vivo de que el arnés funciona.
- [[Estado del proyecto]] — veredicto verificado del gate y deuda conocida.

## En una frase

```
app/ (FastAPI)  ──►  src/ (features, train, storage)  ◄──  monitor/ (drift)
                         │
                         └─► storage.py: S3 si hay BUCKET, disco local si no
```

Las dependencias van `app/` y `monitor/` → `src/`, nunca al revés; y `src/` corre **offline**. Esa
regla es la que permite entrenar, medir drift y probar la API sin una sola credencial de AWS.
