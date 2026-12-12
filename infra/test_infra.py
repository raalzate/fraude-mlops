"""Prueba unitaria de la infraestructura con mocks de Pulumi (no requiere credenciales AWS)."""
import pulumi


RECURSOS = []  # (tipo, nombre, inputs) de cada recurso que el programa declara


class Mocks(pulumi.runtime.Mocks):
    def new_resource(self, args):
        RECURSOS.append((args.typ, args.name, dict(args.inputs)))
        outs = dict(args.inputs)
        rid = f"{args.name}-id"
        outs.setdefault("arn", f"arn:aws:mock:us-east-2:123456789012:{args.typ}/{args.name}")
        outs.setdefault("name", args.name)
        if args.typ == "aws:lb/loadBalancer:LoadBalancer":
            outs.update(dns_name="mock-alb.us-east-2.elb.amazonaws.com", arn_suffix="app/mock/1")
        if args.typ == "aws:lb/targetGroup:TargetGroup":
            outs.update(arn_suffix="targetgroup/mock/1")
        if args.typ == "aws:ecr/repository:Repository":
            outs.update(repository_url="123456789012.dkr.ecr.us-east-2.amazonaws.com/fg", registry_id="123")
        if args.typ == "docker:index/image:Image":
            outs.update(repo_digest="123456789012.dkr.ecr.us-east-2.amazonaws.com/fg@sha256:abc")
        if args.typ == "aws:ecs/taskDefinition:TaskDefinition":
            outs.update(arn_without_revision=f"arn:aws:ecs:us-east-2:1:task-definition/{args.name}")
        return [rid, outs]

    def call(self, args):
        t = args.token
        if t == "aws:index/getRegion:getRegion":
            return {"region": "us-east-2", "name": "us-east-2", "id": "us-east-2"}
        if t == "aws:index/getCallerIdentity:getCallerIdentity":
            return {"accountId": "123456789012", "arn": "arn", "userId": "u", "id": "1"}
        if t == "aws:ec2/getVpc:getVpc":
            return {"id": "vpc-1"}
        if t == "aws:ec2/getSubnets:getSubnets":
            return {"ids": ["subnet-a", "subnet-b", "subnet-c"], "id": "x"}
        if t == "aws:ecr/getAuthorizationToken:getAuthorizationToken":
            return {"userName": "AWS", "password": "pw", "proxyEndpoint": "x", "id": "1"}
        return {}


pulumi.runtime.set_mocks(Mocks(), project="fraudguard", stack="dev", preview=False)

import importlib.util  # noqa: E402
from pathlib import Path  # noqa: E402

_spec = importlib.util.spec_from_file_location("infra_main", Path(__file__).parent / "__main__.py")
infra = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(infra)  # ejecuta el programa Pulumi con los mocks


@pulumi.runtime.test
def test_service_has_circuit_breaker():
    def check(cb):
        assert cb["enable"] and cb["rollback"]
    return infra.service.deployment_circuit_breaker.apply(check)


@pulumi.runtime.test
def test_service_multi_az_and_count():
    def check(args):
        net, count = args
        assert len(net["subnets"]) >= 2 and count >= 2
    return pulumi.Output.all(infra.service.network_configuration, infra.service.desired_count).apply(check)


@pulumi.runtime.test
def test_tasks_not_public_directly():
    def check(ingress):
        assert all(not r.get("cidr_blocks") for r in ingress)
    return infra.task_sg.ingress.apply(check)


def test_contrato_entre_proyectos():
    # La infra sólo conoce el DIRECTORIO de la app (Dockerfile, data/, models/), nunca su código:
    # si la app se mueve o pierde el Dockerfile, esto falla acá y no a mitad de un `pulumi up`.
    assert (infra.ROOT / "Dockerfile").is_file()
    assert infra.ROOT.name == "proyect"
    assert any(infra.ROOT.joinpath("models").rglob("model.joblib"))


# ------------------------------------------------------------- buenas prácticas de IaC
import os  # noqa: E402
import stat  # noqa: E402
import subprocess  # noqa: E402

INFRA_DIR = Path(__file__).resolve().parent


def test_assets_del_bootstrap_con_ruta_relativa():
    # El estado guarda la ruta del asset y, con ignore_changes, Pulumi la vuelve a abrir en cada
    # `up`: una ruta absoluta ata el estado a la máquina que desplegó (incidente CloudShell → Mac).
    assert infra.seed_files, "sin archivos de bootstrap: la API arrancaría sin modelo"
    for key, ruta in infra.seed_files:
        assert not os.path.isabs(ruta), f"{key}: ruta absoluta en el estado ({ruta})"
        assert (INFRA_DIR / ruta).is_file(), f"{key}: {ruta} no existe desde infra/"
    assert any(k == "models/registry.json" for k, _ in infra.seed_files)


def test_providers_con_version_exacta():
    # Un rango (>=7,<8) deja que dos máquinas desplieguen con providers distintos y planes distintos.
    lineas = [x.strip() for x in (INFRA_DIR / "requirements.txt").read_text().splitlines()
              if x.strip() and not x.startswith("#")]
    assert lineas and all("==" in x for x in lineas), lineas


def _stubs(tmp_path, docker_ok=True):
    """Copia deploy.sh a un árbol falso con comandos falsos que anotan cómo los llamaron."""
    (tmp_path / "infra").mkdir()
    (tmp_path / "proyect" / "samples").mkdir(parents=True)
    (tmp_path / "proyect" / "samples" / "sospechosa.json").write_text("{}")
    (tmp_path / "infra" / "requirements.txt").write_text("")
    (tmp_path / "infra" / "venv").mkdir()  # un venv «real»: deploy.sh no lo pisa
    script = tmp_path / "infra" / "deploy.sh"
    script.write_text((INFRA_DIR / "deploy.sh").read_text())
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    log = tmp_path / "llamadas.log"
    venv = tmp_path / "fg-venv"
    (venv / "bin").mkdir(parents=True)
    falsos = {
        "aws": 'echo "aws $*" >> "$LOG"; case "$*" in *get-caller-identity*) '
               'printf "123456789012\\tarn:aws:sts::123456789012:assumed-role/X/y\\n";; esac',
        "pulumi": 'echo "pulumi $*" >> "$LOG"; [ "$1 $2" = "stack output" ] && echo "http://mock"; true',
        "curl": "true",
        "docker": "exit 0" if docker_ok else '[ "$1" = info ] && exit 1; exit 0',
    }
    for nombre, cuerpo in falsos.items():
        f = bin_ / nombre
        f.write_text(f"#!/bin/bash\n{cuerpo}\n")
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    for nombre in ("python", "pip"):
        f = venv / "bin" / nombre
        f.write_text("#!/bin/bash\ntrue\n")
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "LOG": str(log), "FG_VENV": str(venv),
           "HOME": str(tmp_path), "PULUMI_HOME": str(tmp_path / "ph")}
    return script, log, env


def _correr(script, env, *args, confirmar=None):
    if confirmar:
        env = {**env, "CONFIRMAR": confirmar}
    return subprocess.run(["bash", str(script), *args], env=env, capture_output=True, text=True,
                          timeout=60)


def test_destruir_sin_confirmar_solo_muestra_el_plan(tmp_path):
    script, log, env = _stubs(tmp_path)
    r = _correr(script, env, "destroy")
    llamadas = log.read_text()
    assert r.returncode == 3, r.stderr
    assert "--preview-only" in llamadas
    assert "--yes" not in llamadas
    assert "CONFIRMAR=dev" in r.stdout


def test_destruir_con_otro_stack_no_borra(tmp_path):
    script, log, env = _stubs(tmp_path)
    r = _correr(script, env, "destroy", confirmar="prod")
    assert r.returncode == 3 and "--yes" not in log.read_text()


def test_destruir_confirmado_con_el_nombre_del_stack(tmp_path):
    script, log, env = _stubs(tmp_path)
    r = _correr(script, env, "destroy", confirmar="dev")
    assert r.returncode == 0, r.stderr
    assert any(x.split()[:3] == ["pulumi", "destroy", "--yes"] for x in log.read_text().splitlines())


def test_up_sin_confirmar_no_aplica(tmp_path):
    script, log, env = _stubs(tmp_path)
    r = _correr(script, env)
    llamadas = log.read_text()
    assert r.returncode == 3, r.stderr
    assert "pulumi preview --refresh --diff" in llamadas
    assert "pulumi up" not in llamadas


def test_up_confirmado_aplica_con_refresh(tmp_path):
    script, log, env = _stubs(tmp_path)
    r = _correr(script, env, confirmar="dev")
    assert r.returncode == 0, r.stderr
    assert "pulumi up --yes --refresh --diff" in log.read_text()


def test_up_sin_docker_falla_antes_de_tocar_aws(tmp_path):
    script, log, env = _stubs(tmp_path, docker_ok=False)
    r = _correr(script, env, confirmar="dev")
    assert r.returncode == 1 and "daemon no responde" in r.stderr
    assert not log.exists()


def test_accion_desconocida_se_rechaza(tmp_path):
    script, _, env = _stubs(tmp_path)
    assert _correr(script, env, "borrar-todo").returncode == 2


# ------------------------------------------------------------------- seguridad de la IaC
import json as _json  # noqa: E402


def _de_tipo(tipo):
    return [(n, i) for t, n, i in RECURSOS if t == tipo]


@pulumi.runtime.test
def test_rol_de_la_tarea_con_minimo_privilegio():
    # Ni acciones ni recursos comodín: una tarea comprometida sólo toca SU bucket, SU tabla, SU topic.
    def check(_):
        politicas = _de_tipo("aws:iam/rolePolicy:RolePolicy")
        assert politicas, "sin política inline del rol de la tarea"
        for nombre, inputs in politicas:
            doc = _json.loads(inputs["policy"])
            for st in doc["Statement"]:
                acciones = st["Action"] if isinstance(st["Action"], list) else [st["Action"]]
                assert all("*" not in a for a in acciones), f"{nombre}: acción comodín {acciones}"
                recursos = st["Resource"] if isinstance(st["Resource"], list) else [st["Resource"]]
                # Algunas acciones (cloudwatch:PutMetricData) no admiten ARN: ahí «*» sólo con Condition.
                assert all(r != "*" for r in recursos) or st.get("Condition"), \
                    f"{nombre}: recurso «*» sin Condition en {acciones}"
    return infra.service.id.apply(check)


def test_bucket_cifrado_y_sin_acceso_publico():
    pab = _de_tipo("aws:s3/bucketPublicAccessBlock:BucketPublicAccessBlock")
    assert pab and all(i.get(k) for _, i in pab for k in
                       ("blockPublicAcls", "blockPublicPolicy", "ignorePublicAcls", "restrictPublicBuckets"))
    sse = _de_tipo("aws:s3/bucketServerSideEncryptionConfiguration:BucketServerSideEncryptionConfiguration")
    assert sse, "el bucket de datos y modelos no declara cifrado en reposo"


def test_ningun_security_group_abre_puertos_de_administracion():
    for nombre, inputs in _de_tipo("aws:ec2/securityGroup:SecurityGroup"):
        for regla in inputs.get("ingress", []):
            abierto = "0.0.0.0/0" in (regla.get("cidrBlocks") or [])
            puertos = range(int(regla.get("fromPort", 0)), int(regla.get("toPort", 0)) + 1)
            assert not (abierto and any(p in puertos for p in (22, 3389, 5432, 3306))), \
                f"{nombre}: puerto de administración abierto a internet"


# ------------------------------------------------------------------------------ FinOps
# Tipos que AWS no deja etiquetar (o que no generan costo propio): la lista es explícita para que
# un recurso nuevo sin tag no pase en silencio — o se etiqueta, o se justifica acá.
NO_ETIQUETABLES = {
    "aws:s3/bucketVersioning:BucketVersioning",            # configuración del bucket, no recurso
    "aws:s3/bucketServerSideEncryptionConfiguration:BucketServerSideEncryptionConfiguration",
    "aws:s3/bucketPublicAccessBlock:BucketPublicAccessBlock",
    "aws:s3/bucketLifecycleConfiguration:BucketLifecycleConfiguration",
    "aws:s3/bucketObjectv2:BucketObjectv2",                # objetos: el costo va al bucket
    "aws:iam/rolePolicyAttachment:RolePolicyAttachment",   # IAM no cobra
    "aws:iam/rolePolicy:RolePolicy",
    "aws:ecr/lifecyclePolicy:LifecyclePolicy",
    "aws:lb/listener:Listener",                            # su costo va al ALB
    "aws:appautoscaling/policy:Policy",
    "aws:sns/topicSubscription:TopicSubscription",
    "aws:sns/topicPolicy:TopicPolicy",
    "aws:cloudwatch/dashboard:Dashboard",                  # la API de dashboards no admite tags
    "aws:scheduler/schedule:Schedule",                     # EventBridge Scheduler: sin tags por schedule
    "docker:index/image:Image",                            # vive en ECR (etiquetado)
    "pulumi:providers:aws", "pulumi:providers:docker",
}


@pulumi.runtime.test
def test_todo_recurso_etiquetable_lleva_el_tag_de_costo():
    # Sin el tag, Cost Explorer y el presupuesto no ven el recurso: costo sin dueño.
    def check(_):
        sin_tag = [f"{t} {n}" for t, n, i in RECURSOS
                   if t not in NO_ETIQUETABLES and (i.get("tags") or {}).get("Project") != "FraudGuard"]
        assert not sin_tag, f"recursos sin Project=FraudGuard: {sin_tag}"
    return infra.budget.id.apply(check)


@pulumi.runtime.test
def test_presupuesto_mensual_filtrado_por_el_tag_con_dos_avisos():
    def check(_):
        (nombre, b), = _de_tipo("aws:budgets/budget:Budget")
        assert float(b["limitAmount"]) > 0 and b["timeUnit"] == "MONTHLY" and b["budgetType"] == "COST"
        assert any("user:Project$FraudGuard" in f["values"] for f in b["costFilters"]), b["costFilters"]
        tipos = sorted(n["notificationType"] for n in b["notifications"])
        assert tipos == ["ACTUAL", "FORECASTED"], tipos
        assert all(n["subscriberSnsTopicArns"] for n in b["notifications"])
    return infra.budget.id.apply(check)


# ------------------------------------------------------- crear y destruir el ambiente
# El ambiente tiene que poder destruirse entero con `deploy.sh destroy`: un bucket con objetos,
# un repositorio ECR con imágenes o una tabla con protección contra borrado hacen fallar el
# destroy a mitad de camino y dejan recursos huérfanos que siguen cobrando.
@pulumi.runtime.test
def test_destruir_no_deja_recursos_huerfanos():
    def check(_):
        (_, bucket), = _de_tipo("aws:s3/bucket:Bucket")
        assert bucket.get("forceDestroy") is True, "el bucket con objetos frena el destroy"
        (_, repo), = _de_tipo("aws:ecr/repository:Repository")
        assert repo.get("forceDelete") is True, "el repositorio con imágenes frena el destroy"
        for nombre, tabla in _de_tipo("aws:dynamodb/table:Table"):
            assert not tabla.get("deletionProtectionEnabled"), f"{nombre}: protección contra borrado"
    return infra.budget.id.apply(check)


def test_stack_prod_se_confirma_con_su_nombre(tmp_path):
    # El mismo deploy.sh crea y destruye `prod`: STACK elige el stack y CONFIRMAR debe nombrarlo.
    script, log, env = _stubs(tmp_path)
    env = {**env, "STACK": "prod"}
    assert _correr(script, env, confirmar="dev").returncode == 3
    assert "pulumi up" not in log.read_text()
    r = _correr(script, env, confirmar="prod")
    assert r.returncode == 0, r.stderr
    llamadas = log.read_text()
    assert "pulumi stack select prod --create" in llamadas
    assert "pulumi up --yes --refresh --diff" in llamadas
    r = _correr(script, env, "destroy", confirmar="prod")
    assert r.returncode == 0, r.stderr
    assert any(x.split()[:3] == ["pulumi", "destroy", "--yes"] for x in log.read_text().splitlines())


def _stubs_job(tmp_path):
    """run_job.sh con aws/pulumi falsos: anota llamadas; la tarea «termina» con exit 0."""
    (tmp_path / "infra" / "scripts").mkdir(parents=True)
    script = tmp_path / "infra" / "scripts" / "run_job.sh"
    script.write_text((INFRA_DIR / "scripts" / "run_job.sh").read_text())
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    log = tmp_path / "llamadas.log"
    falsos = {
        "aws": 'echo "aws $*" >> "$LOG"; case "$*" in *get-caller-identity*) echo 123456789012;; '
               '*run-task*) echo arn:tarea;; esac',
        "pulumi": 'echo "pulumi $*" >> "$LOG"; [ "$1 $2" = "stack output" ] && echo "--cluster c"; true',
    }
    for nombre, cuerpo in falsos.items():
        f = bin_ / nombre
        f.write_text(f"#!/bin/bash\n{cuerpo}\n")
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "LOG": str(log), "HOME": str(tmp_path),
           "PULUMI_HOME": str(tmp_path / "ph")}
    return script, log, env


def test_run_job_opera_sobre_el_stack_pedido(tmp_path):
    # Con dev y prod vivos, el job no puede caer en «el último stack seleccionado»: entra al
    # backend de estado de la cuenta y selecciona STACK (dev por defecto) antes de leer outputs.
    script, log, env = _stubs_job(tmp_path)
    r = subprocess.run(["bash", str(script), "train"], env={**env, "STACK": "prod"},
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    llamadas = log.read_text().splitlines()
    login = next(i for i, x in enumerate(llamadas) if x.startswith("pulumi login s3://"))
    select = llamadas.index("pulumi stack select prod")
    output = next(i for i, x in enumerate(llamadas) if x.startswith("pulumi stack output"))
    assert login < select < output
    assert "fraudguard-pulumi-state-123456789012-us-east-2" in llamadas[login]


def test_run_job_sin_stack_usa_dev(tmp_path):
    script, log, env = _stubs_job(tmp_path)
    r = subprocess.run(["bash", str(script), "drift"], env=env, capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, r.stderr
    assert "pulumi stack select dev" in log.read_text().splitlines()
