# Frontend Guidelines

**For full component API**: run `npx @databricks/appkit docs` and navigate to the component you need.

## Common Anti-Patterns

These mistakes appear frequently — check the official docs for actual prop names:

| Mistake | Why it's wrong | What to do |
|---------|---------------|------------|
| `xAxisKey`, `dataKey` on charts | Recharts naming, not AppKit | Use `xKey`, `yKey` (auto-detected from schema if omitted) |
| `yAxisKeys`, `yKeys` on charts | Recharts naming | Use `yKey` (string or string[]) |
| `config` on charts | Not a valid prop name | Use `options` for ECharts overrides |
| `<XAxis>`, `<YAxis>` children | AppKit charts are ECharts-based, NOT Recharts wrappers — configure via props only |  |
| Double-fetching with `useAnalyticsQuery` + chart component | Components handle their own fetching | Just pass `queryKey` to the component |

**Always verify props against docs before using a component.**

## Chart Data Modes

Charts and `DataTable` support two modes:

- **Query mode**: pass `queryKey`, plus `parameters` when the query takes any. The component fetches the data itself.
- **Data mode**: pass static data via `data` prop (JSON array or Arrow Table) — no `queryKey`/`parameters` needed.

```tsx
// Query mode (recommended for Databricks SQL)
<BarChart queryKey="sales_by_region" />

// Data mode (static/pre-fetched data)
<BarChart data={myData} xKey="category" yKey="count" />
```

## Chart Props Quick Reference

All charts accept these core props (verify full list via `npx @databricks/appkit docs`):

```tsx
import { sql } from "@databricks/appkit-ui/js";

<BarChart
  queryKey="sales_by_region_for_year" // SQL query filename without .sql
  parameters={{ year: sql.number(2025) }} // optional; each key is a :name in the SQL
  xKey="region"                // X axis field (auto-detected from schema if omitted)
  yKey="revenue"               // Y axis field(s) — string or string[] (auto-detected if omitted)
  format="auto"                // "json_array" | "arrow_stream" | "auto" (default: "auto")
  transformer={(d) => d}       // transform raw data before rendering
  colors={['#40d1f5']}         // custom colors (overrides colorPalette)
  colorPalette="categorical"   // "categorical" | "sequential" | "diverging"
  title="Sales by Region"      // chart title
  showLegend                   // show legend
  options={{}}                 // additional ECharts options to merge
  height={400}                 // default: 300
  orientation="vertical"       // "vertical" | "horizontal" (BarChart/LineChart/AreaChart)
  stacked                      // stack bars/areas (BarChart/AreaChart)
/>

<LineChart queryKey="monthly_trend" xKey="month" yKey={["revenue", "expenses"]}
  smooth showSymbol={false} />
```

Charts are **ECharts-based** — configure via props, not Recharts-style children. Components handle data fetching, loading, and error states internally.

```typescript
// ❌ Don't double-fetch
const { data } = useAnalyticsQuery('sales_data', {});
return <BarChart queryKey="sales_data" />;  // fetches again!
```

## DataTable

DataTable fetches the data (query mode) or takes rows you already have (data mode), and handles loading, error and empty states. Without `columns` it shows every key of the first row, with formats inferred from the values.

**For full props**: `npx @databricks/appkit docs "DataTable"`.

```tsx
// Query mode
<DataTable queryKey="my_query" />

// Data mode — Lakebase rows, a result already fetched with useAnalyticsQuery, or stub rows
<DataTable data={rows} loading={loading} error={error} />

// Columns (DataTableColumn[]) — order, label, format, alignment and custom cells
<DataTable
  queryKey="products"
  columns={[
    { key: "name", label: "Product" },
    { key: "price", format: (v) => `$${Number(v).toFixed(2)}`, align: "right" },
    { key: "created_at", format: "date" },
    { key: "id", label: "", cell: (v) => <a href={`/product?id=${encodeURIComponent(String(v))}`}>Open</a> },
  ]}
/>

// With filtering and pagination
<DataTable
  queryKey="my_query"
  filterColumn="name"
  filterPlaceholder="Filter by name..."
  pageSize={10}
  pageSizeOptions={[10, 25, 50]}
/>

// With row selection
<DataTable
  queryKey="my_query"
  enableRowSelection
  onRowSelectionChange={(selection) => console.log(selection)}
/>
```

`format` takes `"number"`, `"text"`, `"boolean"`, `"date"`, `"timestamp"`, `"json"`, or a function returning the cell text. Per-column formats and cells go in `columns`; `transform` reshapes the rows before the table is built:

```typescript
<DataTable
  queryKey="products"
  transform={(data) => data.map((row) => ({ ...row, total: Number(row.price) * Number(row.quantity) }))}
/>
```

## Available Components (Quick Reference)

**For full prop details**: `npx @databricks/appkit docs "appkit-ui API reference"`.

Charts and `DataTable` support query mode (`queryKey`, optional `parameters`) and data mode (static `data` prop). Common props across all charts: `format`, `transformer`, `colors`, `colorPalette`, `title`, `showLegend`, `height`, `options`, `ariaLabel`, `testId`.

### Data Components (`@databricks/appkit-ui/react`)

| Component | Extra Props | Use For |
|-----------|-------------|---------|
| `BarChart` | `xKey`, `yKey`, `orientation`, `stacked` | Categorical comparisons |
| `LineChart` | `xKey`, `yKey`, `smooth`, `showSymbol`, `orientation` | Time series, trends |
| `AreaChart` | `xKey`, `yKey`, `smooth`, `showSymbol`, `stacked`, `orientation` | Cumulative/stacked trends |
| `PieChart` | `xKey`, `yKey`, `innerRadius`, `showLabels`, `labelPosition` | Part-of-whole |
| `DonutChart` | `xKey`, `yKey`, `innerRadius`, `showLabels`, `labelPosition` | Donut (pie with inner radius) |
| `ScatterChart` | `xKey`, `yKey`, `symbolSize` | Correlation, distribution |
| `HeatmapChart` | `xKey`, `yKey`, `yAxisKey`, `min`, `max`, `showLabels` | Matrix-style data |
| `RadarChart` | `xKey`, `yKey`, `showArea` | Multi-dimensional comparison |
| `DataTable` | `data`, `columns`, `filterColumn`, `filterPlaceholder`, `transform`, `pageSize`, `enableRowSelection`, `children` | Tabular data display |

### UI Components (`@databricks/appkit-ui/react`)

| Component | Common Props |
|-----------|-------------|
| `Card`, `CardHeader`, `CardTitle`, `CardContent` | Standard container |
| `Badge` | `variant`: "default" \| "secondary" \| "destructive" \| "outline" |
| `Button` | `variant`, `size`, `onClick` |
| `Input` | `placeholder`, `value`, `onChange` |
| `Select`, `SelectTrigger`, `SelectContent`, `SelectItem` | Dropdown; `SelectItem` value cannot be "" |
| `Skeleton` | `className` — use for loading states |
| `Separator` | Visual divider |
| `Tabs`, `TabsList`, `TabsTrigger`, `TabsContent` | Tabbed interface |

## Layout Structure

```tsx
<div className="container mx-auto p-4">
  <h1 className="text-2xl font-bold mb-4">Page Title</h1>
  <form className="space-y-4 mb-8">{/* form inputs */}</form>
  <div className="grid gap-4">{/* list items */}</div>
</div>
```

## Component Organization

- Shared UI components: `@databricks/appkit-ui/react`
- Feature components: `client/src/components/FeatureName.tsx`
- Split components when logic exceeds ~100 lines or component is reused

## Gotchas

- `SelectItem` cannot have `value=""`. Use sentinel value like `"all"` for "show all" options.
- Use `<Skeleton>` components instead of plain "Loading..." text
- Handle nullable fields: `value={field || ''}` for inputs
- For maps with React 19, install `react-leaflet@^5.0.0`, `leaflet`, and `@types/leaflet` with the project's package manager.

Databricks brand colors: `['#40d1f5', '#4462c9', '#EB1600', '#0B2026', '#4A4A4A', '#353a4a']`
