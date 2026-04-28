# DataForge Platform — Deployment Guide

## Infrastructure Overview

The DataForge platform runs on AWS and is fully managed through Infrastructure as Code (Terraform). All application workloads run on Amazon EKS (Kubernetes).

## AWS Account Structure

| Account | ID | Purpose |
|---------|-----|---------|
| dataforge-dev | 111222333444 | Development environment |
| dataforge-staging | 222333444555 | Staging and UAT |
| dataforge-prod | 333444555666 | Production workloads |
| dataforge-dr | 444555666777 | Disaster recovery (us-west-2) |
| dataforge-shared | 555666777888 | Shared services (CI/CD, monitoring) |

## Terraform Module Structure

```
infrastructure/
├── terraform/
│   ├── modules/
│   │   ├── eks/                 # EKS cluster configuration
│   │   ├── msk/                 # Managed Kafka (MSK) cluster
│   │   ├── rds/                 # PostgreSQL RDS instances
│   │   ├── elasticache/         # Redis cluster
│   │   ├── s3/                  # S3 buckets and policies
│   │   ├── vpc/                 # VPC, subnets, security groups
│   │   ├── iam/                 # IAM roles and policies
│   │   ├── monitoring/          # CloudWatch, Prometheus setup
│   │   └── vault/               # HashiCorp Vault cluster
│   ├── environments/
│   │   ├── dev/
│   │   │   ├── main.tf
│   │   │   ├── variables.tf
│   │   │   └── terraform.tfvars
│   │   ├── staging/
│   │   ├── prod/
│   │   └── dr/
│   └── backend.tf              # S3 backend for state
```

### Key Terraform Configuration (Production EKS)

```hcl
module "eks" {
  source  = "../../modules/eks"

  cluster_name    = "dataforge-prod"
  cluster_version = "1.29"
  vpc_id          = module.vpc.vpc_id
  subnet_ids      = module.vpc.private_subnet_ids

  managed_node_groups = {
    general = {
      instance_types = ["m6i.2xlarge"]
      min_size       = 6
      max_size       = 20
      desired_size   = 10
      disk_size      = 100
      labels = { workload = "general" }
    }
    spark = {
      instance_types = ["r6i.4xlarge"]
      min_size       = 4
      max_size       = 32
      desired_size   = 8
      disk_size      = 200
      labels    = { workload = "spark" }
      taints    = [{ key = "spark", value = "true", effect = "NO_SCHEDULE" }]
    }
    kafka_connect = {
      instance_types = ["m6i.xlarge"]
      min_size       = 3
      max_size       = 12
      desired_size   = 6
      labels = { workload = "kafka-connect" }
    }
  }

  tags = {
    Project     = "DataForge"
    Environment = "prod"
    ManagedBy   = "terraform"
  }
}
```

## Kubernetes Namespace Organization

| Namespace | Purpose | Components |
|-----------|---------|------------|
| `dataforge-ingestion` | Data ingestion workloads | Kafka Connect, Debezium connectors |
| `dataforge-processing` | Data processing | Spark Operator, Spark applications |
| `dataforge-orchestration` | Workflow orchestration | Airflow (MWAA integration) |
| `dataforge-api` | API services | FastAPI pods, load balancers |
| `dataforge-monitoring` | Observability stack | Prometheus, Grafana, ELK |
| `dataforge-security` | Security services | Vault, cert-manager, OPA |
| `istio-system` | Service mesh | Istio control plane |

## Kubernetes Deployment Example

### FastAPI Data Service

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: dataforge-data-api
  namespace: dataforge-api
  labels:
    app: dataforge-data-api
    version: v2.4.1
spec:
  replicas: 6
  selector:
    matchLabels:
      app: dataforge-data-api
  template:
    metadata:
      labels:
        app: dataforge-data-api
        version: v2.4.1
      annotations:
        prometheus.io/scrape: "true"
        prometheus.io/port: "8000"
        prometheus.io/path: "/metrics"
    spec:
      serviceAccountName: dataforge-api-sa
      containers:
        - name: api
          image: registry.meridian.internal/dataforge/data-api:2.4.1
          ports:
            - containerPort: 8000
          env:
            - name: DATABASE_URL
              valueFrom:
                secretKeyRef:
                  name: dataforge-db-credentials
                  key: connection-string
            - name: REDIS_URL
              valueFrom:
                secretKeyRef:
                  name: dataforge-redis-credentials
                  key: url
            - name: SNOWFLAKE_ACCOUNT
              value: "meridian-dataforge"
          resources:
            requests:
              cpu: "500m"
              memory: "1Gi"
            limits:
              cpu: "2"
              memory: "4Gi"
          readinessProbe:
            httpGet:
              path: /health
              port: 8000
            initialDelaySeconds: 10
            periodSeconds: 5
          livenessProbe:
            httpGet:
              path: /health
              port: 8000
            initialDelaySeconds: 30
            periodSeconds: 10
      topologySpreadConstraints:
        - maxSkew: 1
          topologyKey: topology.kubernetes.io/zone
          whenUnsatisfiable: DoNotSchedule
---
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: dataforge-data-api-hpa
  namespace: dataforge-api
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: dataforge-data-api
  minReplicas: 6
  maxReplicas: 20
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 70
    - type: Resource
      resource:
        name: memory
        target:
          type: Utilization
          averageUtilization: 80
```

## CI/CD Pipeline

### GitLab CI Configuration

```yaml
# .gitlab-ci.yml
stages:
  - test
  - build
  - security-scan
  - deploy-dev
  - integration-test
  - deploy-staging
  - performance-test
  - deploy-prod

variables:
  DOCKER_REGISTRY: registry.meridian.internal/dataforge

test:
  stage: test
  script:
    - pip install -r requirements-test.txt
    - pytest tests/ --cov=src --cov-report=xml
    - flake8 src/ --max-line-length=120
    - mypy src/ --strict
  coverage: '/(?i)total.*? (100(?:\.0+)?\%|[1-9]?\d(?:\.\d+)?\%)$/'

build:
  stage: build
  script:
    - docker build -t $DOCKER_REGISTRY/$CI_PROJECT_NAME:$CI_COMMIT_SHA .
    - docker push $DOCKER_REGISTRY/$CI_PROJECT_NAME:$CI_COMMIT_SHA
    - docker tag $DOCKER_REGISTRY/$CI_PROJECT_NAME:$CI_COMMIT_SHA $DOCKER_REGISTRY/$CI_PROJECT_NAME:latest
    - docker push $DOCKER_REGISTRY/$CI_PROJECT_NAME:latest

deploy-prod:
  stage: deploy-prod
  script:
    - kubectl set image deployment/$SERVICE_NAME $SERVICE_NAME=$DOCKER_REGISTRY/$CI_PROJECT_NAME:$CI_COMMIT_SHA -n dataforge-api
    - kubectl rollout status deployment/$SERVICE_NAME -n dataforge-api --timeout=300s
  environment:
    name: production
    url: https://api.dataforge.meridian.internal
  when: manual
  only:
    - main
```

## Deployment Procedures

### Standard Deployment

1. Create feature branch from `develop`
2. Implement changes with tests
3. Create merge request → triggers test pipeline
4. Code review approval (minimum 2 reviewers)
5. Merge to `develop` → auto-deploy to dev environment
6. QA validation in dev
7. Merge to `staging` → auto-deploy to staging
8. UAT sign-off from product owner
9. Merge to `main` → manual approval for prod deployment
10. Post-deployment verification (smoke tests + monitoring)

### Rollback Procedure

If issues are detected after production deployment:

1. **Immediate Rollback (< 5 minutes):**
   ```bash
   kubectl rollout undo deployment/<service-name> -n dataforge-api
   ```

2. **Database Rollback (if schema changes involved):**
   ```bash
   # Run dbt rollback migration
   dbt run --select tag:rollback_v2.4.1
   ```

3. **Kafka Consumer Reset (if offset issues):**
   ```bash
   kafka-consumer-groups.sh --bootstrap-server kafka.meridian.internal:9092 \
     --group dataforge-consumer-group \
     --topic trading.raw.trades \
     --reset-offsets --to-datetime 2025-11-15T10:00:00.000 \
     --execute
   ```

### Emergency Deployment

For critical hotfixes:
1. Create hotfix branch from `main`
2. Implement fix with minimal changes
3. Fast-track code review (1 reviewer + tech lead approval)
4. Deploy directly to staging for quick validation
5. Deploy to production with on-call engineer monitoring
6. Backport fix to `develop` branch

## Environment Variables

| Variable | Description | Example |
|----------|-------------|---------|
| `ENVIRONMENT` | Current environment | prod |
| `SNOWFLAKE_ACCOUNT` | Snowflake account identifier | meridian-dataforge |
| `KAFKA_BOOTSTRAP_SERVERS` | Kafka broker addresses | kafka-1:9092,kafka-2:9092 |
| `REDIS_CLUSTER_URL` | Redis cluster endpoint | redis.dataforge.internal:6379 |
| `DATABASE_URL` | PostgreSQL connection string | postgresql://... |
| `VAULT_ADDR` | HashiCorp Vault address | https://vault.meridian.internal |
| `LOG_LEVEL` | Application log level | INFO |
| `METRICS_PORT` | Prometheus metrics port | 9090 |
