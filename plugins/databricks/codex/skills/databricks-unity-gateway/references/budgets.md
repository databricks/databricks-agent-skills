# Budgets and Spend Alerts

Spend budgets on Unity Gateway usage are account budget configurations created through the
account Budgets API. This is an account-admin operation; read
[Account access](account-access.md) before creating one.

Do not use a serverless budget policy (`databricks account budget-policy`) for this. Budget
policies tag serverless usage for attribution; they do not alert on Unity Gateway spend.

## Shape

- `resource_type: BUDGET_RESOURCE_TYPE_UNITY_AI_GATEWAY` scopes the budget to Unity Gateway
  spend. `BUDGET_RESOURCE_TYPE_ALL_RESOURCES` tracks all spend.
- `filter` narrows usage. Scope a product with a `databricks-product` tag (for example
  `genie`) and a workspace with `workspace_id`. Tags are case-sensitive.
- `alert_configurations` defines what happens when spend reaches a threshold. An
  `EMAIL_NOTIFICATION` action notifies; it does not cap or block usage. A threshold can
  also block usage (see [Blocked requests](#blocked-requests)).

## Blocked requests

A request that a budget's block threshold denies returns 403 `PERMISSION_DENIED`, usually
with `Budget "<name>" (<id>) has reached its limit of $<amount>. To continue, contact an
admin to increase the budget or use a different budget.`

- Access resumes when the threshold's period resets (a per-user daily threshold at 00:00
  UTC, a monthly threshold on the first day of the month), or when an account admin, a
  workspace admin for a budget scoped to their workspaces, or a Budget Manager on the
  budget raises the threshold or gives the caller a higher per-user override.
- Blocking is approximate: it uses a near-real-time spend estimate, so a caller can be
  blocked a little before or after the threshold.
- Budgets cover spend that flows through Unity Gateway: pay-per-token usage, AI
  Functions, Genie, and external models through model provider services when the budget
  includes them. They don't cover provisioned throughput or traffic sent directly to a
  Model Serving endpoint. Check that a workload is in this scope before you say a budget
  caps it.

## Create a monthly email alert

```json
{
  "budget": {
    "display_name": "genie-monthly-100",
    "resource_type": "BUDGET_RESOURCE_TYPE_UNITY_AI_GATEWAY",
    "filter": {
      "workspace_id": {"operator": "IN", "values": [<WORKSPACE_ID>]},
      "tags": [
        {"key": "databricks-product", "value": {"operator": "IN", "values": ["genie"]}}
      ]
    },
    "alert_configurations": [
      {
        "time_period": "MONTH",
        "trigger_type": "CUMULATIVE_SPENDING_EXCEEDED",
        "quantity_type": "LIST_PRICE_DOLLARS_USD",
        "quantity_threshold": "100",
        "action_configurations": [
          {"action_type": "EMAIL_NOTIFICATION", "target": "<EMAIL>"}
        ]
      }
    ]
  }
}
```

```bash
databricks account budgets create --json @budget.json --profile <ACCOUNT_PROFILE>
```

The REST equivalent is `POST <account-console-host>/api/2.1/accounts/<ACCOUNT_ID>/budgets`
with the same body.
