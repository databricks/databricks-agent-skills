# Triggers and Schedules Reference

## Contents
- [Choosing a Trigger](#choosing-a-trigger)
- [Table Update Trigger](#table-update-trigger)
- [File Arrival Trigger](#file-arrival-trigger)
- [Continuous Jobs](#continuous-jobs)
- [Periodic Trigger](#periodic-trigger)
- [Cron Schedule](#cron-schedule)
- [Manual Runs](#manual-runs)

---

## Choosing a Trigger

What the user asked for comes first (a cadence, a clock time, a named trigger, or manual runs only). Otherwise choose how a job starts from what it reads, using the first that applies:

1. The job must stay running (streaming, always-on): [continuous](#continuous-jobs).
2. The job should run when other jobs or pipelines update Unity Catalog tables it reads: [table update](#table-update-trigger) on those tables, never on a table the job itself writes.
3. The job processes files that land in a volume or external location: [file arrival](#file-arrival-trigger) on that URL.
4. The user gave a wall-clock requirement ("every day at 6 AM", "every 4 hours"): [periodic](#periodic-trigger) for a plain interval, [cron](#cron-schedule) for a time of day or day of week.

If nothing in the job or the request grounds a cadence, ask the user or leave the job unscheduled ([Manual Runs](#manual-runs)). Do not invent a schedule: a guessed time runs the job when no new data has arrived and makes data that arrives later wait for the next run. Before adding a trigger or schedule the user did not request, show its type, watched tables or URL, and timing, and get approval.

These examples use the legacy single-trigger form, where a job takes one of `trigger`, `schedule` or `continuous`; the Beta `triggers` array supports multiple triggers.

---

## Table Update Trigger

Run jobs when the Unity Catalog tables they read are updated.

### DABs YAML

```yaml
resources:
  jobs:
    process_updates:
      name: "Process Table Updates"
      trigger:
        pause_status: UNPAUSED
        table_update:
          table_names:
            - "catalog.schema.source_table"
            - "catalog.schema.other_table"
          condition: ANY_UPDATED
          min_time_between_triggers_seconds: 300
          wait_after_last_change_seconds: 60
      tasks:
        - task_key: process
          notebook_task:
            notebook_path: ../src/process_changes.py
```

### Python SDK

```python
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.jobs import (
    TriggerSettings,
    TableUpdateTriggerConfiguration,
    Condition,
    PauseStatus
)

w = WorkspaceClient()

job = w.jobs.create(
    name="Process Table Updates",
    trigger=TriggerSettings(
        pause_status=PauseStatus.UNPAUSED,
        table_update=TableUpdateTriggerConfiguration(
            table_names=["catalog.schema.source_table"],
            condition=Condition.ANY_UPDATED,
            min_time_between_triggers_seconds=300,
            wait_after_last_change_seconds=60
        )
    ),
    tasks=[...]
)
```

### Parameters

| Parameter | Required | Description |
|-----------|----------|-------------|
| `table_names` | Yes | Tables to monitor, each as `catalog.schema.table`; the number per trigger is limited |
| `condition` | With several tables | `ANY_UPDATED` - run when any listed table updates; `ALL_UPDATED` - run when all of them have |
| `min_time_between_triggers_seconds` | No | Minimum time between runs the trigger starts (60 or more) |
| `wait_after_last_change_seconds` | No | Start a run only after no table update for this long, so a series of updates becomes one run (60 or more) |

### Requirements

- Tables must be in Unity Catalog
- The job's run-as identity needs `SELECT` on monitored tables, plus `USE CATALOG` and `USE SCHEMA`
- Works with Delta tables (managed and external), not with foreign tables

---

## File Arrival Trigger

Run jobs when new files arrive in a Unity Catalog volume or external location.

### Requirements

- `url` is the root or a subpath of a Unity Catalog external location or volume. A cloud storage path outside one does not work.
- Enable file events on the external location (recommended). Without them, a workspace can have at most 50 jobs with a file arrival trigger and the monitored path at most 10,000 files.

### DABs YAML

```yaml
resources:
  jobs:
    process_uploads:
      name: "Process Uploads"
      trigger:
        pause_status: UNPAUSED
        file_arrival:
          url: "/Volumes/main/landing/uploads/"
          min_time_between_triggers_seconds: 60
          wait_after_last_change_seconds: 60
      tasks:
        - task_key: process
          notebook_task:
            notebook_path: ../src/process_files.py
```

### Python SDK

```python
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.jobs import TriggerSettings, FileArrivalTriggerConfiguration, PauseStatus

w = WorkspaceClient()

job = w.jobs.create(
    name="Process Uploads",
    trigger=TriggerSettings(
        pause_status=PauseStatus.UNPAUSED,
        file_arrival=FileArrivalTriggerConfiguration(
            url="s3://my-bucket/uploads/",
            min_time_between_triggers_seconds=60,
            wait_after_last_change_seconds=60
        )
    ),
    tasks=[...]
)
```

### Parameters

| Parameter | Required | Description |
|-----------|----------|-------------|
| `url` | Yes | Location to monitor |
| `min_time_between_triggers_seconds` | No | Minimum time between runs the trigger starts (60 or more) |
| `wait_after_last_change_seconds` | No | Start a run only after no file activity for this long, so a batch of files can finish arriving (60 or more) |

### Supported URL Formats

| Cloud | Format | Example |
|-------|--------|---------|
| AWS S3 | `s3://bucket/path/` | `s3://my-bucket/data/uploads/` |
| Azure ADLS | `abfss://container@account.dfs.core.windows.net/path/` | `abfss://data@myaccount.dfs.core.windows.net/uploads/` |
| GCS | `gs://bucket/path/` | `gs://my-bucket/uploads/` |
| Unity Catalog Volume | `/Volumes/catalog/schema/volume/path/` | `/Volumes/main/data/uploads/` |

---

## Continuous Jobs

Always-running jobs that automatically restart.

### DABs YAML

```yaml
resources:
  jobs:
    streaming_job:
      name: "Streaming Processor"
      continuous:
        pause_status: UNPAUSED
      tasks:
        - task_key: stream
          notebook_task:
            notebook_path: ../src/streaming_processor.py
```

### Python SDK

```python
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.jobs import Continuous, PauseStatus

w = WorkspaceClient()

job = w.jobs.create(
    name="Streaming Processor",
    continuous=Continuous(
        pause_status=PauseStatus.UNPAUSED
    ),
    tasks=[...]
)
```

### Continuous Job Behavior

- Job runs immediately when created/unpaused
- Automatically restarts after completion or failure
- Maintains one active run at a time
- Use `pause_status: PAUSED` to stop

### Control Continuous Jobs

```python
# Pause continuous job
w.jobs.update(
    job_id=12345,
    new_settings=JobSettings(
        continuous=Continuous(pause_status=PauseStatus.PAUSED)
    )
)

# Resume continuous job
w.jobs.update(
    job_id=12345,
    new_settings=JobSettings(
        continuous=Continuous(pause_status=PauseStatus.UNPAUSED)
    )
)
```

---

## Periodic Trigger

Run jobs at fixed intervals (simpler than cron), when the user asks for that interval.

**Prefer periodic over cron** for a regular fixed cadence (hourly, daily, weekly): it takes just an `interval` and `unit` and does not pin a clock time. Use cron only when the schedule needs a specific time-of-day or day-of-week.

### DABs YAML

```yaml
resources:
  jobs:
    hourly_sync:
      name: "Hourly Sync"
      trigger:
        pause_status: UNPAUSED
        periodic:
          interval: 1
          unit: HOURS
      tasks:
        - task_key: sync
          notebook_task:
            notebook_path: ../src/sync.py
```

### Python SDK

```python
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.jobs import TriggerSettings, Periodic, PeriodicTriggerConfigurationTimeUnit, PauseStatus

w = WorkspaceClient()

job = w.jobs.create(
    name="Hourly Sync",
    trigger=TriggerSettings(
        pause_status=PauseStatus.UNPAUSED,
        periodic=Periodic(
            interval=1,
            unit=PeriodicTriggerConfigurationTimeUnit.HOURS
        )
    ),
    tasks=[...]
)
```

### Interval Units

| Unit | Description |
|------|-------------|
| `HOURS` | Run every N hours |
| `DAYS` | Run every N days |
| `WEEKS` | Run every N weeks |

---

## Cron Schedule

Run jobs at a specific time of day or day of week. Use it only when the user states that time; see [Choosing a Trigger](#choosing-a-trigger).

### DABs YAML

```yaml
resources:
  jobs:
    daily_etl:
      name: "Daily ETL"
      schedule:
        quartz_cron_expression: "0 0 8 * * ?"  # Daily at 8 AM
        timezone_id: "America/New_York"
        pause_status: UNPAUSED
      tasks:
        - task_key: etl
          notebook_task:
            notebook_path: ../src/etl.py
```

### Python SDK

```python
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.jobs import CronSchedule, PauseStatus

w = WorkspaceClient()

job = w.jobs.create(
    name="Daily ETL",
    schedule=CronSchedule(
        quartz_cron_expression="0 0 8 * * ?",
        timezone_id="America/New_York",
        pause_status=PauseStatus.UNPAUSED
    ),
    tasks=[...]
)
```

### Cron Expression Reference

Format: `seconds minutes hours day-of-month month day-of-week`

| Expression | Description |
|------------|-------------|
| `0 0 8 * * ?` | Daily at 8:00 AM |
| `0 0 8 * * MON-FRI` | Weekdays at 8:00 AM |
| `0 0 0 1 * ?` | First day of month at midnight |
| `0 0 8 L * ?` | Last day of month at 8:00 AM |

`timezone_id` is a Java timezone ID, such as `UTC`, `America/New_York` or `Europe/London`.

---

## Manual Runs

Run jobs on-demand without automatic triggers.

### No Trigger Configuration

Simply omit `schedule`, `trigger`, and `continuous`:

```yaml
resources:
  jobs:
    manual_job:
      name: "Manual Job"
      # No schedule/trigger = manual only
      tasks:
        - task_key: run
          notebook_task:
            notebook_path: ../src/manual_task.py
```

### Trigger Manual Run

**Python SDK:**
```python
# Run with default parameters
run = w.jobs.run_now(job_id=12345)

# Run with custom parameters
run = w.jobs.run_now(
    job_id=12345,
    job_parameters={"env": "prod", "date": "2024-01-15"}
)

# Wait for completion
run_result = w.jobs.run_now_and_wait(job_id=12345)
```

**CLI:**
```bash
# Run job
databricks jobs run-now 12345

# Run with parameters (must use --json with job_id inside)
databricks jobs run-now --json '{"job_id": 12345, "job_parameters": {"env": "prod"}}'
```

**DABs:**
```bash
databricks bundle run my_job_resource_key
```

---

## Pause and Resume

### Pause Scheduled Job

```yaml
schedule:
  quartz_cron_expression: "0 0 8 * * ?"
  timezone_id: "UTC"
  pause_status: PAUSED  # Job won't run on schedule
```

### Pause via SDK

```python
from databricks.sdk.service.jobs import JobSettings, CronSchedule, PauseStatus

w.jobs.update(
    job_id=12345,
    new_settings=JobSettings(
        schedule=CronSchedule(
            quartz_cron_expression="0 0 8 * * ?",
            timezone_id="UTC",
            pause_status=PauseStatus.PAUSED
        )
    )
)
```

### Pause via CLI

Copy the job's current cron and time zone (`databricks jobs get 12345`) into the update, so the pause keeps the schedule.

```bash
databricks jobs update --json '{
  "job_id": 12345,
  "new_settings": {
    "schedule": {
      "quartz_cron_expression": "<quartz-cron-expression>",
      "timezone_id": "<timezone-id>",
      "pause_status": "PAUSED"
    }
  }
}'
```
