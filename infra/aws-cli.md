# Replicar la infraestructura con AWS CLI

La fuente de verdad de la infraestructura es el programa Pulumi (`infra/__main__.py`) y se
despliega con `deploy.sh`. Este documento es su **traducción paso a paso a AWS CLI**: sirve para
entender qué crea cada línea del IaC, para replicarla en una cuenta sin Pulumi o para auditarla
recurso por recurso.

> Lo que se crea con estos comandos **no queda en el estado de Pulumi**: `deploy.sh` no lo ve ni
> lo destruye. Por eso se etiqueta `ManagedBy=aws-cli` y se borra con la sección final. No mezcles
> los dos caminos sobre el mismo `STACK`.

Orden de creación = orden de dependencias del programa Pulumi. Cada sección nombra el bloque de
`__main__.py` que replica. Se corre desde la raíz del repo, con Docker y credenciales
(`AWS_PROFILE=...`). Costo: ~US$2–3/día mientras exista (ALB + 2 tareas Fargate 24/7).

## 0. Variables

```bash
export AWS_REGION=us-east-2
STACK=prod                                  # o dev: prefija TODO, como pulumi.get_stack()
NAME=fraudguard-$STACK
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
ALERT_EMAIL=tu@correo.com                   # opcional: suscripción de alertas
TAGS='Key=Project,Value=FraudGuard Key=Course,Value=Univalle-MLOps Key=ManagedBy,Value=aws-cli'
TAGS_JSON='[{"Key":"Project","Value":"FraudGuard"},{"Key":"Course","Value":"Univalle-MLOps"},{"Key":"ManagedBy","Value":"aws-cli"}]'
TMP=$(mktemp -d)
```

## 1. S3 — data lake, registro de modelos y reportes (`# S3`)

Pulumi usa `bucket_prefix` (sufijo aleatorio); acá el nombre se hace único con la cuenta.

```bash
BUCKET=$NAME-ml-$ACCOUNT
aws s3api create-bucket --bucket $BUCKET \
  --create-bucket-configuration LocationConstraint=$AWS_REGION   # en us-east-1: sin esta opción
aws s3api put-bucket-tagging --bucket $BUCKET --tagging "{\"TagSet\":$TAGS_JSON}"
aws s3api put-bucket-versioning --bucket $BUCKET --versioning-configuration Status=Enabled
aws s3api put-bucket-encryption --bucket $BUCKET --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws s3api put-public-access-block --bucket $BUCKET --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-lifecycle-configuration --bucket $BUCKET --lifecycle-configuration '{"Rules":[
  {"ID":"expire-reports","Status":"Enabled","Filter":{"Prefix":"reports/"},"Expiration":{"Days":90}},
  {"ID":"old-versions","Status":"Enabled","Filter":{},"NoncurrentVersionExpiration":{"NoncurrentDays":30}}]}'

# Bootstrap: datos sintéticos y modelo inicial (las mismas claves que seed_files)
aws s3 sync proyect/data   s3://$BUCKET/data   --exclude '*' --include '*.csv'
aws s3 sync proyect/models s3://$BUCKET/models
```

## 2. DynamoDB — log de predicciones (`# DynamoDB`)

```bash
TABLE=$NAME-predictions
aws dynamodb create-table --table-name $TABLE --billing-mode PAY_PER_REQUEST \
  --attribute-definitions AttributeName=transaction_id,AttributeType=S \
  --key-schema AttributeName=transaction_id,KeyType=HASH --tags $TAGS
aws dynamodb wait table-exists --table-name $TABLE
aws dynamodb update-time-to-live --table-name $TABLE \
  --time-to-live-specification Enabled=true,AttributeName=expires_at
aws dynamodb update-continuous-backups --table-name $TABLE \
  --point-in-time-recovery-specification PointInTimeRecoveryEnabled=true
TABLE_ARN=$(aws dynamodb describe-table --table-name $TABLE --query Table.TableArn --output text)
```

## 3. SNS — alertas de fraude, drift y presupuesto (`# SNS`)

```bash
TOPIC_ARN=$(aws sns create-topic --name $NAME-alerts --tags $TAGS --query TopicArn --output text)
[ -n "$ALERT_EMAIL" ] && aws sns subscribe --topic-arn $TOPIC_ARN --protocol email \
  --notification-endpoint "$ALERT_EMAIL"      # hay que confirmar el correo
```

## 4. ECR + imagen Docker (`# ECR+Docker`)

Una sola imagen para los tres roles (API, entrenamiento, drift).

```bash
aws ecr create-repository --repository-name $NAME \
  --image-scanning-configuration scanOnPush=true --tags $TAGS
aws ecr put-lifecycle-policy --repository-name $NAME --lifecycle-policy-text '{"rules":[
  {"rulePriority":1,"description":"Conservar 10 imágenes","selection":{"tagStatus":"any",
   "countType":"imageCountMoreThan","countNumber":10},"action":{"type":"expire"}}]}'
REGISTRY=$ACCOUNT.dkr.ecr.$AWS_REGION.amazonaws.com
aws ecr get-login-password | docker login --username AWS --password-stdin $REGISTRY
docker build --platform linux/amd64 -t $REGISTRY/$NAME:latest proyect
docker push $REGISTRY/$NAME:latest
# Despliegue inmutable (como image.repo_digest): las tareas apuntan al digest, no a :latest
IMAGE=$REGISTRY/$NAME@$(aws ecr describe-images --repository-name $NAME --image-ids imageTag=latest \
  --query 'imageDetails[0].imageDigest' --output text)
```

## 5. IAM — rol de ejecución y rol de la tarea, mínimo privilegio (`# IAM`)

```bash
cat > $TMP/assume-ecs.json <<'JSON'
{"Version":"2012-10-17","Statement":[{"Effect":"Allow",
 "Principal":{"Service":"ecs-tasks.amazonaws.com"},"Action":"sts:AssumeRole"}]}
JSON
EXEC_ROLE_ARN=$(aws iam create-role --role-name $NAME-task-exec \
  --assume-role-policy-document file://$TMP/assume-ecs.json --tags $TAGS --query Role.Arn --output text)
aws iam attach-role-policy --role-name $NAME-task-exec \
  --policy-arn arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy

TASK_ROLE_ARN=$(aws iam create-role --role-name $NAME-task \
  --assume-role-policy-document file://$TMP/assume-ecs.json --tags $TAGS --query Role.Arn --output text)
cat > $TMP/task-policy.json <<JSON
{"Version":"2012-10-17","Statement":[
 {"Effect":"Allow","Action":["s3:GetObject","s3:PutObject"],"Resource":"arn:aws:s3:::$BUCKET/*"},
 {"Effect":"Allow","Action":["s3:ListBucket"],"Resource":"arn:aws:s3:::$BUCKET"},
 {"Effect":"Allow","Action":["dynamodb:PutItem","dynamodb:BatchWriteItem","dynamodb:Scan","dynamodb:GetItem"],
  "Resource":"$TABLE_ARN"},
 {"Effect":"Allow","Action":"sns:Publish","Resource":"$TOPIC_ARN"},
 {"Effect":"Allow","Action":"cloudwatch:PutMetricData","Resource":"*",
  "Condition":{"StringEquals":{"cloudwatch:namespace":"FraudGuard"}}}]}
JSON
aws iam put-role-policy --role-name $NAME-task --policy-name $NAME-task-policy \
  --policy-document file://$TMP/task-policy.json
```

## 6. Red — VPC por defecto y security groups (`# Network`)

```bash
VPC_ID=$(aws ec2 describe-vpcs --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
SUBNETS=$(aws ec2 describe-subnets --filters Name=vpc-id,Values=$VPC_ID Name=default-for-az,Values=true \
  --query 'Subnets[].SubnetId' --output text)
SUBNETS_CSV=$(echo $SUBNETS | tr ' ' ',')

ALB_SG=$(aws ec2 create-security-group --group-name $NAME-alb-sg --vpc-id $VPC_ID \
  --description "FraudGuard ALB - HTTP publico" --query GroupId --output text)
aws ec2 authorize-security-group-ingress --group-id $ALB_SG --protocol tcp --port 80 --cidr 0.0.0.0/0

TASK_SG=$(aws ec2 create-security-group --group-name $NAME-task-sg --vpc-id $VPC_ID \
  --description "FraudGuard tareas - solo desde el ALB" --query GroupId --output text)
aws ec2 authorize-security-group-ingress --group-id $TASK_SG --protocol tcp --port 8000 \
  --source-group $ALB_SG
aws ec2 create-tags --resources $ALB_SG $TASK_SG --tags $TAGS
# La salida (egress) a todo ya viene permitida por defecto en un security group nuevo.
```

## 7. ALB — entrada HTTP a la API (`# Network`, ALB + target group + listener)

```bash
ALB_ARN=$(aws elbv2 create-load-balancer --name $NAME-alb --type application \
  --subnets $SUBNETS --security-groups $ALB_SG --tags $TAGS \
  --query 'LoadBalancers[0].LoadBalancerArn' --output text)
TG_ARN=$(aws elbv2 create-target-group --name $NAME-api-tg --protocol HTTP --port 8000 \
  --target-type ip --vpc-id $VPC_ID --health-check-path /health --health-check-interval-seconds 15 \
  --healthy-threshold-count 2 --unhealthy-threshold-count 3 --health-check-timeout-seconds 5 \
  --matcher HttpCode=200 --tags $TAGS --query 'TargetGroups[0].TargetGroupArn' --output text)
aws elbv2 modify-target-group-attributes --target-group-arn $TG_ARN \
  --attributes Key=deregistration_delay.timeout_seconds,Value=30
aws elbv2 create-listener --load-balancer-arn $ALB_ARN --protocol HTTP --port 80 \
  --default-actions Type=forward,TargetGroupArn=$TG_ARN
```

## 8. ECS Fargate — clúster, logs, task definitions y servicio (`# ECS`)

```bash
aws ecs create-cluster --cluster-name $NAME --settings name=containerInsights,value=enabled --tags \
  key=Project,value=FraudGuard key=Course,value=Univalle-MLOps key=ManagedBy,value=aws-cli
aws logs create-log-group --log-group-name /ecs/$NAME --tags Project=FraudGuard,ManagedBy=aws-cli
aws logs put-retention-policy --log-group-name /ecs/$NAME --retention-in-days 14

# Una task definition por rol: misma imagen, distinto comando y tamaño
td() {  # td <rol> <cpu> <memoria> <command-json|null> <puerto|null>
  cat > $TMP/td-$1.json <<JSON
{"family":"$NAME-$1","cpu":"$2","memory":"$3","networkMode":"awsvpc",
 "requiresCompatibilities":["FARGATE"],
 "runtimePlatform":{"operatingSystemFamily":"LINUX","cpuArchitecture":"X86_64"},
 "executionRoleArn":"$EXEC_ROLE_ARN","taskRoleArn":"$TASK_ROLE_ARN",
 "tags":$(echo "$TAGS_JSON" | sed 's/"Key"/"key"/g; s/"Value"/"value"/g'),
 "containerDefinitions":[{"name":"$1","image":"$IMAGE","essential":true,
   $( [ "$4" != null ] && echo "\"command\":$4," )
   $( [ "$5" != null ] && echo "\"portMappings\":[{\"containerPort\":$5,\"protocol\":\"tcp\"}]," )
   "environment":[{"name":"BUCKET","value":"$BUCKET"},{"name":"TABLE_NAME","value":"$TABLE"},
     {"name":"TOPIC_ARN","value":"$TOPIC_ARN"},{"name":"METRICS_NS","value":"FraudGuard"},
     {"name":"AWS_DEFAULT_REGION","value":"$AWS_REGION"}],
   "logConfiguration":{"logDriver":"awslogs","options":{"awslogs-group":"/ecs/$NAME",
     "awslogs-region":"$AWS_REGION","awslogs-stream-prefix":"$1"}}}]}
JSON
  aws ecs register-task-definition --cli-input-json file://$TMP/td-$1.json \
    --query taskDefinition.taskDefinitionArn --output text
}
API_TD=$(td api 512 1024 null 8000)
TRAIN_TD=$(td train 1024 3072 '["python","-m","src.train"]' null)
DRIFT_TD=$(td drift 512 1024 '["python","-m","monitor.drift"]' null)

aws ecs create-service --cluster $NAME --service-name $NAME-api --task-definition $API_TD \
  --desired-count 2 --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[$SUBNETS_CSV],securityGroups=[$TASK_SG],assignPublicIp=ENABLED}" \
  --load-balancers targetGroupArn=$TG_ARN,containerName=api,containerPort=8000 \
  --health-check-grace-period-seconds 60 \
  --deployment-configuration 'minimumHealthyPercent=100,maximumPercent=200,deploymentCircuitBreaker={enable=true,rollback=true}' \
  --propagate-tags SERVICE \
  --tags key=Project,value=FraudGuard key=Course,value=Univalle-MLOps key=ManagedBy,value=aws-cli
```

## 9. Autoescalado 2..6 tareas por CPU y por solicitudes (`# Autoscaling`)

```bash
RES=service/$NAME/$NAME-api
aws application-autoscaling register-scalable-target --service-namespace ecs \
  --scalable-dimension ecs:service:DesiredCount --resource-id $RES --min-capacity 2 --max-capacity 6
aws application-autoscaling put-scaling-policy --service-namespace ecs \
  --scalable-dimension ecs:service:DesiredCount --resource-id $RES \
  --policy-name $NAME-api-cpu --policy-type TargetTrackingScaling \
  --target-tracking-scaling-policy-configuration '{"TargetValue":60,"ScaleInCooldown":120,"ScaleOutCooldown":60,
    "PredefinedMetricSpecification":{"PredefinedMetricType":"ECSServiceAverageCPUUtilization"}}'
ALB_SUFFIX=${ALB_ARN#*:loadbalancer/}
TG_SUFFIX=${TG_ARN##*:}
aws application-autoscaling put-scaling-policy --service-namespace ecs \
  --scalable-dimension ecs:service:DesiredCount --resource-id $RES \
  --policy-name $NAME-api-requests --policy-type TargetTrackingScaling \
  --target-tracking-scaling-policy-configuration "{\"TargetValue\":500,\"ScaleInCooldown\":120,\"ScaleOutCooldown\":60,
    \"PredefinedMetricSpecification\":{\"PredefinedMetricType\":\"ALBRequestCountPerTarget\",
    \"ResourceLabel\":\"$ALB_SUFFIX/$TG_SUFFIX\"}}"
```

## 10. EventBridge Scheduler — reentrenamiento semanal y drift diario (`# EventBridge Scheduler`)

```bash
cat > $TMP/assume-scheduler.json <<'JSON'
{"Version":"2012-10-17","Statement":[{"Effect":"Allow",
 "Principal":{"Service":"scheduler.amazonaws.com"},"Action":"sts:AssumeRole"}]}
JSON
SCHED_ROLE_ARN=$(aws iam create-role --role-name $NAME-scheduler \
  --assume-role-policy-document file://$TMP/assume-scheduler.json --tags $TAGS --query Role.Arn --output text)
cat > $TMP/scheduler-policy.json <<JSON
{"Version":"2012-10-17","Statement":[
 {"Effect":"Allow","Action":"ecs:RunTask","Resource":["${TRAIN_TD%:*}:*","${DRIFT_TD%:*}:*"]},
 {"Effect":"Allow","Action":"iam:PassRole","Resource":["$EXEC_ROLE_ARN","$TASK_ROLE_ARN"]}]}
JSON
aws iam put-role-policy --role-name $NAME-scheduler --policy-name $NAME-scheduler-policy \
  --policy-document file://$TMP/scheduler-policy.json
CLUSTER_ARN=$(aws ecs describe-clusters --clusters $NAME --query 'clusters[0].clusterArn' --output text)

programar() {  # programar <nombre> <cron> <task-def-arn>
  aws scheduler create-schedule --name $NAME-$1 --schedule-expression "$2" \
    --schedule-expression-timezone America/Bogota --flexible-time-window Mode=OFF \
    --target "{\"Arn\":\"$CLUSTER_ARN\",\"RoleArn\":\"$SCHED_ROLE_ARN\",
      \"RetryPolicy\":{\"MaximumRetryAttempts\":2},
      \"EcsParameters\":{\"TaskDefinitionArn\":\"$3\",\"LaunchType\":\"FARGATE\",
        \"NetworkConfiguration\":{\"awsvpcConfiguration\":{\"Subnets\":[\"${SUBNETS_CSV//,/\",\"}\"],
          \"SecurityGroups\":[\"$TASK_SG\"],\"AssignPublicIp\":\"ENABLED\"}}}}"
}
programar retrain-weekly 'cron(0 2 ? * MON *)' $TRAIN_TD   # lunes 2 a.m.
programar drift-daily    'cron(0 6 * * ? *)'   $DRIFT_TD   # todos los días 6 a.m.
```

## 11. CloudWatch — alarmas y dashboard (`# CloudWatch alarms`)

```bash
alarma() { aws cloudwatch put-metric-alarm --alarm-name $NAME-$1 --alarm-actions $TOPIC_ARN \
  --treat-missing-data notBreaching --tags $TAGS "${@:2}"; }
alarma 5xx --alarm-description "Errores 5xx en la API de scoring" \
  --namespace AWS/ApplicationELB --metric-name HTTPCode_Target_5XX_Count --statistic Sum \
  --period 300 --evaluation-periods 1 --threshold 5 --comparison-operator GreaterThanThreshold \
  --dimensions Name=LoadBalancer,Value=$ALB_SUFFIX
alarma latency --alarm-description "Latencia p95 > 500 ms" \
  --namespace AWS/ApplicationELB --metric-name TargetResponseTime --extended-statistic p95 \
  --period 300 --evaluation-periods 2 --threshold 0.5 --comparison-operator GreaterThanThreshold \
  --dimensions Name=LoadBalancer,Value=$ALB_SUFFIX
alarma unhealthy --alarm-description "Tareas no saludables detrás del ALB" \
  --namespace AWS/ApplicationELB --metric-name UnHealthyHostCount --statistic Maximum \
  --period 60 --evaluation-periods 3 --threshold 1 --comparison-operator GreaterThanOrEqualToThreshold \
  --dimensions Name=LoadBalancer,Value=$ALB_SUFFIX Name=TargetGroup,Value=$TG_SUFFIX
alarma drift --alarm-description "Data drift: reentrenar el modelo" \
  --namespace FraudGuard --metric-name DataDriftShare --statistic Maximum \
  --period 86400 --evaluation-periods 1 --threshold 0.15 --comparison-operator GreaterThanThreshold

aws cloudwatch put-dashboard --dashboard-name $NAME --dashboard-body "{\"widgets\":[
 {\"type\":\"metric\",\"x\":0,\"y\":0,\"width\":12,\"height\":6,\"properties\":{\"title\":\"Solicitudes y errores (ALB)\",
  \"region\":\"$AWS_REGION\",\"stat\":\"Sum\",\"period\":60,\"metrics\":[[\"AWS/ApplicationELB\",\"RequestCount\",\"LoadBalancer\",\"$ALB_SUFFIX\"],
  [\".\",\"HTTPCode_Target_5XX_Count\",\".\",\".\"]]}},
 {\"type\":\"metric\",\"x\":12,\"y\":0,\"width\":12,\"height\":6,\"properties\":{\"title\":\"Decisiones del modelo\",
  \"region\":\"$AWS_REGION\",\"stat\":\"Sum\",\"period\":300,\"metrics\":[[\"FraudGuard\",\"Decisions\",\"Decision\",\"APROBAR\"],
  [\".\",\".\",\".\",\"REVISAR\"],[\".\",\".\",\".\",\"BLOQUEAR\"]]}},
 {\"type\":\"metric\",\"x\":0,\"y\":6,\"width\":12,\"height\":6,\"properties\":{\"title\":\"Data drift\",
  \"region\":\"$AWS_REGION\",\"stat\":\"Maximum\",\"period\":86400,\"metrics\":[[\"FraudGuard\",\"DataDriftShare\"],[\".\",\"MaxFeaturePSI\"]]}}]}"
```

## 12. FinOps — presupuesto mensual filtrado por el tag (`# FinOps`)

Budgets es global (endpoint en us-east-1). El tag `Project` tiene que estar **activado como tag
de asignación de costos** en Billing para que el filtro vea gasto.

```bash
cat > $TMP/topic-policy.json <<JSON
{"Version":"2012-10-17","Statement":[
 {"Sid":"Dueno","Effect":"Allow","Principal":{"AWS":"arn:aws:iam::$ACCOUNT:root"},
  "Action":["sns:Publish","sns:Subscribe","sns:GetTopicAttributes","sns:SetTopicAttributes"],"Resource":"$TOPIC_ARN"},
 {"Sid":"Budgets","Effect":"Allow","Principal":{"Service":"budgets.amazonaws.com"},
  "Action":"sns:Publish","Resource":"$TOPIC_ARN"}]}
JSON
aws sns set-topic-attributes --topic-arn $TOPIC_ARN --attribute-name Policy \
  --attribute-value file://$TMP/topic-policy.json
aws budgets create-budget --account-id $ACCOUNT --budget "{\"BudgetName\":\"$NAME-mensual\",
  \"BudgetType\":\"COST\",\"TimeUnit\":\"MONTHLY\",\"BudgetLimit\":{\"Amount\":\"100\",\"Unit\":\"USD\"},
  \"CostFilters\":{\"TagKeyValue\":[\"user:Project\$FraudGuard\"]}}" \
  --notifications-with-subscribers "[
   {\"Notification\":{\"NotificationType\":\"ACTUAL\",\"ComparisonOperator\":\"GREATER_THAN\",\"Threshold\":80,\"ThresholdType\":\"PERCENTAGE\"},
    \"Subscribers\":[{\"SubscriptionType\":\"SNS\",\"Address\":\"$TOPIC_ARN\"}]},
   {\"Notification\":{\"NotificationType\":\"FORECASTED\",\"ComparisonOperator\":\"GREATER_THAN\",\"Threshold\":100,\"ThresholdType\":\"PERCENTAGE\"},
    \"Subscribers\":[{\"SubscriptionType\":\"SNS\",\"Address\":\"$TOPIC_ARN\"}]}]"
```

## 13. Verificar (lo mismo que hace `deploy.sh` al final)

```bash
URL=http://$(aws elbv2 describe-load-balancers --load-balancer-arns $ALB_ARN \
  --query 'LoadBalancers[0].DNSName' --output text)
aws ecs wait services-stable --cluster $NAME --services $NAME-api
curl -s $URL/health; echo
curl -s -X POST $URL/predict -H 'Content-Type: application/json' -d @proyect/samples/sospechosa.json; echo
# Job bajo demanda (como run_job.sh):
aws ecs run-task --cluster $NAME --task-definition $TRAIN_TD --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[$SUBNETS_CSV],securityGroups=[$TASK_SG],assignPublicIp=ENABLED}"
```

## 14. Destruir (orden inverso)

Destruir no tiene ctrl-Z: los modelos de S3 y el log de predicciones se pierden. Lo corre el
humano.

```bash
aws budgets delete-budget --account-id $ACCOUNT --budget-name $NAME-mensual
aws cloudwatch delete-dashboards --dashboard-names $NAME
aws cloudwatch delete-alarms --alarm-names $NAME-5xx $NAME-latency $NAME-unhealthy $NAME-drift
aws scheduler delete-schedule --name $NAME-retrain-weekly
aws scheduler delete-schedule --name $NAME-drift-daily
aws iam delete-role-policy --role-name $NAME-scheduler --policy-name $NAME-scheduler-policy
aws iam delete-role --role-name $NAME-scheduler
aws application-autoscaling deregister-scalable-target --service-namespace ecs \
  --scalable-dimension ecs:service:DesiredCount --resource-id service/$NAME/$NAME-api
aws ecs update-service --cluster $NAME --service $NAME-api --desired-count 0
aws ecs delete-service --cluster $NAME --service $NAME-api --force
aws ecs wait services-inactive --cluster $NAME --services $NAME-api
for f in api train drift; do
  for td in $(aws ecs list-task-definitions --family-prefix $NAME-$f --query taskDefinitionArns --output text); do
    aws ecs deregister-task-definition --task-definition $td >/dev/null
  done
done
aws ecs delete-cluster --cluster $NAME
aws logs delete-log-group --log-group-name /ecs/$NAME
aws elbv2 delete-load-balancer --load-balancer-arn $ALB_ARN    # borra también su listener
aws elbv2 wait load-balancers-deleted --load-balancer-arns $ALB_ARN
aws elbv2 delete-target-group --target-group-arn $TG_ARN
aws ec2 delete-security-group --group-id $TASK_SG               # puede tardar: ENIs de Fargate
aws ec2 delete-security-group --group-id $ALB_SG
aws iam delete-role-policy --role-name $NAME-task --policy-name $NAME-task-policy
aws iam delete-role --role-name $NAME-task
aws iam detach-role-policy --role-name $NAME-task-exec \
  --policy-arn arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy
aws iam delete-role --role-name $NAME-task-exec
aws ecr delete-repository --repository-name $NAME --force
aws sns delete-topic --topic-arn $TOPIC_ARN
aws dynamodb delete-table --table-name $TABLE
# Bucket versionado: hay que borrar TODAS las versiones antes del bucket (force_destroy de Pulumi)
aws s3api delete-objects --bucket $BUCKET --delete "$(aws s3api list-object-versions --bucket $BUCKET \
  --query '{Objects: [Versions[], DeleteMarkers[]][].{Key: Key, VersionId: VersionId}}' --output json)"
aws s3api delete-bucket --bucket $BUCKET
```

`delete-objects` borra hasta 1000 versiones por llamada: con un registro de modelos grande, repetir
hasta que `list-object-versions` venga vacío.
