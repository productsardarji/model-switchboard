# MCP server design: Model Switchboard (proposed)

**Status: proposed.** This is a design, not running code. The tool list is in [`tools.json`](tools.json).

The MCP server lets other AI agents send supplier emails to the switchboard and read what it did: a buyer's email assistant, the planning system's own agent, and our internal finance and model-ops agents. Each caller runs its own model. Our server never runs their model and never sees their prompts; it only answers tool calls.

## Who calls it, and what they can do

| Caller | Who they are | Tools they get | Scopes on the token |
|---|---|---|---|
| A buyer's email assistant | Software acting for the manufacturer's buying team | `read_supplier_email`, `get_review_queue`, `explain_run` | `eta:submit`, `eta:read`, `runs:read` |
| A planner | A signed-in person with the `planner` role | the above, plus `approve_eta_change` | adds `eta:approve` |
| Our finance agent | Internal | `get_routing_report` | `metering:read` |
| Our model-ops agent | Internal | `propose_model_swap`, `explain_run` | `routing:evaluate`, `runs:read` |

- **Who is calling** comes from the identity provider (OIDC). A person signs in; an agent gets its own client identity.
- **What they may do** comes from the token's OAuth scopes. `eta:approve` is only issued to a person with the planner role, never to an agent's client, so no agent can approve a date the switchboard sent to a person.
- `propose_model_swap` returns a verdict only. Changing which model serves a lane is a config change a person makes after reading the verdict.

## How a call travels

```mermaid
flowchart LR
  subgraph Callers["Callers (each uses its own model)"]
    A1["Buyer's email assistant"]
    A2["Planning system agent"]
    A3["Our finance / model-ops agents"]
  end
  IDP["Identity provider: OIDC sign-in, OAuth scopes"] -.->|"issues tokens"| A1 & A2 & A3
  A1 & A2 & A3 -->|"token"| GW["API gateway: checks token, rate limits, logs"]
  GW --> MCP["MCP server: Switchboard tools"]
  MCP --> SB["Switchboard service: guards, rules reader, router"]
  SB -->|"small / mid / large"| LLM["Model provider"]
  SB --> CK["Checks: open PO book, grounding"]
  CK --> PO[("Open PO lines (read only)")]
  SB --> RS[("Run store: every step")]
  SB -->|"auto-updates and approved drafts"| PL["Planning system: ETA field"]
  SB -->|"run.completed events"| MT["Metering"]
  MT --> US[("Usage store")]
  US --> RP["Routing report and margin SQL (same as this repo)"]
```

The switchboard only reads the PO book. The one thing it writes outside its own run store is the ETA field in the planning system, and only for answers that passed every check.

## The event every run emits

```json
{
  "event": "switchboard.run.completed",
  "run_id": "r_8812",
  "supplier_id": "S04",
  "lane": "medium",
  "difficulty": 3,
  "path": ["mid"],
  "decision": "auto",
  "checks": {"open_po": true, "right_supplier": true, "grounded": true},
  "model_calls": 1,
  "input_tokens": 910,
  "output_tokens": 95,
  "model_cost_usd": 0.0041,
  "latency_ms": 1520
}
```

Billing counts emails, not tokens: one email is one billable unit whatever the path. Tokens and model cost go to the margin report, so we see when a customer's mix makes their emails dearer to serve than their plan assumes.

## Safety rules the server enforces (not the caller)

1. An email with instructions to an automated reader, or a vague date, goes to the review queue before any model sees it.
2. No model answer changes an ETA unless the PO is open, belongs to the sender, and every PO, part and date in the answer is found in the email.
3. At most three model calls per email.
4. `dry_run` is the default for a new caller until a planner has reviewed its first 50 runs.
5. Every run is stored with its full path, so `explain_run` can answer "why did this date change?" for any ETA.
