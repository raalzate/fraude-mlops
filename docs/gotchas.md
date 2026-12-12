# Gotchas — lo que ya nos costó horas

Formato fijo: **síntoma observable → causa raíz → regla → mecanismo que la hace fallar**.
Se escribe en el momento en que se paga, no "cuando haya tiempo" (`/lesson <incidente>`).

La línea `Mecanismo:` es obligatoria y la exige el lint (regla INCIDENTE): sin ella, la entrada es
prosa que se va a volver a pagar. Si el mecanismo es "ninguno ejecutable", **se escribe así**, con
el motivo — un hueco declarado se puede cerrar; uno tácito, no.

Higiene: si un test o un hook ya garantiza la regla, la entrada se recorta a una línea que apunta
al mecanismo. La prosa duplicada sólo gasta contexto.

---

### GOTCHA: 502 intermitentes del ALB bajo carga

Síntoma: la prueba de carga contra el ALB devolvía 502 Bad Gateway esporádicos con la API sana.
Causa:   uvicorn cerraba conexiones keep-alive a los 5 s y el ALB (timeout de inactividad 60 s) reusaba una ya cerrada.
Regla:   el keep-alive de uvicorn tiene que ser mayor que el timeout del ALB: `--timeout-keep-alive 75`.
Mecanismo: regla INVARIANTE sobre `proyect/Dockerfile` (`node scripts/repo-lint.mjs`).

### GOTCHA: la API se quedaba en 14 req/s

Síntoma: prueba de carga (28-nov-2026) con p50 alto y 14 req/s, CPU de las tareas Fargate al tope.
Causa:   se creaba un cliente boto3 (DynamoDB/SNS) en cada request: ~100 ms de CPU cada uno.
Regla:   en la API los clientes boto3 se piden con `aws(kind, name)`, que los cachea; con eso, 58 req/s.
Mecanismo: regla INVARIANTE sobre `proyect/app/main.py` + patrón `BOTO3_POR_REQUEST` (`node scripts/repo-lint.mjs`).

### GOTCHA: el segundo despliegue desde CloudShell falla por disco lleno

Síntoma: `pulumi up` falla al construir la imagen Docker en CloudShell en el segundo despliegue.
Causa:   CloudShell tiene ~16 GB; las capas de la imagen quedan en disco después de publicarla en ECR.
Regla:   `deploy.sh` libera imágenes y caché de build después de `pulumi up`.
Mecanismo: regla INVARIANTE sobre `infra/deploy.sh` (`node scripts/repo-lint.mjs`).

### GOTCHA: las señales del stack no encuentran `config.yml`

Síntoma: al portar el arnés, pytest lanzado desde la raíz del repo falla con `FileNotFoundError: config.yml`.
Causa:   el gate corre cada señal desde la raíz y sin shell; el código y sus rutas relativas viven en `proyect/`.
Regla:   toda señal del stack Python pasa por `node scripts/en-app.mjs`, que fija el directorio.
Mecanismo: el self-test (`node scripts/harness-selftest.mjs`) rechaza señales con shell, y pytest falla sin el directorio correcto.

### GOTCHA: el sandbox tumba el self-test del arnés

Síntoma: con el sandbox recién aplicado, el gate sale rojo en `harness self-test` con `listen EPERM: operation not permitted 127.0.0.1`.
Causa:   el self-test levanta un servidor local para probar el panel, y el sandbox de Claude Code prohíbe abrir puertos aunque sean de 127.0.0.1.
Regla:   la política declara `network.allowLocalBinding: true` (sólo puertos locales; la red hacia afuera sigue limitada a `allowedDomains`).
Mecanismo: el gate completo corrido dentro de la caja (`node scripts/gate.mjs`) y la señal `sandbox` (`node scripts/sandbox-check.mjs`), que exige que settings.json coincida con la política.
