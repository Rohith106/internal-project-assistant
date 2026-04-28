# DataForge Platform — Data Pipeline Documentation

## Pipeline Overview

The DataForge platform operates 89 production data pipelines categorized into three types:

1. **Streaming Pipelines** (23) — Real-time event processing via Kafka + Spark Structured Streaming / Flink
2. **Batch Pipelines** (54) — Scheduled ETL/ELT via Airflow + Spark + dbt
3. **Hybrid Pipelines** (12) — Combine streaming ingestion with batch transformation

## Streaming Pipelines

### Trade Event Pipeline

This is the most critical pipeline, processing all trade lifecycle events from the Murex trading system.

**Flow:**
```
Murex DB → Debezium CDC → Kafka (trading.raw.trades) →
  Spark Streaming (enrichment) → Kafka (trading.enriched.trades) →
  Snowflake Sink (RAW.TRADING.TRADES) + Redis Cache
```

**Details:**
- **Source:** Murex Oracle database via Debezium Oracle connector
- **Kafka Topic:** `trading.raw.trades` (24 partitions, replication factor 3)
- **Processing:** Spark Structured Streaming application `trade-enrichment-job`
  - Enriches with instrument reference data (ISIN, CUSIP, SEDOL)
  - Adds counterparty information from customer master
  - Computes trade P&L using real-time market prices
  - Validates against compliance rules
- **Output:** Enriched events to `trading.enriched.trades` topic
- **Sinks:** Snowflake (analytics), Redis (real-time dashboards), Elasticsearch (search)
- **Latency:** Average 320ms end-to-end
- **Volume:** ~450,000 events/hour during market hours

### Customer Event Pipeline

Processes all customer-related events for the Customer 360 view.

**Flow:**
```
Salesforce CDC → Kafka (customer.raw.events) →
  T24 CDC → Kafka (customer.raw.accounts) →
  Spark Streaming (customer-360-builder) →
  Kafka (customer.enriched.profile) →
  Snowflake + Redis + Elasticsearch
```

**Details:**
- **Sources:** Salesforce CRM, T24 Core Banking, Mobile App events, Call Center logs
- **Processing:** Merges customer data from 12 systems using a golden record algorithm
  - Fuzzy name matching (Levenshtein distance < 3)
  - Address standardization using Meridian's address service
  - Phone/email deduplication
  - Confidence scoring for each attribute
- **Output:** Unified customer profile with 247 attributes
- **Refresh:** Near real-time (< 2 minutes from source change)

### Market Data Pipeline

Ingests and normalizes market data from multiple vendors.

**Flow:**
```
Bloomberg B-PIPE → Kafka (market.raw.bloomberg) →
Reuters Elektron → Kafka (market.raw.reuters) →
Flink (market-data-normalizer) →
Kafka (market.normalized.prices) →
Redis (real-time cache) + S3 (historical archive)
```

**Details:**
- **Sources:** Bloomberg (B-PIPE), Reuters (Elektron), ICE, direct exchange feeds
- **Processing:** Flink application for sub-second normalization
  - Canonical price model: {instrument_id, price, bid, ask, volume, timestamp, source}
  - Cross-vendor price reconciliation
  - Stale price detection (> 5 second gap triggers alert)
  - Circuit breaker: halts processing if price moves > 10% in 1 second
- **Volume:** ~1.2 million price ticks per second during peak hours
- **Latency:** < 50ms from vendor feed to Redis cache

### Fraud Detection Pipeline

Real-time transaction scoring for fraud prevention.

**Flow:**
```
T24 Transactions → Kafka (banking.raw.transactions) →
Flink (fraud-score-enricher) →
  ├── ML Model Inference (SageMaker endpoint)
  ├── Rule Engine (velocity checks, geo checks)
  └── Kafka (banking.scored.transactions) →
      ├── High Risk (score > 0.8) → Alert Queue → Fraud Team
      ├── Medium Risk (0.5-0.8) → Review Queue
      └── Low Risk (< 0.5) → Snowflake (analytics only)
```

**Details:**
- **Model:** XGBoost ensemble trained on 3 years of transaction history
- **Features:** 127 real-time features including velocity, geolocation, device fingerprint
- **SLA:** Fraud score must be computed within 200ms of transaction
- **Volume:** ~8,000 transactions per second peak

## Batch Pipelines

### Daily Reconciliation Pipeline

**Airflow DAG:** `daily_reconciliation`
**Schedule:** Daily at 02:00 UTC (after market close)

**Steps:**
1. `extract_t24_positions` — Extract end-of-day positions from T24
2. `extract_murex_positions` — Extract trading positions from Murex
3. `extract_custodian_positions` — Extract custodian records via SFTP
4. `run_reconciliation_spark` — Spark job to match positions across systems
5. `generate_break_report` — Creates break report for unmatched positions
6. `notify_operations` — Sends break summary to operations team via email
7. `load_to_snowflake` — Loads reconciliation results to ANALYTICS.OPERATIONS.RECONCILIATION
8. `run_quality_checks` — Great Expectations validation suite

**Break Resolution:**
- Tolerance: $0.01 for cash, 1 unit for securities
- Auto-resolution: FX rounding differences auto-matched
- Manual review: Breaks > $10,000 escalated to operations manager

### Regulatory Reporting Pipeline

**Airflow DAG:** `regulatory_reporting_basel3`
**Schedule:** Daily at 04:00 UTC

**Steps:**
1. `calculate_rwa` — Risk-Weighted Assets computation (Spark)
2. `calculate_lcr` — Liquidity Coverage Ratio (dbt model)
3. `calculate_nsfr` — Net Stable Funding Ratio (dbt model)
4. `calculate_leverage_ratio` — Leverage Ratio (dbt model)
5. `validate_regulatory_data` — Great Expectations checks against regulatory thresholds
6. `generate_corep_report` — COREP XML generation
7. `submit_to_regulator` — SFTP delivery to Bank of England

### dbt Transformation Pipeline

**Airflow DAG:** `dbt_daily_transforms`
**Schedule:** Daily at 03:00 UTC (after ingestion completes)

**dbt Project Structure:**
```
dbt_dataforge/
├── models/
│   ├── staging/           # 1:1 source mappings, cleaning
│   │   ├── stg_t24_accounts.sql
│   │   ├── stg_murex_trades.sql
│   │   ├── stg_salesforce_customers.sql
│   │   └── ... (142 staging models)
│   ├── intermediate/      # Business logic, joins
│   │   ├── int_customer_profile.sql
│   │   ├── int_trade_enriched.sql
│   │   └── ... (87 intermediate models)
│   ├── marts/             # Final dimensional models
│   │   ├── dim_customer.sql
│   │   ├── dim_instrument.sql
│   │   ├── dim_counterparty.sql
│   │   ├── fct_trades.sql
│   │   ├── fct_positions.sql
│   │   ├── fct_transactions.sql
│   │   └── ... (55 mart models)
│   └── reporting/         # Regulatory and management reports
│       ├── rpt_basel3_rwa.sql
│       ├── rpt_daily_pnl.sql
│       └── ... (32 report models)
├── tests/                 # Custom data tests
├── macros/                # Reusable SQL macros
├── seeds/                 # Static reference data
└── snapshots/             # SCD Type 2 tracking
```

**Execution:** Full DAG takes ~45 minutes. Incremental models process only new/changed records.

## Data Quality Framework

### Great Expectations

Every pipeline includes data quality validation using Great Expectations 0.18.

**Standard Expectations Applied:**
- `expect_column_values_to_not_be_null` — Critical columns (trade_id, customer_id, amount)
- `expect_column_values_to_be_between` — Numeric ranges (price > 0, quantity > 0)
- `expect_column_values_to_be_in_set` — Enum validation (status, currency codes)
- `expect_column_values_to_match_regex` — Format validation (ISIN, CUSIP, email)
- `expect_table_row_count_to_be_between` — Volume anomaly detection
- `expect_column_pair_values_a_to_be_greater_than_b` — Cross-column validation

**Quality Score Calculation:**
```
Quality Score = (Passed Expectations / Total Expectations) × 100
```

**Thresholds:**
- **Green** (≥ 98%): Pipeline proceeds normally
- **Amber** (95%–98%): Pipeline proceeds with warning notification
- **Red** (< 95%): Pipeline halted, on-call engineer alerted

### Data Freshness Monitoring

Each data product has a freshness SLA defined in the data catalog:

| Data Product | Freshness SLA | Check Interval |
|-------------|---------------|----------------|
| Trade positions | < 1 minute | Every 30 seconds |
| Customer profile | < 5 minutes | Every 2 minutes |
| Market data | < 30 seconds | Every 10 seconds |
| Daily P&L | < 2 hours (EOD) | Every 15 minutes |
| Regulatory reports | < 6 hours (T+1) | Every 30 minutes |

## Change Data Capture (CDC) Configuration

### Debezium Connector Configuration Example

```json
{
  "name": "cdc-t24-accounts",
  "config": {
    "connector.class": "io.debezium.connector.oracle.OracleConnector",
    "database.hostname": "t24-primary.meridian.internal",
    "database.port": "1521",
    "database.user": "${vault:secret/debezium/t24#username}",
    "database.password": "${vault:secret/debezium/t24#password}",
    "database.dbname": "T24PROD",
    "schema.include.list": "CORE",
    "table.include.list": "CORE.ACCOUNT,CORE.CUSTOMER,CORE.TRANSACTION",
    "topic.prefix": "banking.raw",
    "snapshot.mode": "schema_only",
    "tombstones.on.delete": true,
    "key.converter": "io.confluent.connect.avro.AvroConverter",
    "value.converter": "io.confluent.connect.avro.AvroConverter",
    "transforms": "route",
    "transforms.route.type": "org.apache.kafka.connect.transforms.RegexRouter",
    "transforms.route.regex": "banking\\.raw\\.CORE\\.(.*)",
    "transforms.route.replacement": "banking.raw.$1"
  }
}
```

## Pipeline Monitoring

All pipelines emit metrics to Prometheus and are visualized in Grafana:

- **Pipeline Duration:** Time from start to completion
- **Records Processed:** Count of records ingested/transformed
- **Error Rate:** Percentage of failed records
- **Consumer Lag:** Kafka consumer group lag (streaming pipelines)
- **Data Quality Score:** Great Expectations pass rate

Alerts fire via PagerDuty when:
- Pipeline fails 2 consecutive runs
- Consumer lag exceeds 100,000 messages
- Data quality score drops below 95%
- Pipeline duration exceeds 2x normal
