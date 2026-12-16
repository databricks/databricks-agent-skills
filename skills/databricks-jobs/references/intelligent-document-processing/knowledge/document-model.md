# Define documents, source identity, and provenance

## Separate inputs from supporting material

Identify the role of each source before designing the workflow:

- **Business inputs** are the documents to process, such as forms, receipts, claims, invoices, or document packets.
- **Reference material** explains the domain, such as SOPs, dictionaries, taxonomies, templates, or extraction instructions.
- **Evaluation data** contains expected labels or field values used to measure quality.

Do not process reference material or evaluation data as business input unless the user explicitly asks for that. When reference material can change, decide how those changes affect future processing and reprocessing.

## Inspect only what you need

Use available document context first: user descriptions and excerpts, reference material, existing parsed results, and volume content search when available. These may already establish the document classes, fields, boundaries, and business rules. Filenames alone are not content evidence. Volume content search can supply answers and citations without creating a separate parsing asset; it is not available on every agent surface.

Create a sample parsing preview only when no usable document context is available from those sources. Documents being outside a volume does not by itself require a preview if their content is already understood. Start with the smallest useful sample and inspect more only when you find a new structure, a conflict, or a gap in your understanding. When the tools allow it, inspect selected files together instead of running a separate query for every file. Parse each selected file once and reuse the result during discovery.

When a preview is needed, use a bounded `ai_parse_document` SQL query on the sample and show the returned content. For volume files, read bytes with `READ_FILES(..., format => 'binaryFile')`; for other sources, use supported inputs or explain the ingestion prerequisite rather than inventing volume paths. Reuse the query results. This discovery preview is separate from the Document Parsing task that may be needed to process source bytes in the scheduled Job.

Sampling helps you understand the workflow. It does not measure quality. Use evaluation data and expected results to test accuracy separately.

## Decide what counts as one document

A file is not always one business document. One PDF may contain a single document, several unrelated pages, or a packet of related documents.

Define the **processing unit** as the exact content that will be classified or extracted as one document. It may be a complete file, one page, a page range, an attachment, a logical document, or a complete packet.

Use document content, layout, metadata, or an explicit business rule to find boundaries. Do not split documents based only on filenames. After splitting, verify that each downstream row contains only the content for that processing unit. Adding a page number beside the original full-file content does not isolate the page.

## Keep enough source information

Every output and review record should be traceable to its input. Keep:

- the source path;
- a source version that changes when the file changes, such as a modification time or checksum;
- the original file identity;
- the processing-unit identity and its page or attachment boundary;
- the result or error from each affected stage;
- the function or schema version when it changes how the result should be read.

Use keys that are unique for the record they identify. A filename alone is usually unsafe because different directories or uploads can contain the same name.

Track both the file version and the business record:

- A **source-version key** tells us which version of the file was processed. Use a checksum when possible. A path plus modification time can also work when the source provides reliable timestamps. This key determines whether the AI functions need to run again.
- A **business key** tells us which real-world record the output describes. For example, an invoice may need both a vendor ID and an invoice number. Confirm the key with the user or domain rules. Do not assume that one extracted field is unique everywhere.

Do not choose the newest file by sorting paths alphabetically, using ingestion order, or picking an arbitrary duplicate. Compare a checksum, modification time, or another value that actually represents the file version.

## Define what happens when a source changes

Decide how the workflow recognizes new, unchanged, changed, and removed files. Use the same source and processing-unit keys in parsing, classification, extraction, downstream tables, and review records.

Running the same input twice should not create duplicate or conflicting results. `CREATE OR REPLACE TABLE` only describes how a table is written; it does not define idempotency. `CREATE TABLE IF NOT EXISTS` does not prove that an existing table has the expected columns.

When a source changes, choose whether to replace its previous outputs, keep both versions, or preserve a full history. Apply that choice to every downstream result from the source.
