# Route four document classes with AUTO CDC FROM SNAPSHOT

Use this example for Document Parsing → Classification → Route by type → four parallel AI Function tasks (`ai_extract`). The routing step is one triggered Spark Declarative Pipeline. It maintains four persistent streaming tables; Databricks compares each complete class snapshot by key and applies inserts, updates, and deletions.

Read `../knowledge/lakeflow-integration.md` for source identity, failures, and task dependencies, and `databricks-pipelines` for the API. This is routing code, not an implementation of the AI functions.

## Adapt the inputs

- Replace the two source table names with the resolved AI function task outputs. Do not put unresolved `{{tasks...}}` tokens in Python code. Configure the pipeline's destination catalog and schema before publishing its outputs.
- Replace the four example labels and target names with the approved classes. Labels must match Classification exactly; use single-label classification for mutually exclusive routes.
- The example assumes complete current outputs with one non-null `id` per document and matching parsed/classified versions. Verify those contracts before using `id` as the join and CDC key. If `id` does not identify one source version, add the version columns to the join condition, each snapshot's `select`, and `keys`.
- A document missing from a class snapshot is deleted from that route, and its extraction result is removed. The example therefore fails the update when any parsed document lacks a successful parse or label, instead of dropping it. Preserve errors, missing labels, and unmatched versions in the workflow's technical-failure or business-review path, and rerun routing after they are resolved. Never substitute an empty snapshot after an upstream failure.
- If either source table was written before the `response`/`error` columns, reprocess it first. Rows not yet reprocessed hold their payload only in `result`, so this query reads them as null and fails the update.

## Pipeline source

```python
from pyspark import pipelines as dp
from pyspark.sql import functions as F


@dp.temporary_view()
@dp.expect_or_fail("successfully_parsed", "content IS NOT NULL")
@dp.expect_or_fail("successfully_classified", "label IS NOT NULL")
def classified_documents():
    return spark.sql("""
        SELECT
            parsed.id,
            to_json(parsed.response) AS content,
            classified.response:response[0].value::STRING AS label
        FROM catalog.schema.parsed_documents AS parsed
        LEFT JOIN catalog.schema.classified_documents AS classified
            ON parsed.id = classified.id
    """)


def define_route(label, table_name):
    snapshot_name = f"{table_name}_snapshot"

    @dp.temporary_view(name=snapshot_name)
    def snapshot():
        return (
            spark.read.table("classified_documents")
            .filter(F.col("label") == F.lit(label))
            .select("id", "content")
        )

    dp.create_streaming_table(
        name=table_name,
        table_properties={"delta.enableChangeDataFeed": "true"},
    )

    dp.create_auto_cdc_from_snapshot_flow(
        target=table_name,
        source=snapshot_name,
        keys=["id"],
        stored_as_scd_type=1,
    )


for label, table_name in [
    ("class_a", "class_a_documents"),
    ("class_b", "class_b_documents"),
    ("class_c", "class_c_documents"),
    ("class_d", "class_d_documents"),
]:
    define_route(label, table_name)
```

The helper binds each label separately so the four deferred view definitions retain their own filters. `content` is the parsed result serialized as JSON text. Keeping only `id` and `content` in each snapshot means changes to classification confidence or rationales do not trigger extraction when content and class membership stay the same.

These are complete batch snapshot reads feeding managed streaming targets. Databricks may scan all current rows to discover changes; this pattern does not promise continuous event ingestion or work proportional only to the changes. Do not filter snapshots to the latest batch, add a `LIMIT`, or include a per-run timestamp.

## Connect the Job

The routing `pipeline_task` depends on Document Parsing and Classification. Use a triggered update and keep `full_refresh` false or omitted. Keep the same pipeline and table names across Job runs; do not recreate or overwrite the tables each run.

Each AI Function task (`ai_extract`) depends on the routing task and reads its published table. For the first class, configure the AI function task's input as:

```yaml
delta_table:
  table_name: catalog.schema.class_a_documents
  input_column: content
  merge_key_columns: [id]
```

Use the pipeline's actual destination catalog/schema and repeat for the other three classes. The AI function task reference owns the rest of the task configuration. The routing outputs expose CDF and stable keys, allowing the AI Function task (`ai_extract`) to process changes and delete results for removed inputs.

## Verify synchronization

| Input change | Routing result | Expected extraction behavior |
| --- | --- | --- |
| No change | No row changes | No repeated AI calls |
| New document in class A | Insert into A | Extract in A |
| Changed parsed content, still A | Update A | Re-extract in A |
| A changes to B | Delete from A; insert into B | Remove A's result; extract in B |
| Document deleted | Remove its routed row | Remove its extraction result |
| Class becomes empty | Empty complete snapshot deletes its prior members | Remove their extraction results |

Validate these cases through successful Job runs, checking route CDF and AI Function task (`ai_extract`) outputs. A pipeline dry run or this example alone does not prove deployed synchronization behavior.
