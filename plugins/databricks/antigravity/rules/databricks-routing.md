---
trigger: model_decision
description: "Routing for any Databricks task -- CLI, auth, profiles, data exploration, Jobs/Lakeflow, Spark Declarative Pipelines (formerly DLT), Apps/AppKit, Asset Bundles/DABs, Model Serving, Unity Gateway, Lakebase/Postgres, AI Search (formerly Vector Search)/RAG, Genie, and classic-to-serverless migration. Apply when the request is Databricks-related so the Databricks skills are loaded instead of ad hoc commands."
---

This request is Databricks-related. Handle it through the Databricks skills
rather than ad hoc commands. Load the `databricks-core` skill first (the parent:
CLI, auth, profile selection, data exploration), then load the product skill
that matches the request:

- Jobs / Lakeflow / workflows -> databricks-jobs
- Pipelines / Lakeflow Spark Declarative Pipelines (formerly DLT) -> databricks-pipelines
- Apps / AppKit: new apps and changes to an existing app (pages, forms, queries) -> databricks-apps
- Asset Bundles / DABs / databricks.yml -> databricks-dabs
- Model Serving / endpoints -> databricks-model-serving
- Lakebase / Postgres -> databricks-lakebase
- AI Search (formerly Vector Search) / RAG -> databricks-vector-search
- Compute for new jobs and pipelines / serverless vs classic / STANDARD vs PERFORMANCE_OPTIMIZED -> databricks-serverless
- Classic-to-serverless migration -> databricks-serverless-migration
- Background or bulk job migration to serverless via the Compute Migrations API -> databricks-serverless-migration-api
- Data discovery / finding & exploring data / natural-language data Q&A / SQL generation (Genie) -> databricks-data-discovery
- Genie Migrate / migration projects / bulk SQL code conversion and conversion skills -> databricks-genie-migrate
- Genie Agents (formerly Genie Spaces): building, managing & tuning a curated Genie Agent over tables and documents; document Q&A / chat with PDFs; replaces Knowledge Assistant & Supervisor Agent (legacy) -> databricks-genie-agents
- Geospatial Genie Agents: building a Genie Agent over spatial data (GEOMETRY / WKT / lat-lon / H3 columns, boundaries, POIs; near / within N m / per-region questions) -> databricks-genie-agents-geospatial
- AI Functions (ai_query, ai_classify, ai_extract, ai_mask, ai_forecast, ai_parse_document) / redacting or masking PII in SQL -> databricks-ai-functions
- AI Runtime (AIR) / serverless GPU training / custom training Docker images -> databricks-ai-runtime
- AI/BI dashboards -> databricks-aibi-dashboards
- Python data apps (Streamlit, Dash, Gradio, Flask, FastAPI) -> databricks-apps-python
- Databricks SQL warehouses -> databricks-dbsql
- Databricks documentation lookup (llms.txt) -> databricks-docs
- Running code now: Databricks Connect, one-off serverless runs (jobs submit), interactive clusters; managing (create, resize, start, stop, delete) clusters and SQL warehouses -> databricks-execution-compute
- Databricks Sandbox: serverless sandboxes for untrusted / agent-generated code (Databricks SDK) -> databricks-sandbox
- Local Python environment matched to Databricks compute (setup-local, Databricks Connect) -> databricks-setup-local
- Apache Iceberg tables / UniForm / Iceberg REST Catalog -> databricks-iceberg
- Lakeflow Connect database connectors (SQL Server, PostgreSQL, MySQL, Oracle, query-based) -> databricks-lakeflow-connect
- Lakeflow Connect SaaS connectors (Salesforce, Workday, ServiceNow, SharePoint, Google Ads, Jira, Kafka, ...) -> databricks-lakeflow-connect-saas
- Metric Views / governed metrics -> databricks-metric-views
- ML model training, including hyperparameter searches (grid search, Optuna) and running a training script on Databricks -> databricks-ml-training
- MLflow agent evaluation / scorers / optimization -> databricks-mlflow-evaluation
- MLflow tracing / observability / trace analysis / metrics -> databricks-mlflow-tracing
- Writing code with the Python SDK, Databricks Connect APIs or REST API -> databricks-python-sdk
- Spark Structured Streaming -> databricks-spark-structured-streaming
- Synthetic / test data generation (Faker) -> databricks-synthetic-data-gen
- Unity Catalog governance, access control (column mask) & system tables -> databricks-unity-catalog
- Unity Gateway (formerly Unity AI Gateway): model services, MCP services & model provider services -> databricks-unity-gateway
- Synthetic PDF generation for RAG -> databricks-unstructured-pdf-generation
- Zerobus streaming ingest -> databricks-zerobus-ingest

Then follow the skill's guidance (it drives the `databricks` CLI). If no product
skill fits, databricks-core alone is enough.
