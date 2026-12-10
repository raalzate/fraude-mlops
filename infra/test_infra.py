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
