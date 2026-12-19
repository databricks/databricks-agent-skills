# The LakeflowConnect interface

Implement `LakeflowConnect` and the framework handles Spark Python Data Source
registration, streaming, offset checkpointing, and type coercion for you.

**Read the real interface, not this summary.** After Step 3a the repo is in the
workspace. Export
`src/databricks/labs/community_connector/interface/lakeflow_connect.py` with
`databricks workspace export <path> --format AUTO --file <local-file>` and read that
export as the authoritative interface. What follows is a summary to orient you
and to call out the rules that matter; where the two disagree, the repo wins — and say
so rather than following this file.

If the repo is not on disk, the upstream copies are
[`lakeflow_connect.py`](https://github.com/databrickslabs/lakeflow-community-connectors/blob/master/src/databricks/labs/community_connector/interface/lakeflow_connect.py)
and
[`example.py`](https://github.com/databrickslabs/lakeflow-community-connectors/blob/master/src/databricks/labs/community_connector/sources/example/example.py),
or introspect the installed wheel
(`import inspect; print(inspect.getsource(LakeflowConnect))`).

## The contract

```python
from typing import Iterator
from pyspark.sql.types import StructType
from databricks.labs.community_connector.interface.lakeflow_connect import LakeflowConnect

class MySourceLakeflowConnect(LakeflowConnect):

    def __init__(self, options: dict[str, str]) -> None:
        self.options = options            # auth + connection params, from the UC connection

    def list_tables(self) -> list[str]:
        """Table names this connector supports. Static list or fetched from the API."""

    def get_table_schema(self, table_name: str, table_options: dict[str, str]) -> StructType:
        """Schema for one table."""

    def read_table_metadata(self, table_name: str, table_options: dict[str, str]) -> dict:
        """{"primary_keys": [...], "cursor_field": "...", "ingestion_type": "..."}"""

    def read_table(
        self, table_name: str, start_offset: dict, table_options: dict[str, str]
    ) -> tuple[Iterator[dict], dict]:
        """Return (records, end_offset). Called repeatedly to paginate."""

    def read_table_deletes(
        self, table_name: str, start_offset: dict, table_options: dict[str, str]
    ) -> tuple[Iterator[dict], dict]:
        """Only required when ingestion_type is 'cdc_with_deletes'."""
```

## The pagination / offset protocol

This is the part people get wrong. Read it carefully.

- The framework calls `read_table` **repeatedly**. Each call returns
  `(records, end_offset)`, and that `end_offset` becomes the next call's `start_offset`.
- **Pagination stops when the returned offset equals `start_offset`.** If your offset
  never converges, the pipeline loops forever; if it converges too early, you silently
  drop data.
- `start_offset` is `None` **only** on the very first call of the very first run. On
  later runs the framework passes the checkpointed offset — so never assume `None`
  means "start from the beginning" without handling the resume case.
- For a table that cannot be read incrementally, return `None` as the offset to read
  everything in one batch.
- `read_table_deletes` follows the identical protocol.

## Rules that prevent silent data corruption

Violating these does **not** fail the first run. It corrupts data later.

**Schema (`get_table_schema`)**
- Prefer `StructType` over `MapType`. `MapType` forces every value to one type and
  throws away real typing.
- Do not flatten nested fields — model the nesting.
- Prefer `LongType` over `IntegerType`. Source IDs overflow `IntegerType`.
- If a `StructType` field is absent from a response, use `None` — **not** `{}`.

**Metadata (`read_table_metadata`)**
- `ingestion_type` is one of `snapshot`, `cdc`, `cdc_with_deletes`, `append`.
- For `cdc` and `cdc_with_deletes`, **both** `primary_keys` and `cursor_field` are
  required. A missing/empty `primary_keys` means merges cannot match rows —
  `SCD_TYPE_1` degrades to a no-op and duplicates accumulate.
- `cursor_field` must be **monotonic** and server-side filterable. A field that can go
  backwards (or is only sortable client-side) will skip records permanently.
- Only claim `cdc_with_deletes` if you actually implement `read_table_deletes`.

**Records (`read_table`)**
- Return **raw parsed JSON dicts**. Do not coerce values to match
  `get_table_schema()` — the framework does that. Pre-coercing causes double
  conversion and type errors.

**Options**
- Per-table parameters belong in `table_options`, not in the global connection
  options. Only put a parameter in `table_options` if it is genuinely required to
  reach the data (e.g. a namespace, an account id).

## File layout

For a connector local to a workspace, one file is fine. Keep the class name
`<Source>LakeflowConnect`. If it grows past ~1000 lines, split it.

To register it as a Spark data source, expose a `LakeflowSource` subclass from the
source's `__init__.py` (see `sources/example/__init__.py`):

```python
from databricks.labs.community_connector.sparkpds import LakeflowSource

class MySourceDataSource(LakeflowSource):
    _lakeflow_connect_cls = MySourceLakeflowConnect
```

**Which registration call depends on where it runs:**

- **In an SDP pipeline** (Step 5, the deployment path) — register by **name**:
  `register(spark, "my_source")`. This loads the merged `_generated_*` file and is the
  only form that works on serverless. See `pipeline.md` 5c for the full detail
  and the three modes.
- **Interactively / for testing** on a cluster where the source module imports normally —
  `spark.dataSource.register(MySourceDataSource)` (the class directly) is fine.

`register()` (the name form) takes a **string only** and raises `TypeError` if handed a
class — the class-based `register(spark, SomeClass)` lines in the labs repo's
`pipeline-spec/example_ingest.py` are buggy; don't copy them.

## Partitioned reads

Only if the source supports parallel range/key partitioning and the user needs the
throughput. Add the `SupportsPartitionedStream` mixin (streaming + batch) or
`SupportsPartition` (batch only), from
`databricks.labs.community_connector.interface.supports_partition`. Skip this for a
first connector.
