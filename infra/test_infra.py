"""Prueba unitaria de la infraestructura con mocks de Pulumi (no requiere credenciales AWS)."""
import pulumi


class Mocks(pulumi.runtime.Mocks):
    def new_resource(self, args):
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
