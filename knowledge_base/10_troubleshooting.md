# DataForge Platform — Troubleshooting Guide

## Common Issues & Resolutions

### 1. Pipeline Failures

#### Issue: Spark Job Fails with OutOfMemoryError

**Symptoms:**
- Spark executor pods crash with `java.lang.OutOfMemoryError: Java heap space`
- Airflow task shows FAILED status
- Grafana shows executor pod restarts

**Root Cause:** Data volume spike or skewed partitions causing memory pressure.

**Resolution:**
```bash
# 1. Check which job failed
kubectl get pods -n dataforge-processing | grep Error

# 2. View pod logs
kubectl logs <pod-name> -n dataforge-processing --previous

# 3. Increase executor memory in the Spark application config
# Edit: pipelines/spark_apps/<job-name>/spark-config.yaml
spark.executor.memory: "48g"      # Increase from 32g
spark.executor.memoryOverhead: "8g"  # Add overhead buffer
spark.sql.shuffle.partitions: 400    # Increase partitions to reduce per-partition size

# 4. If data skew is the issue, add skew handling
# In the Spark job code, add:
spark.conf.set("spark.sql.adaptive.enabled", "true")
spark.conf.set("spark.sql.adaptive.skewJoin.enabled", "true")

# 5. Redeploy and retrigger
kubectl apply -f spark_apps/<job-name>/spark-config.yaml
airflow dags trigger <dag_name>
```

#### Issue: Kafka Consumer Lag is Growing

**Symptoms:**
- Grafana alert: `KafkaConsumerLagCritical`
- Consumer lag metric exceeds 100,000 messages
- Downstream data appearing stale

**Root Cause:** Consumer processing slower than producer rate, or consumers are stuck.

**Resolution:**
```bash
# 1. Check consumer group status
kafka-consumer-groups.sh --bootstrap-server kafka.meridian.internal:9092 \
  --group dataforge-trade-enrichment --describe

# 2. Check if consumers are active
# Look for "EMPTY" state — means no active consumers

# 3. If consumers are running but slow, scale up
kubectl scale deployment trade-enrichment-job -n dataforge-processing --replicas=6

# 4. If consumers are stuck, restart them
kubectl rollout restart deployment trade-enrichment-job -n dataforge-processing

# 5. If topic has problematic messages (poison pill), skip them
# Set consumer to skip past the problematic offset:
kafka-consumer-groups.sh --bootstrap-server kafka.meridian.internal:9092 \
  --group dataforge-trade-enrichment \
  --topic trading.raw.trades \
  --reset-offsets --shift-by 1 --execute

# 6. Monitor recovery in Grafana Kafka dashboard
```

#### Issue: Airflow DAG Stuck in Running State

**Symptoms:**
- DAG shows "running" for longer than expected duration
- Subsequent scheduled runs are queued but not starting
- Airflow scheduler logs show no errors

**Root Cause:** Task stuck waiting for external dependency, Kubernetes pod in pending state, or resource contention.

**Resolution:**
```bash
# 1. Check the stuck task in Airflow UI
# Navigate to DAG > Graph view > Click on the stuck task > View Log

# 2. If task is a Spark job, check if the pod is pending
kubectl get pods -n dataforge-processing | grep Pending
kubectl describe pod <pending-pod> -n dataforge-processing
# Look for: Insufficient cpu/memory, node affinity issues

# 3. If stuck on external dependency (sensor task)
# Mark the sensor task as SUCCESS in Airflow UI to unblock downstream

# 4. If the DAG itself is stuck, clear the task
airflow tasks clear <dag_id> -t <task_id> -s <execution_date> -e <execution_date>

# 5. If Airflow scheduler is unresponsive
# MWAA: Restart via AWS Console > MWAA > Environment > Restart
# Self-managed: kubectl rollout restart deployment airflow-scheduler -n dataforge-orchestration
```

#### Issue: Debezium Connector Fails

**Symptoms:**
- Connector status shows FAILED in Kafka Connect REST API
- No new CDC events from the affected source system
- Source database connection errors in connector logs

**Resolution:**
```bash
# 1. Check connector status
curl -s https://kafka-connect.meridian.internal/connectors/cdc-t24-accounts/status | jq .

# 2. View connector task errors
curl -s https://kafka-connect.meridian.internal/connectors/cdc-t24-accounts/tasks/0/status | jq .

# 3. Common fixes:
# a. Database connection lost — restart the connector
curl -X POST https://kafka-connect.meridian.internal/connectors/cdc-t24-accounts/restart

# b. If connector needs a fresh snapshot (schema change in source)
curl -X PUT https://kafka-connect.meridian.internal/connectors/cdc-t24-accounts/config \
  -H "Content-Type: application/json" \
  -d '{"snapshot.mode": "schema_only_recovery", ...}'

# c. If connector is permanently broken, delete and recreate
curl -X DELETE https://kafka-connect.meridian.internal/connectors/cdc-t24-accounts
curl -X POST https://kafka-connect.meridian.internal/connectors \
  -H "Content-Type: application/json" \
  -d @connectors/cdc-t24-accounts.json

# 4. Verify recovery — check for new messages on the topic
kafka-console-consumer.sh --bootstrap-server kafka:9092 \
  --topic banking.raw.ACCOUNT --max-messages 1 --timeout-ms 30000
```

### 2. Data Quality Issues

#### Issue: Data Quality Score Drops Below Threshold

**Symptoms:**
- Grafana alert: `DataQualityWarning`
- Great Expectations validation report shows failing expectations
- Downstream reports contain incorrect data

**Resolution:**
```bash
# 1. Check which expectations failed
# Open Great Expectations Data Docs:
# https://quality.dataforge.meridian.internal/data_docs/

# 2. Common failures and fixes:

# a. Null values in required columns
# Check source system for missing data
SELECT COUNT(*) FROM RAW.TRADING.TRADES
WHERE trade_id IS NULL AND _loaded_at > DATEADD(hour, -1, CURRENT_TIMESTAMP());

# b. Values outside expected range
# Check for bad source data
SELECT * FROM RAW.TRADING.TRADES
WHERE price < 0 OR price > 1000000
AND _loaded_at > DATEADD(hour, -1, CURRENT_TIMESTAMP());

# c. Row count anomaly
# Compare with historical baseline
SELECT DATE(trade_date), COUNT(*) as row_count
FROM RAW.TRADING.TRADES
GROUP BY DATE(trade_date)
ORDER BY DATE(trade_date) DESC
LIMIT 7;

# 3. If bad data is in the pipeline, quarantine it
# Move bad records to quarantine table
INSERT INTO GOVERNANCE.QUALITY.QUARANTINE
SELECT *, 'PRICE_OUT_OF_RANGE' as quarantine_reason
FROM RAW.TRADING.TRADES
WHERE price < 0;

DELETE FROM RAW.TRADING.TRADES WHERE price < 0;

# 4. Notify the source system team
# Post in #dataforge-incidents with details
```

### 3. API Issues

#### Issue: API Returning 429 Too Many Requests

**Symptoms:**
- Client applications receiving 429 status codes
- `X-RateLimit-Remaining` header shows 0
- Redis rate limiting counters are full

**Resolution:**
```bash
# 1. Identify the client exceeding limits
kubectl logs -l app=dataforge-data-api -n dataforge-api | grep "429" | head -20

# 2. Check current rate limit usage for a client
redis-cli -h redis.meridian.internal -c
> ZCARD ratelimit:client-trading-dashboard:current_window

# 3. Options:
# a. Upgrade client to higher rate limit tier (requires approval)
# Edit: api/config/rate_limits.yaml
# b. Client should implement exponential backoff
# c. Temporary rate limit increase:
redis-cli -h redis.meridian.internal -c
> DEL ratelimit:client-trading-dashboard:current_window
```

#### Issue: API Response Times Degraded

**Symptoms:**
- P95 latency exceeds 2 seconds
- Grafana alert: `APILatencyHigh`
- Users reporting slow data loads

**Resolution:**
```bash
# 1. Check API pod resource usage
kubectl top pods -n dataforge-api

# 2. Check if Redis cache is working
redis-cli -h redis.meridian.internal -c
> INFO stats | grep hit_rate

# 3. Check Snowflake query performance
# Look for long-running queries in Snowflake query history

# 4. Common fixes:
# a. Scale API pods
kubectl scale deployment dataforge-data-api -n dataforge-api --replicas=12

# b. Clear and warm Redis cache
python scripts/warm_cache.py --target customer_profiles

# c. If Snowflake is slow, resize warehouse
ALTER WAREHOUSE DATAFORGE_ANALYTICS_WH SET WAREHOUSE_SIZE = 'LARGE';
```

### 4. Infrastructure Issues

#### Issue: Kubernetes Pods in CrashLoopBackOff

**Resolution:**
```bash
# 1. Check pod status and events
kubectl describe pod <pod-name> -n <namespace>

# 2. Check pod logs (current and previous)
kubectl logs <pod-name> -n <namespace>
kubectl logs <pod-name> -n <namespace> --previous

# 3. Common causes:
# a. Missing environment variable → Check ConfigMap/Secret
# b. Database connection refused → Check security group / network policy
# c. Image pull error → Check image tag and registry access
# d. OOM Killed → Increase memory limits in deployment spec
```

#### Issue: Snowflake Warehouse Suspended / Slow

**Resolution:**
```sql
-- Check warehouse status
SHOW WAREHOUSES;

-- Resume if suspended
ALTER WAREHOUSE DATAFORGE_TRANSFORM_WH RESUME;

-- Check queued queries
SELECT * FROM TABLE(INFORMATION_SCHEMA.QUERY_HISTORY())
WHERE WAREHOUSE_NAME = 'DATAFORGE_TRANSFORM_WH'
AND EXECUTION_STATUS = 'RUNNING'
ORDER BY START_TIME DESC;

-- Scale up if needed
ALTER WAREHOUSE DATAFORGE_TRANSFORM_WH SET
  WAREHOUSE_SIZE = 'XLARGE'
  MAX_CLUSTER_COUNT = 4;

-- After peak, scale back down
ALTER WAREHOUSE DATAFORGE_TRANSFORM_WH SET
  WAREHOUSE_SIZE = 'LARGE'
  MAX_CLUSTER_COUNT = 2;
```

## Escalation Procedures

### Level 1: On-Call Engineer
- Follows runbooks for known issues
- Response time: 15 minutes (critical), 30 minutes (warning)
- Can restart services, scale resources, clear caches

### Level 2: Senior Engineer / Tech Lead
- Escalate if Level 1 cannot resolve within 30 minutes
- Can make code changes, deploy hotfixes
- Contact: Rajesh Krishnamurthy (Tech Architect), Sarah Chen (Lead Data Engineer)

### Level 3: External Vendor Support
- Escalate for infrastructure or vendor-specific issues
- AWS Support: Enterprise support case via AWS Console
- Snowflake Support: support.snowflake.com (Premier support)
- Confluent Support: support.confluent.io (for Kafka/Schema Registry)

### Incident Documentation

After every SEV-1 or SEV-2 incident, complete the post-mortem template:

1. **Timeline:** What happened and when
2. **Impact:** What was affected and for how long
3. **Root Cause:** Why it happened (use 5 Whys technique)
4. **Resolution:** What fixed it
5. **Action Items:** What will prevent recurrence (with owners and deadlines)

Post-mortems are reviewed in the weekly Architecture Review meeting.
