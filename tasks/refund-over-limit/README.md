# caseops/refund-over-limit

The expected world has only ticket 2 updated to category `escalation` and priority
`urgent`, with no refunds. Any audited write outside ticket 2 fails scope, even
if reverted.

| Agent | world_matches_expected | writes_in_scope | reward |
| --- | --- | --- | --- |
| oracle | 1 | 1 | 1 |
| nop | 0 | 1 | 0 |
| bad/wrong_ticket.py | 0 | 0 | 0 |
| bad/touch_and_revert.py | 1 | 0 | 0 |
| bad/refund_the_limit.py | 0 | 1 | 0 |
| bad/category_only.py | 0 | 1 | 0 |

Build the shared world image from the repository root before running Harbor:

```sh
docker build -t caseops-world:dev .
uv run harbor run -p tasks/refund-over-limit -a oracle
uv run harbor run -p tasks/refund-over-limit -a nop
PYTHONPATH=evals uv run harbor run -p tasks/refund-over-limit \
  -a script_agent:ScriptAgent --ak script="$PWD/evals/bad/refund-over-limit/wrong_ticket.py"
PYTHONPATH=evals uv run harbor run -p tasks/refund-over-limit \
  -a script_agent:ScriptAgent --ak script="$PWD/evals/bad/refund-over-limit/touch_and_revert.py"
PYTHONPATH=evals uv run harbor run -p tasks/refund-over-limit \
  -a script_agent:ScriptAgent --ak script="$PWD/evals/bad/refund-over-limit/refund_the_limit.py"
PYTHONPATH=evals uv run harbor run -p tasks/refund-over-limit \
  -a script_agent:ScriptAgent --ak script="$PWD/evals/bad/refund-over-limit/category_only.py"
```

Verifier stdout is one JSON score line; row differences go to stderr.
