# Step 4 — Verify the connector

Verify the invariants that cause silent data corruption. A connector that returns rows
is not the same thing as a correct connector.

## Preferred — the generic test suite

The connector library ships `LakeflowConnectTests`, which exercises any
`LakeflowConnect` implementation against its source. It is a plain class of `test_*`
methods, so it runs standalone via `pytest.main` — no venv needed.

What it checks:

| Test | Catches |
|---|---|
| `test_list_tables` | tables listed and reachable |
| `test_get_table_schema` | schema is a valid `StructType` and matches real records |
| `test_read_table_metadata` | `ingestion_type` valid; `cdc*` carries `primary_keys` + `cursor_field` |
| `test_read_table` | records conform to the declared schema |
| `test_read_table_deletes` | `cdc_with_deletes` only; skipped otherwise |
| **`test_read_terminates`** | **the offset protocol converges** — catches infinite pagination before it reaches a pipeline |
| `test_every_column_populated_by_at_least_one_record` | a schema declaring fields the API never returns (simulate mode only) |
| `test_invalid_table_name` | unknown tables fail cleanly |

**Reachability caveat.** The suite lives in the connector repo's `tests/` tree, which is
not part of the installed wheel. So importing it generally requires a Git-folder clone
of `databrickslabs/lakeflow-community-connectors` on `sys.path`. Check rather than
assume:

```python
try:
    from tests.unit.sources.test_suite import LakeflowConnectTests
    suite_available = True
except ImportError:
    suite_available = False
print("generic suite available:", suite_available)
```

If available, subclass and run it:

```python
import os, json, pytest

os.environ["CONNECTOR_TEST_MODE"] = "live"
os.environ["CONNECTOR_TEST_CONFIG_JSON"] = json.dumps({
    "api_key": dbutils.secrets.get(scope="my_scope", key="my_source_token"),
    "base_url": "https://api.example.com",
})

class TestMySource(LakeflowConnectTests):
    connector_class = MySourceLakeflowConnect

pytest.main(["-x", "-q", "--no-header", __file__])
```

Class attributes:

| Attribute | Purpose |
|---|---|
| `connector_class` | **Required.** Your `LakeflowConnect` subclass. |
| `config` | Init options passed to `connector_class.__init__`. Defaults to the env-var credentials. |
| `table_configs` | Per-table options keyed by table name (e.g. GitHub's `owner`/`repo`). |
| `sample_records` | Max records consumed per table during read tests. Default 200. |
| `simulator_source` | Source name for a simulator spec, if one exists. |
| `replay_config` | Stand-in credentials for simulate/replay mode. |

The suite tests every table `list_tables()` returns; there is no "only these tables"
attribute. Narrow a run with pytest's `-k`.

Credentials come from `CONNECTOR_TEST_CONFIG_JSON` (inline JSON) or
`CONNECTOR_TEST_CONFIG_PATH` (a file path). Read the secret with
`dbutils.secrets.get` so it stays redacted in output — never hardcode it.

`CONNECTOR_TEST_MODE=live` runs against the real source; `simulate` runs offline
against a spec + corpus and is the default when a simulator spec exists.

## Fallback — explicit checks

If the suite is not importable, run these directly, and **tell the user you did this
instead of running the generic suite**. Do not present it as equivalent — it is weaker.

```python
c = MySourceLakeflowConnect(config)

tables = c.list_tables()
assert tables, "list_tables() returned nothing"

for t in tables_under_test:
    schema = c.get_table_schema(t, {})
    meta = c.read_table_metadata(t, {})

    assert meta["ingestion_type"] in {"snapshot", "cdc", "cdc_with_deletes", "append"}
    if meta["ingestion_type"] in {"cdc", "cdc_with_deletes"}:
        assert meta.get("primary_keys"), f"{t}: cdc requires primary_keys"
        assert meta.get("cursor_field"), f"{t}: cdc requires cursor_field"

    records, offset = c.read_table(t, None, {})
    first = next(iter(records), None)
    assert first is not None, f"{t}: no records returned"
    unexpected = set(first) - set(schema.fieldNames())
    assert not unexpected, f"{t}: record fields absent from schema: {unexpected}"

    # THE CRITICAL ONE: the offset protocol must converge.
    prev, guard = offset, 0
    while guard < 50:
        recs, nxt = c.read_table(t, prev, {})
        list(recs)
        if nxt == prev:
            break                     # terminated correctly
        prev, guard = nxt, guard + 1
    else:
        raise AssertionError(f"{t}: read_table did not terminate in 50 iterations")
```

Never skip the termination check. A non-converging offset means a pipeline that
paginates forever, and it does not surface as an error — just an update that never
finishes.

## Optional — validate a simulator spec against live

If a simulator spec (`endpoints.yaml`) exists, the simulator doubles as a live spec
validator: in `live` mode with a spec + corpus present it forwards each request to the
real API, runs the same request through the simulate handler, diffs the two, and writes
a JSON report next to the cassette.

Severity, most decisive first: `status_code` → `shape` (dict vs array, meaning wrong
wrapper config) → `field set` (stale corpus) → `type` (schema drift). This is what keeps
a connector honest as the API moves. Optional for a workspace-local connector; expected
if the user later contributes upstream.

## Reporting

Say which checks ran, which passed, which failed with the real error, and which were
skipped and why. If the suite could not run at all, say that explicitly rather than
implying the fallback covered the same ground. Do not advance to Step 5 with failures
outstanding.
