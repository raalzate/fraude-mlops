"""Diagrama de arquitectura de FraudGuard (python diagrams + graphviz).  python docs/architecture.py"""
from diagrams import Cluster, Diagram, Edge
from diagrams.aws.compute import ECR, Fargate
from diagrams.aws.database import Dynamodb
from diagrams.aws.devtools import CommandLineInterface
from diagrams.aws.integration import SNS, Eventbridge
from diagrams.aws.management import Cloudwatch
from diagrams.aws.network import ELB
from diagrams.aws.storage import S3
from diagrams.onprem.client import Users

g = {"fontsize": "22", "fontname": "Helvetica", "pad": "0.5", "nodesep": "0.9", "ranksep": "1.2",
     "splines": "ortho", "bgcolor": "white"}
n = {"fontsize": "14", "fontname": "Helvetica"}
with Diagram("FraudGuard — MLOps en AWS (us-east-2)", filename="architecture", show=False,
             direction="LR", graph_attr=g, node_attr=n, outformat="png"):
    users = Users("Apps / bancos\nPOST /predict")
    with Cluster("Carril de inferencia (2+ AZ)"):
        alb = ELB("ALB")
        api = Fargate("ECS Fargate · API\n2–6 tareas autoescaladas")
    with Cluster("Datos y alertas"):
        s3 = S3("S3\nmodelos · datos · reportes")
        ddb = Dynamodb("DynamoDB\nlog de predicciones")
        sns = SNS("SNS\nalertas")
        cw = Cloudwatch("CloudWatch\nmétricas · alarmas")
    with Cluster("Ciclo MLOps"):
        sched = Eventbridge("EventBridge\nScheduler")
        train = Fargate("Job reentrenamiento\n(semanal)")
        drift = Fargate("Job drift PSI\n(diario)")
    with Cluster("IaC"):
        pulumi = CommandLineInterface("Pulumi")
        ecr = ECR("ECR")

    users >> alb >> api
    api >> s3
    api >> ddb
    api >> Edge(color="firebrick") >> sns
    api >> Edge(style="dotted") >> cw
    sched >> train >> s3
    sched >> drift >> cw
    drift >> Edge(style="dashed") >> s3
    cw >> Edge(color="firebrick") >> sns
    pulumi >> ecr >> Edge(style="dashed") >> api
