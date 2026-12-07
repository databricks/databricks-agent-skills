# `ai_forecast` — Full Reference

**Table-valued function**: returns rows, not a scalar. Call with `SELECT * FROM ai_forecast(...)`; from PySpark it must go through `spark.sql()`. Needs a **Pro or Serverless** SQL warehouse. Pass `version => '2'`: version 2 is GA and recommended for most use cases; version 1 is the default, in Public Preview, and on a deprecation path. Some workspaces, including those with the compliance security profile, need a workspace admin to turn on **AI Forecast V2** on the **Previews** page; until then, omit `version` to run version 1 (the default) without the version 2 arguments. See the [Overview table](../SKILL.md#overview) for the signature summary.

## Parameters

| Parameter | Type | Description |
|---|---|---|
| `observed` | TABLE / subquery | Training data; filter or join inside the subquery as needed |
| `horizon` | DATE / TIMESTAMP / STRING | Right-exclusive end of the forecast period (timestamp-castable) |
| `time_col` | STRING | DATE or TIMESTAMP column in `observed` (output preserves its type) |
| `value_col` | STRING or ARRAY<STRING> | One column, or `ARRAY('a', 'b')` for several (≤100 per group); must be castable to DOUBLE; always DOUBLE in output |
| `group_col` | STRING or ARRAY<STRING> (optional) | Partition into one forecast series per group value |
| `covariate_col` | STRING or ARRAY<STRING> (optional, version 2) | External covariates such as price or weather. Future covariate: add rows up to `horizon` with the covariate set and `value_col` NULL. Past-only covariate: populate historical rows only |
| `prediction_interval_width` | DOUBLE or ARRAY<DOUBLE> (optional, default 0.95; array: version 2) | Interval width, between 0 and 1 exclusive (narrower = less conservative); an array returns one `{v}_upper_<d>`/`{v}_lower_<d>` pair per width |
| `frequency` | STRING (optional) | Forecast step, e.g. `'D'`, `'W'`, `'MS'` (pandas offset alias), inferred if omitted; in version 2, a value you set must match the inferred granularity within each group |
| `holiday_region` | STRING (optional, version 2) | Models holiday effects for a region code, e.g. `'US'` |
| `positive_only` | BOOLEAN (optional, version 2, default FALSE) | Constrains forecasts to be non-negative (sales, counts, inventory) |
| `seed` | number (optional, version 1 only) | Seed for reproducible forecasts |
| `parameters` | JSON string (optional, version 1 only) | Model hyperparameters (keys below); any unspecified key is auto-tuned |
| `version` | STRING (optional) | `'1'` (default) or `'2'`; `covariate_col`, `holiday_region` and `positive_only` require `'2'` |

**`parameters` JSON keys** (version 1 only; all optional, auto-determined if omitted):

| Key | Meaning |
|---|---|
| `global_floor` | Lower bound of the metric's domain, e.g. `0` for costs or counts; applies to the training data and the forecast alike |
| `global_cap` | Upper bound of the metric's domain (saturation ceiling); applies to the training data and the forecast alike |
| `daily_order` | Fourier order of the daily seasonality component |
| `weekly_order` | Fourier order of the weekly seasonality component |

**Output:** the `time_col` (+ `group_col` if given), then per value column `{metric}_forecast`, `{metric}_upper`, `{metric}_lower` (all DOUBLE).

## Patterns

```sql
-- Grouped, multi-metric, custom interval, filtered input, version 2
SELECT *
FROM ai_forecast(
    observed => TABLE(
        SELECT date, region, units, revenue
        FROM daily_kpis
        WHERE date >= '2024-01-01'           -- filter/join inside the subquery
    ),
    horizon                   => '2027-01-01',      -- right-exclusive: forecasts through 2026-12-31
    time_col                  => 'date',
    value_col                 => ARRAY('units', 'revenue'),
    group_col                 => 'region',          -- one series per region
    prediction_interval_width => 0.80,
    positive_only             => true,              -- units/revenue can't be negative
    version                   => '2'
);
-- Returns per (date, region): units_forecast/_upper/_lower, revenue_forecast/_upper/_lower
```

In version 2, set `positive_only => true` for metrics that cannot be negative. In version 1, `global_floor` and `global_cap` define the metric's domain; they apply to the training data and the forecast alike, so they cannot tightly constrain the forecasted values alone.

```python
# PySpark: table-valued, so call via spark.sql() (no DataFrame API form)
result = spark.sql("""
    SELECT * FROM ai_forecast(
        observed  => TABLE(SELECT date, sales FROM catalog.schema.daily_sales),
        horizon   => '2027-01-01', time_col => 'date', value_col => 'sales', version => '2')
""")
```

## Notes

- Version 2 uses a research-optimized time series foundation model; version 1 uses a prophet-like piecewise linear and seasonality model.
- Several intervals: in version 2, pass all widths as an array in one call, for example `prediction_interval_width => ARRAY(0.8, 0.95)`; the intervals nest, in columns `{v}_upper_8`, `{v}_lower_8`, `{v}_upper_95`, `{v}_lower_95` (the suffix is the digits after the decimal point). Version 1 takes one width per call, and intervals from separate calls are not guaranteed to nest.
- Any number of groups; ≤100 metrics per group.
