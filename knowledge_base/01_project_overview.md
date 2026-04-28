# DataForge Real-Time Data Platform — Project Overview

## Project Identity

- **Project Name:** DataForge Real-Time Data Platform
- **Project Code:** MFS-DATAFORGE-2025
- **Client:** Meridian Financial Services (MFS)
- **Engagement Type:** Enterprise Data Platform Modernization
- **Duration:** 18 months (January 2025 – June 2026)
- **Status:** Phase 2 — Production Rollout

## Executive Summary

Meridian Financial Services is a Fortune 500 financial services company that manages over $240 billion in assets across retail banking, wealth management, and institutional trading. The DataForge platform replaces their legacy ETL infrastructure with a modern, real-time data engineering platform capable of processing 2.5 million events per second with sub-second latency.

The platform ingests data from 47 source systems including core banking (Temenos T24), trading systems (Murex), CRM (Salesforce), fraud detection engines, and third-party market data feeds. It transforms, enriches, and delivers analytics-ready data to downstream consumers including the enterprise data warehouse (Snowflake), real-time dashboards, ML feature stores, and regulatory reporting systems.

## Business Objectives

1. **Real-Time Analytics:** Enable sub-second data availability for trading floor dashboards and risk monitoring, replacing the current T+1 batch reporting cycle.
2. **Regulatory Compliance:** Meet Basel III, MiFID II, and GDPR requirements for timely and accurate data reporting.
3. **Customer 360:** Create a unified customer profile by integrating data from 12 customer-facing systems.
4. **Cost Reduction:** Reduce infrastructure costs by 40% by migrating from on-premise Informatica/Oracle to cloud-native architecture.
5. **Self-Service Analytics:** Empower business users with governed, curated data products through a data mesh approach.

## Team Structure

### Core Engineering Team

| Role | Name | Responsibility |
|------|------|----------------|
| Technical Architect | Rajesh Krishnamurthy | Overall architecture, technology decisions |
| Lead Data Engineer | Sarah Chen | Pipeline development, Spark optimization |
| Senior Data Engineer | Marcus Williams | Kafka infrastructure, streaming pipelines |
| Senior Data Engineer | Priya Sharma | Airflow orchestration, dbt models |
| Data Engineer | James O'Brien | API development, data ingestion connectors |
| Data Engineer | Aisha Patel | Data quality frameworks, testing |
| DevOps Engineer | Viktor Petrov | Kubernetes, Terraform, CI/CD |
| DevOps Engineer | Lisa Chang | Monitoring, alerting, SRE practices |
| QA Lead | David Kim | End-to-end testing, data validation |
| Scrum Master | Emily Foster | Agile ceremonies, sprint planning |

### Client Stakeholders

| Role | Name | Department |
|------|------|------------|
| Program Sponsor | Michael Torres | CTO Office |
| Product Owner | Rebecca Johnson | Data & Analytics |
| Data Governance Lead | Alan Stewart | Data Governance Office |
| Enterprise Architect | Nadia Kowalski | Enterprise Architecture |
| InfoSec Lead | Thomas Grant | Information Security |

## Technology Stack Summary

| Layer | Technology | Purpose |
|-------|-----------|---------|
| Ingestion | Apache Kafka 3.7, Kafka Connect, Debezium | Real-time event streaming, CDC |
| Processing | Apache Spark 3.5 (on Kubernetes) | Batch and stream processing |
| Orchestration | Apache Airflow 2.8 | Workflow scheduling, dependency management |
| Transformation | dbt Core 1.7 | SQL-based transformations in Snowflake |
| Storage - Warehouse | Snowflake Enterprise | Analytics data warehouse |
| Storage - Operational | PostgreSQL 16 | Operational metadata, API state |
| Storage - Cache | Redis 7.2 Cluster | Low-latency caching, session store |
| Storage - Data Lake | AWS S3 (Iceberg format) | Raw and curated data lake |
| API Layer | FastAPI 0.109 | Data access REST APIs |
| Infrastructure | Kubernetes (EKS) 1.29 | Container orchestration |
| IaC | Terraform 1.7 | Infrastructure as code |
| CI/CD | GitLab CI/CD | Automated build, test, deploy |
| Monitoring | Prometheus, Grafana, ELK Stack | Metrics, dashboards, log aggregation |
| Data Quality | Great Expectations 0.18 | Automated data validation |
| Security | HashiCorp Vault, OAuth2, mTLS | Secrets management, authentication |

## Project Phases

### Phase 1: Foundation (Jan–Jun 2025) — COMPLETED
- Cloud infrastructure provisioning (AWS EKS, Snowflake)
- Kafka cluster setup with 15 brokers across 3 AZs
- Core pipeline framework development
- First 10 source system integrations
- Development and staging environments

### Phase 2: Production Rollout (Jul 2025–Mar 2026) — IN PROGRESS
- Migration of 37 remaining source systems
- Real-time streaming pipeline activation
- Customer 360 data product launch
- Regulatory reporting pipelines (Basel III, MiFID II)
- Performance optimization and load testing

### Phase 3: Self-Service & ML (Apr–Jun 2026) — PLANNED
- Data mesh implementation with domain-owned data products
- ML feature store integration (Feast)
- Self-service data catalog (DataHub)
- Advanced anomaly detection pipelines

## Key Metrics

| Metric | Target | Current |
|--------|--------|---------|
| Event throughput | 2.5M events/sec | 2.1M events/sec |
| End-to-end latency | < 500ms | 320ms avg |
| Data freshness (warehouse) | < 5 minutes | 3.2 minutes avg |
| Pipeline uptime | 99.95% | 99.97% |
| Source systems integrated | 47 | 38 |
| Data quality score | > 98% | 98.4% |

## Repository Structure

All code is hosted in GitLab under the `meridian/dataforge` group:

- `meridian/dataforge/infrastructure` — Terraform modules, Kubernetes manifests
- `meridian/dataforge/pipelines` — Spark jobs, Kafka consumers/producers
- `meridian/dataforge/orchestration` — Airflow DAGs, dbt projects
- `meridian/dataforge/api` — FastAPI services
- `meridian/dataforge/monitoring` — Grafana dashboards, alert rules
- `meridian/dataforge/docs` — Project documentation (this repository)
- `meridian/dataforge/quality` — Great Expectations suites, data tests

## Communication Channels

- **Slack:** #dataforge-engineering, #dataforge-incidents, #dataforge-releases
- **Jira:** MFS-DATAFORGE board
- **Confluence:** Meridian > Technology > DataForge
- **War Room:** Every Wednesday 10:00 AM EST for cross-team sync
- **On-Call Rotation:** PagerDuty — dataforge-oncall schedule
