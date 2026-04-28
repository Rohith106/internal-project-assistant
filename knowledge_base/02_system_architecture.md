# DataForge Platform — System Architecture

## High-Level Architecture

The DataForge platform follows an event-driven, microservices-based architecture deployed on AWS. The system is organized into five logical layers:

```
┌─────────────────────────────────────────────────────────────────┐
│                      SOURCE SYSTEMS (47)                        │
│  Core Banking │ Trading │ CRM │ Market Data │ Fraud Detection   │
└──────────────────────────┬──────────────────────────────────────┘
                           │
                    ┌──────▼──────┐
                    │  INGESTION  │
                    │   LAYER     │
                    │  Kafka +    │
                    │  Debezium   │
                    └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │ PROCESSING  │
                    │   LAYER     │
                    │ Spark +     │
                    │ Flink       │
                    └──────┬──────┘
                           │
              ┌────────────┼────────────┐
              │            │            │
       ┌──────▼──────┐ ┌──▼───┐ ┌──────▼──────┐
       │  STORAGE     │ │ API  │ │  SERVING    │
       │  LAYER       │ │LAYER │ │  LAYER      │
       │ Snowflake +  │ │Fast  │ │ Dashboards  │
       │ S3 + Redis   │ │API   │ │ + Reports   │
       └──────────────┘ └──────┘ └─────────────┘
```

## Component Details

### 1. Ingestion Layer

#### Apache Kafka Cluster
- **Cluster Size:** 15 brokers across 3 AWS Availability Zones (us-east-1a, 1b, 1c)
- **Kafka Version:** 3.7.0 running on Amazon MSK
- **Topics:** 127 topics organized by domain (banking.*, trading.*, customer.*, market.*)
- **Replication Factor:** 3 for all production topics
- **Retention:** 7 days for streaming topics, 30 days for audit topics
- **Schema Registry:** Confluent Schema Registry with Avro serialization
- **Throughput:** 2.5 million events per second peak capacity

#### Debezium CDC Connectors
- **Purpose:** Captures database changes in real-time from source systems
- **Connectors Deployed:** 23 Debezium connectors (PostgreSQL, Oracle, SQL Server)
- **Mode:** Streaming CDC with transaction-consistent snapshots
- **Key Connectors:**
  - `cdc-t24-accounts` — Core banking account changes from Temenos T24
  - `cdc-murex-trades` — Trade lifecycle events from Murex
  - `cdc-salesforce-customers` — Customer record changes via Salesforce CDC API
  - `cdc-fraud-alerts` — Real-time fraud detection signals

#### Kafka Connect
- **Sink Connectors:** S3 Sink (Parquet), Snowflake Sink, Elasticsearch Sink
- **Source Connectors:** JDBC Source, Debezium, REST Source, File Source
- **Task Configuration:** Auto-scaling based on consumer lag metrics

### 2. Processing Layer

#### Apache Spark (Batch + Micro-Batch)
- **Deployment:** Spark 3.5.0 on Kubernetes (EKS) using Spark Operator
- **Cluster Configuration:**
  - Driver: 4 vCPU, 16 GB RAM
  - Executors: 8–32 instances, 8 vCPU, 32 GB RAM each (auto-scaled)
- **Processing Modes:**
  - **Batch Jobs:** Run via Airflow on schedule (hourly, daily, weekly)
  - **Structured Streaming:** Micro-batch processing with 30-second trigger intervals
- **Key Spark Applications:**
  - `trade-enrichment-job` — Enriches raw trades with instrument and counterparty data
  - `customer-360-builder` — Aggregates customer data from 12 source systems
  - `risk-aggregation-job` — Computes VaR and exposure metrics across portfolios
  - `transaction-classifier` — Classifies transactions for AML/KYC compliance
  - `market-data-normalizer` — Normalizes multi-vendor market data into canonical format

#### Apache Flink (True Streaming)
- **Deployment:** Flink 1.18 on Kubernetes
- **Purpose:** Sub-second latency use cases that cannot tolerate Spark micro-batch delays
- **Key Applications:**
  - `real-time-risk-calculator` — Computes real-time portfolio risk on every trade event
  - `fraud-score-enricher` — Enriches transactions with real-time fraud scores
  - `price-alert-engine` — Triggers alerts when market prices cross thresholds

### 3. Storage Layer

#### Snowflake Enterprise (Analytics Warehouse)
- **Account:** meridian-dataforge.us-east-1
- **Warehouses:**
  - `DATAFORGE_INGEST_WH` — XL, auto-suspend 60s, for data loading
  - `DATAFORGE_TRANSFORM_WH` — L, auto-suspend 120s, for dbt transformations
  - `DATAFORGE_ANALYTICS_WH` — M, auto-suspend 300s, for analyst queries
  - `DATAFORGE_REPORTING_WH` — S, auto-suspend 300s, for scheduled reports
- **Databases:**
  - `RAW` — Landing zone for ingested data (15 schemas, 847 tables)
  - `STAGING` — Cleaned and conformed data (12 schemas, 632 tables)
  - `ANALYTICS` — Business-ready dimensional models (8 schemas, 284 tables)
  - `GOVERNANCE` — Data quality results, lineage, audit logs
- **Data Sharing:** Shares configured for risk, compliance, and finance departments

#### AWS S3 Data Lake
- **Bucket:** `s3://meridian-dataforge-datalake`
- **Format:** Apache Iceberg table format with Parquet data files
- **Partitioning:** Date-based partitioning for time-series data
- **Lifecycle:** Raw data retained 7 years, curated data retained indefinitely
- **Zones:**
  - `raw/` — Unprocessed source data
  - `curated/` — Cleaned, validated data
  - `enriched/` — Joined and enriched datasets
  - `archive/` — Historical snapshots

#### PostgreSQL 16 (Operational Store)
- **Deployment:** Amazon RDS Multi-AZ
- **Purpose:** Operational metadata, pipeline state, API backing store
- **Instance:** r6g.2xlarge (8 vCPU, 64 GB RAM), 2 TB gp3 storage
- **Key Schemas:**
  - `pipeline_metadata` — Job runs, checkpoint state, processing logs
  - `api_store` — API configuration, rate limiting, user sessions
  - `data_catalog` — Table metadata, column descriptions, data owners

#### Redis 7.2 Cluster
- **Deployment:** Amazon ElastiCache, 6-node cluster (3 primary + 3 replica)
- **Purpose:** Low-latency caching for API responses and session management
- **Cache Policies:**
  - Customer profiles: TTL 15 minutes
  - Market data snapshots: TTL 30 seconds
  - API rate limiting: Sliding window counters
  - Pipeline checkpoints: No expiry

### 4. API Layer

#### FastAPI Services
- **Framework:** FastAPI 0.109 with Python 3.12
- **Deployment:** 6 pods on Kubernetes, auto-scaled (6–20 pods)
- **Services:**
  - `dataforge-data-api` — Query interface for Snowflake data products
  - `dataforge-admin-api` — Pipeline management and configuration
  - `dataforge-streaming-api` — WebSocket API for real-time data feeds
- **Authentication:** OAuth2 with JWT tokens via Meridian's Azure AD
- **Rate Limiting:** 1000 requests/minute per client, enforced via Redis

### 5. Orchestration Layer

#### Apache Airflow 2.8
- **Deployment:** Managed (Amazon MWAA) with custom plugins
- **DAGs:** 156 production DAGs organized by domain
- **Schedule Types:** Hourly (42 DAGs), Daily (78 DAGs), Weekly (24 DAGs), Event-triggered (12 DAGs)
- **Executor:** Kubernetes Executor for dynamic task scaling
- **Key DAG Groups:**
  - `ingest_*` — Data ingestion from batch sources
  - `transform_*` — dbt model runs and Spark transformations
  - `quality_*` — Data quality validation suites
  - `export_*` — Data delivery to downstream systems
  - `maintenance_*` — Cleanup, compaction, archival

## Network Architecture

- **VPC:** `vpc-dataforge-prod` (10.0.0.0/16)
- **Subnets:** Private subnets for compute, isolated subnets for databases
- **Transit Gateway:** Connected to Meridian's on-premise data centers via AWS Direct Connect
- **DNS:** Private hosted zones via Route 53
- **Load Balancing:** AWS ALB for API services, NLB for Kafka brokers
- **Inter-Service Communication:** Service mesh (Istio) with mTLS

## Environments

| Environment | Purpose | Scale | URL |
|-------------|---------|-------|-----|
| dev | Development, feature branches | 20% of prod | dev.dataforge.meridian.internal |
| staging | Pre-production testing, UAT | 50% of prod | staging.dataforge.meridian.internal |
| prod | Production workloads | Full scale | prod.dataforge.meridian.internal |
| dr | Disaster recovery (us-west-2) | 100% of prod | dr.dataforge.meridian.internal |

## Integration Points

### Upstream (Source Systems)
- Temenos T24 Core Banking → Kafka CDC (Debezium)
- Murex Trading System → Kafka CDC (Debezium) + FIX protocol adapter
- Salesforce CRM → Kafka (Salesforce CDC API)
- Bloomberg Market Data → Kafka (B-PIPE adapter)
- Reuters Market Data → Kafka (Elektron SDK adapter)
- SAP Finance → Kafka (SAP ODP connector)
- Internal Fraud Engine → Direct Kafka producer

### Downstream (Consumers)
- Snowflake → Kafka Snowflake Sink Connector
- Tableau → Direct Snowflake connection
- Power BI → Direct Snowflake connection
- Risk Management System → FastAPI REST + WebSocket
- Regulatory Reporting → Scheduled Snowflake exports (SFTP)
- ML Platform (SageMaker) → S3 data lake (Iceberg)
- Customer Portal → FastAPI REST with Redis caching
