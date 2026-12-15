# Database plugin: typed Lakebase access (beta)

**Never register `database()` and `lakebase()` together. Never combine `--features database` and `--features lakebase` (including `--features database,lakebase`).** Both claim the `postgres` resource, bind `LAKEBASE_ENDPOINT` and open a connection pool. Pick one:

| Need | Plugin |
| --- | --- |
| Typed OLTP reads/writes, migrations and authorized browser operations | `database()` |
| Existing app built on a raw pool or custom ORM | [Lakebase plugin](lakebase.md) |
| Read Unity Catalog data on a SQL warehouse | [Analytics](sql-queries.md); can coexist with either OLTP plugin |

Check `databricks apps manifest` before scaffolding. While `database` is beta, the stock template hides it, so `--features database` will not work unless the manifest lists it. To wire it manually, start with a server scaffold **without** `lakebase()`, attach a Lakebase `postgres` resource with `CAN_CONNECT_AND_CREATE`, and add the schema, plugin and environment entries below. For the API matching the installed package, run `npx appkit docs ./docs/plugins/database.md`.

## Declare the tables, then migrate

```ts
// config/database/schema.ts
import { defineSchema, fk, id, text } from '@databricks/appkit/beta';

export const schema = defineSchema(({ table }) => {
  const notes = table('notes', { id: id(), author: text().notNull(), body: text().notNull() });
  const events = table('events', { id: id(), note_id: fk(() => notes.id).notNull(), action: text().notNull() });
  return { notes, events };
});
```

The default Postgres schema is `app`, which the app service principal (SP) creates and owns. Use a distinct schema per app: apps must not share a migration journal. For existing tables in `public`, pass `{ schemaName: 'public' }` as the second argument and check ownership and privileges; the SP normally lacks `CREATE` there. Do not initialize tables in `onPluginsReady`. Follow the [DB commands workflow](database-workflow.md) to generate, review and commit migrations.

Builders include `id`, `bigid`, `text`, `varchar(length)`, `integer`, `bigint`, `boolean`, `timestamp({ withTimezone: true })`, `uuid`, `jsonb`, `enumColumn(name, values)` and `fk(() => table.column)`. Add `.notNull()`, `.unique()`, `.primaryKey()` or `.default(value)` as needed. Timestamps support `.defaultNow()`, UUIDs `.defaultRandom()` and foreign keys `.onDelete()` / `.onUpdate()` actions such as `'cascade'` or `'restrict'`. `.private()` omits a column from default entity reads; it does **not** sanitize operation outputs.

## Register the plugin and query from the server

```ts
// server/server.ts
import { createApp, server } from '@databricks/appkit';
import { database } from '@databricks/appkit/beta';

const appkit = await createApp({ plugins: [server(), database()] });
const notes = await appkit.database.notes.order({ id: 'desc' }).limit(20).toArray();
```

`database()` discovers the schema and generated routes. Pass `schema` to override discovery, `routes: false` for server-only access, or `routes` with an explicit registry. Set `pool: { max, idleTimeoutMillis, connectionTimeoutMillis }` to budget connections across replicas; the default maximum of 105 is the entire 0.5 CU budget.

`appkit.database.<entity>` supports `.where(filter)`, `.select([...])`, `.order({...})`, `.include({...})`, `.limit(n)` and `.offset(n)`. Finish with `.toArray()`, `.first()`, `.count()` or, for keyed tables, `.find(id)`. Write with `.create(values)`, `.update(id, values)`, `.upsert(values, { onConflict })` or `.delete(id)`. Do not chain `.create()` or `.upsert()` after `.where()`.

## Browser operations and transactions

The SP runs **every** query. PostgreSQL sees one role; RLS does not separate app users. Expose named operations with an explicit `authorize` function or `definePolicy({ resource?, allow })`, not unauthenticated Express CRUD. Use the verified `actor.id` (and optional `actor.email`), never a forwarded header or a user ID supplied by the client. For reads scope results to the authorized rows too.

```ts
// server/database/routes/notes.ts
import { defineOperation } from '@databricks/appkit/beta';
import { z } from 'zod';

export const createNote = defineOperation({
  name: 'notes.create', method: 'POST',
  input: z.object({ body: z.string().min(1) }),
  output: z.object({ id: z.number() }),
  authorize: ({ actor }) => Boolean(actor.id), // Any signed-in user can create their own note.
  execute: ({ actor, db, input }) => db.transaction(async (tx) => {
    const note = await tx.notes.create({ author: actor.id, body: input.body });
    await tx.events.create({ note_id: note.id, action: 'created' });
    return { id: note.id };
  }),
});
```

`db` here is the same typed client as `appkit.database`. `appkit.database.transaction(async (tx) => ...)` rolls back on throw. Await every call; `update()` returning `null` or `delete()` returning `false` is **not** a throw. Check those results when both writes must succeed. The callback has 30 seconds and 100 write/`tx.sql` calls (entity reads don't count). Keep external requests outside it. A resource policy reads a snapshot, not a row lock; enforce race-sensitive conditions in the write itself.

The plugin serves `/api/database/operations/<name>`. Use exact JSON wire types, not `z.date()`, tuples, `z.json()`, coercions or transforms. List the public fields in `output`; avoid catch-all or passthrough schemas. Omit `input` for parameterless operations. Omit `output` and return nothing for HTTP 204. Return literal discriminators `as const` when needed. Keep route modules free of import-time side effects (no timers or connections).

`npx appkit generate-types` imports the route modules. Commit `shared/appkit-types/database.d.ts`, `shared/appkit-types/database-operations.d.ts` and `server/database/routes.gen.ts`. The dev server watches for changes; `appkit db migrate` also regenerates types. The production build uses `NODE_ENV=production appkit generate-types --wait` and rejects operations missing `authorize`.

In React, import `useDatabaseQuery`, `skipToken` and `useDatabaseMutation` from `@databricks/appkit-ui/react/beta`. `useDatabaseQuery(name, input)` is for GET; pass `skipToken` until inputs are ready. It supports `refetch()` and refreshes after mutations. `useDatabaseMutation('notes.create').mutate({ body })` resolves `{ data, error }`; disable submit while `isLoading`. For imperative calls import `databaseApi` from `@databricks/appkit-ui/js/beta` and call `databaseApi.execute('notes.create', { body })`. Handle `error.code` (e.g. `FORBIDDEN`, `VALIDATION_FAILED`, `CONFLICT`); do not blindly retry writes after `OUTCOME_UNKNOWN` or `SESSION_CHANGED`.

## SQL and deployment configuration

Use the parameterized tag for aggregates or queries the entity API can't express:

```ts
const rows = await appkit.database.sql`SELECT count(*) FROM app.notes WHERE author = ${author}`;
```

Use `tx.sql` inside a transaction. Qualify tables (`app.notes`): tags use the connection search path, unlike entity reads. Interpolations bind **values**, not identifiers. Choose identifiers from fixed server-side alternatives; never construct SQL from request strings. **There is no `appkit.database.getPool()` or raw `pg.Pool` escape hatch.**

```yaml
# app.yaml
env:
  - name: LAKEBASE_ENDPOINT
    valueFrom: postgres
  - name: APPKIT_DB_MIGRATE_ON_START
    value: 'true'
```

The attached resource supplies `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` and `PGSSLMODE`. Never commit credentials. Startup applies **committed migrations**, not application-authored DDL.
