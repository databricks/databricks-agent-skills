# Setup Pipeline

## IMPORTANT: Use managed ingestion for connector sources

When a Lakeflow Connect managed connector supports the source (SaaS and database sources such as Salesforce, Workday, ServiceNow, Google Analytics, SQL Server, PostgreSQL, MySQL, or Oracle; and file sources such as Google Drive and SharePoint), prefer managed ingestion over Spark Declarative Pipeline (SDP) code — it handles API rate limiting, incremental sync, and schema changes for the user. Use the `databricks-lakeflow-connect` skill (databases) or the `databricks-lakeflow-connect-saas` skill (SaaS and file sources) for source-specific setup, permissions, and troubleshooting.

## Overview

This skill guides you through setting up a newly created Spark Declarative Pipeline (SDP) with initial datasets.

## Workflow Overview

Follow this sequence when setting up a new pipeline:

**IMPORTANT: This workflow starts with a blank pipeline. Do not inspect the pipeline or its directory.**

```
1. Gather Data Context
   └── Read the source tables and a sample of their rows to understand source data
       ├── Identify schema, columns, data types
       └── Understand data relationships

2. Present the user with two options:
   └── They can propose a pipeline architecture of their choice
   └── You can propose a medallion architecture (Bronze → Silver → Gold) pipeline, which they can iteratively modify
       └── If they use your template, ask for confirmation or modifications

3. Create Pipeline Files (parallel)
   └── Create all dataset files with their transformation code in parallel
   └── Create each as a .sql or .py file, never a notebook
   └── Ensure all dependencies are implemented correctly
   └── Use Python by default
```

## Key Principles

### Parallel Operations

**IMPORTANT: When working with multiple files, You MUST use parallel tool calls for efficiency:**

- **ALWAYS create multiple files in parallel** (use a single message with multiple tool calls)
- **DO NOT wait for individual file operations to complete before starting the next** - batch them together
