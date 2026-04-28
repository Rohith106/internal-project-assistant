# DataForge Platform — Monitoring & Observability

## Monitoring Stack

The DataForge platform uses a comprehensive observability stack:

- **Metrics:** Prometheus + Grafana
- **Logs:** Elasticsearch + Logstash + Kibana (ELK Stack)
- **Tracing:** Jaeger (distributed tracing via OpenTelemetry)
- **Alerting:** PagerDuty + Slack integration

## Prometheus Metrics

### Infrastructure Metrics

All Kubernetes nodes and pods export metrics to Prometheus:

- **Node Metrics:** CPU, memory, disk, network (via node-exporter)
- **Container Metrics:** CPU/memory requests vs usage, restarts (via cAdvisor)
- **Kubernetes Metrics:** Pod status, deployment replicas, HPA scaling (via kube-state-metrics)

### Application Metrics

Every DataForge service exposes custom metrics at `/metrics`:

#### API Service Metrics
```
# Request rate and latency
dataforge_api_requests_total{method, endpoint, status_code}
dataforge_api_request_duration_seconds{method, endpoint}

# Active connections
dataforge_api_active_connections

# Cache hit rates
dataforge_cache_hits_total{cache_name}
dataforge_cache_misses_total{cache_name}

# Rate limiting
dataforge_rate_limit_exceeded_total{client_id}
```

#### Pipeline Metrics
```
# Records processed
dataforge_pipeline_records_processed_total{pipeline_name, status}
dataforge_pipeline_records_failed_total{pipeline_name, error_type}

# Processing latency
dataforge_pipeline_processing_duration_seconds{pipeline_name}

# Pipeline status
dataforge_pipeline_status{pipeline_name}  # 1=running, 0=stopped, -1=failed

# Data quality
dataforge_quality_score{pipeline_name, suite_name}
dataforge_quality_expectations_passed{pipeline_name}
dataforge_quality_expectations_failed{pipeline_name}
```

#### Kafka Metrics
```
# Consumer lag (critical for monitoring streaming health)
dataforge_kafka_consumer_lag{topic, partition, consumer_group}

# Message throughput
dataforge_kafka_messages_produced_total{topic}
dataforge_kafka_messages_consumed_total{topic, consumer_group}

# Broker health
dataforge_kafka_broker_active{broker_id}
dataforge_kafka_under_replicated_partitions{topic}
```

#### Snowflake Metrics
```
# Query performance
dataforge_snowflake_query_duration_seconds{warehouse, query_type}
dataforge_snowflake_queries_total{warehouse, status}

# Warehouse utilization
dataforge_snowflake_warehouse_credit_usage{warehouse}
dataforge_snowflake_warehouse_queue_depth{warehouse}

# Data freshness
dataforge_snowflake_table_last_updated_timestamp{database, schema, table}
```

## Grafana Dashboards

### Dashboard: DataForge Overview
**URL:** `https://grafana.dataforge.meridian.internal/d/dataforge-overview`

Panels:
- Total events processed (24h rolling counter)
- End-to-end latency (P50, P95, P99)
- Active pipeline count and status distribution
- Error rate across all services
- Kafka consumer lag summary
- Snowflake credit consumption

### Dashboard: Pipeline Health
**URL:** `https://grafana.dataforge.meridian.internal/d/pipeline-health`

Panels:
- Individual pipeline status (green/amber/red)
- Records processed per pipeline (time series)
- Data quality scores (gauge chart per pipeline)
- Pipeline duration trends
- Failed records breakdown by error type

### Dashboard: Kafka Monitoring
**URL:** `https://grafana.dataforge.meridian.internal/d/kafka-monitoring`

Panels:
- Message throughput per topic (messages/sec)
- Consumer lag per consumer group
- Broker disk utilization
- Partition distribution
- Under-replicated partition alerts
- Topic size growth trends

### Dashboard: API Performance
**URL:** `https://grafana.dataforge.meridian.internal/d/api-performance`

Panels:
- Request rate (requests/sec by endpoint)
- Response time (P50, P95, P99 by endpoint)
- Error rate (4xx, 5xx by endpoint)
- Active connections
- Cache hit ratio
- Pod resource utilization

### Dashboard: Snowflake Cost & Performance
**URL:** `https://grafana.dataforge.meridian.internal/d/snowflake-costs`

Panels:
- Credit consumption by warehouse (daily/weekly)
- Query performance distribution
- Warehouse auto-scaling events
- Long-running query alerts
- Data storage growth

## Log Aggregation (ELK Stack)

### Log Format

All services use structured JSON logging:

```json
{
  "timestamp": "2025-11-15T14:23:45.123Z",
  "level": "INFO",
  "service": "dataforge-data-api",
  "pod": "dataforge-data-api-7b8c9d-x2f4k",
  "trace_id": "abc123def456",
  "span_id": "span789",
  "message": "Request processed successfully",
  "method": "GET",
  "path": "/data/v2/customers/MFS-CUST-00123456",
  "status_code": 200,
  "duration_ms": 45,
  "user": "john.smith@meridian.com",
  "client_id": "trading-dashboard"
}
```

### Log Indices

| Index Pattern | Retention | Purpose |
|--------------|-----------|---------|
| `dataforge-api-*` | 30 days | API service logs |
| `dataforge-pipeline-*` | 90 days | Pipeline execution logs |
| `dataforge-kafka-*` | 14 days | Kafka broker and connector logs |
| `dataforge-security-*` | 365 days | Security and audit events |
| `dataforge-error-*` | 180 days | Error logs across all services |

### Kibana Saved Searches

- **API Errors:** `level:ERROR AND service:dataforge-data-api`
- **Pipeline Failures:** `level:ERROR AND service:dataforge-pipeline-*`
- **Slow Queries:** `duration_ms:>5000`
- **Auth Failures:** `status_code:401 OR status_code:403`
- **Data Quality Alerts:** `message:"quality check failed"`

## Alerting Rules

### Critical Alerts (PagerDuty — Immediate)

```yaml
# Pipeline failure
- alert: PipelineFailure
  expr: dataforge_pipeline_status == -1
  for: 5m
  labels:
    severity: critical
    team: data-engineering
  annotations:
    summary: "Pipeline {{ $labels.pipeline_name }} has failed"
    runbook: "https://wiki.meridian.internal/dataforge/runbooks/pipeline-failure"

# Kafka consumer lag critical
- alert: KafkaConsumerLagCritical
  expr: dataforge_kafka_consumer_lag > 100000
  for: 10m
  labels:
    severity: critical
    team: data-engineering
  annotations:
    summary: "Consumer lag for {{ $labels.consumer_group }} on {{ $labels.topic }} exceeds 100K"

# API error rate high
- alert: APIErrorRateHigh
  expr: rate(dataforge_api_requests_total{status_code=~"5.."}[5m]) / rate(dataforge_api_requests_total[5m]) > 0.05
  for: 5m
  labels:
    severity: critical
    team: platform
  annotations:
    summary: "API error rate exceeds 5% on {{ $labels.endpoint }}"

# Data freshness SLA breach
- alert: DataFreshnessBreach
  expr: (time() - dataforge_snowflake_table_last_updated_timestamp) > 600
  for: 5m
  labels:
    severity: critical
    team: data-engineering
  annotations:
    summary: "Table {{ $labels.table }} data is stale (> 10 minutes)"
```

### Warning Alerts (Slack — #dataforge-alerts)

```yaml
# Data quality degradation
- alert: DataQualityWarning
  expr: dataforge_quality_score < 98
  for: 15m
  labels:
    severity: warning
  annotations:
    summary: "Data quality score for {{ $labels.pipeline_name }} dropped below 98%"

# High API latency
- alert: APILatencyHigh
  expr: histogram_quantile(0.95, dataforge_api_request_duration_seconds) > 2
  for: 10m
  labels:
    severity: warning
  annotations:
    summary: "P95 API latency exceeds 2 seconds on {{ $labels.endpoint }}"

# Snowflake credit spike
- alert: SnowflakeCreditSpike
  expr: increase(dataforge_snowflake_warehouse_credit_usage[1h]) > 50
  labels:
    severity: warning
  annotations:
    summary: "Snowflake credit usage spike on warehouse {{ $labels.warehouse }}"
```

## SLOs and SLIs

### Service Level Objectives

| Service | SLI | SLO Target | Measurement |
|---------|-----|-----------|-------------|
| Data API | Availability | 99.95% uptime | Successful responses / Total requests |
| Data API | Latency | P99 < 500ms | 99th percentile response time |
| Streaming Pipeline | Latency | E2E < 1 second | Source event to Snowflake availability |
| Batch Pipeline | Timeliness | Complete by SLA | Pipeline completion vs. deadline |
| Data Quality | Accuracy | > 98% score | Great Expectations pass rate |
| Kafka | Availability | 99.99% | Broker availability across the cluster |

### Error Budget

Monthly error budget calculation:
```
Error Budget = 1 - SLO Target
For 99.95% SLO: Error Budget = 0.05% = ~21.6 minutes/month

Remaining Budget = Error Budget - Actual Downtime
If budget exhausted → feature freeze, focus on reliability
```

## On-Call Rotation

### Schedule
- **Primary:** Weekly rotation among 6 engineers
- **Secondary:** Backup engineer (next in rotation)
- **Escalation Manager:** Tech Lead (Rajesh Krishnamurthy)

### On-Call Responsibilities
1. Acknowledge alerts within 5 minutes (critical) or 15 minutes (warning)
2. Investigate and triage using dashboards and logs
3. Apply documented runbook procedures
4. Escalate if resolution exceeds 30 minutes
5. Document incident in post-mortem template
6. Update runbooks with new learnings

### Handoff
- Every Monday 09:00 UTC
- Outgoing on-call provides summary of week's incidents
- Incoming on-call reviews open issues and pending changes
