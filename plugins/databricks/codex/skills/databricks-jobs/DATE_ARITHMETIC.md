# Dates relative to the run

This workspace has the Math in Parameters preview: a dynamic value reference can shift the run's date before formatting it. Use such an expression whenever a parameter, condition operand or run override needs a date relative to each run, such as yesterday, last week or the previous hour.

- Write the expression instead of a fixed date, or date code in the notebook, script, SQL or an extra task. The only exceptions are listed under **Not supported**.
- If the user has not said whether a date is relative to the scheduled time (`job.trigger.time`) or the time the run actually starts (`job.start_time`), ask before writing anything. Never pick one for them. For a job with a table update trigger, also offer the commit time (`job.trigger.table_update.commit_timestamp`).
- When only answering a question, without changing a job, show both times and explain the difference in one sentence.

## Syntax

`{{(<date> <+ or -> <amount>.<unit>).<format>}}`, for example `{{(job.trigger.time - 1.day).iso_date}}`.

The date is `job.trigger.time`, `job.start_time`, or, for a job with a table update trigger, `job.trigger.table_update.commit_timestamp` (``job.trigger.table_update.`<catalog.schema.table>`.commit_timestamp`` for one table of a multi-table trigger). The expression shifts it in UTC, then formats the result. Spaces are optional around the operator and just inside `{{ }}` and `( )`. Nothing may come between `)` and `.<format>`.

## Units, amounts and formats

- Units: `minute`, `hour`, `day`, `week`, `month` and `year`, singular or plural (`1.day` and `1.days` are the same). Lowercase only. Seconds and milliseconds are not supported.
- Amount: a whole number from 1, with no leading zeros. It is capped at 2000 years' worth in that unit; the error names the exact limit.
- Formats: `iso_date`, `iso_datetime`, `timestamp_ms`, `year`, `month`, `day`, `hour`, `minute`, `second`, `iso_weekday` (1 is Monday, 7 is Sunday) and `is_weekday` (`true` or `false`). `month`, `day`, `hour`, `minute` and `second` are not zero-padded.

## Rules

- One shift per `{{ }}`, with the date first: `(job.trigger.time - 1.day)`, never `(1.day - job.trigger.time)`.
- For no shift, use the plain reference, such as `{{job.trigger.time.iso_date}}`. A zero amount is rejected.
- Errors in the expression are reported when the job is saved or a run is submitted. Fix the expression; an error never means the feature is unavailable.

## Where it works

Anywhere a plain date reference works: job parameter defaults, task parameters such as notebook `base_parameters` or a task's `parameters`, `condition_task` operands, and `job_parameters` when running or repairing a job. In a For Each task, use expressions in the nested task's parameters; `inputs` keeps its existing rules.

It does not work inside notebook, script or SQL code, or in SQL condition queries, none of which resolve references. For a SQL condition, put the expression in a job parameter and use the parameter's marker, such as `:run_date`, in the query. A check fills in `job.trigger.time` but has no value for `job.start_time` or a commit timestamp.

## Not supported

- Shifting anything other than a date: job parameters, task values, `{{input}}` or other references.
- Arithmetic on a formatted part, such as `{{job.start_time.hour - 1}}`. Shift first instead: `{{(job.start_time - 1.hour).hour}}`.
- An amount taken from a parameter, more than one shift in one reference, `*` or `/`, negative amounts, and seconds.

Offer a fixed amount in a supported unit when that meets the need. Only when it cannot, as with an offset taken from a parameter or one that needs seconds, say so and suggest passing the run's timestamp to the task (`{{job.trigger.time.timestamp_ms}}` or `{{job.start_time.timestamp_ms}}`) and doing the arithmetic in code. Never answer only that it cannot be done.

## Past dates

- A Run now override is resolved for the new run, so an expression in it shifts that new run's date. To process one specific past date, pass the date itself, such as `"run_date": "2026-10-20"`.
- To process a range of past dates, point the user to **Run backfill** in the job page's Run now menu; you cannot start a backfill yourself. It is not offered for continuous jobs, or when the user cannot run the job.

## Examples

A job parameter holding the day before each scheduled run:

```json
{ "parameters": [{ "name": "run_date", "default": "{{(job.trigger.time - 1.day).iso_date}}" }] }
```

A notebook task reading the 7 days before each scheduled run:

```json
"base_parameters": {
  "start_date": "{{(job.trigger.time - 7.days).iso_date}}",
  "end_date": "{{(job.trigger.time - 1.day).iso_date}}"
}
```

An hourly job processing the previous hour:

```json
"base_parameters": {
  "process_date": "{{(job.trigger.time - 1.hour).iso_date}}",
  "process_hour": "{{(job.trigger.time - 1.hour).hour}}"
}
```

A condition task that runs downstream tasks only on the last day of the month:

```json
{
  "task_key": "is_month_end",
  "condition_task": {
    "left": "{{(job.trigger.time + 1.day).day}}",
    "op": "EQUAL_TO",
    "right": "1"
  }
}
```
