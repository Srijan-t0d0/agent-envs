# CaseOps

A small helpdesk in one SQLite file: customers, orders, tickets, refunds and an audit log.

<img alt="A CaseOps run in the dashboard: the model finds the ticket, reads the policy and sets the priority" src="../../docs/media/caseops-run.png" width="100%">

*A model triages a ticket in five steps for $0.0008.*

An agent uses six MCP tools. The rules are enforced in code, so an invalid action, such as
refunding more than the customer paid, fails with an error that says why. The audit log
records every change, so a grader also catches one that was made and then undone.

Read the files in `src/caseops/` in this order:

1. `schema.sql`: the tables
2. `policy.py`: the support policy that the agent can read
3. `domain.py`: the actions and their rules
4. `mcp_server.py`: the tools that the agent calls
5. `grading.py`: how the final state is compared with the expected one

Its tasks are [`triage-damaged-box`](../../tasks/triage-damaged-box) and
[`refund-over-limit`](../../tasks/refund-over-limit).

```sh
uv run pytest -q packages/caseops/tests
```
