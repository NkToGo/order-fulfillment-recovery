# Check a delivery before dispatch

The [five-order example](../cases/string-lights/README.md) assumes six
sets are ready. What can the coordinator promise while the truck is still
on its way? This variation starts with two sets on hand and a simulated
confirmation of four more.

```sh
python -m recovery.investigate cases/string-lights/orders.csv --update cases/string-lights/supplier.txt --on-hand 2 --dispatch 2010-12-01 --promise 536398
```

The report shows the promised invoice, its shortfall against current
stock and the source of the expected quantity and date.

```text
Sets promised: 4 | shortfall before delivery: 2
Supplier update, line 1 | We confirm delivery of 4 sets of 22468 before dispatch on 2010-12-01.
Planning stock: 2 on hand + 4 expected by dispatch = 6
Conditional plan. Verify receipt before relying on these shipments.
```

If all four arrive in time, invoices 536398, 536488 and 536557 fit.
Invoices 536412 and 536523 wait. Verify the actual receipt and run
the [planner](planner.md) with the counted stock before approving a
decision. The investigation cannot save, approve or reserve anything.

## Check another update

Use the [orders CSV format](planner.md#prepare-a-csv). Supply the dispatch
date in warehouse local time, repeat `--promise` for each committed
invoice and count only sets already available for these orders in
`--on-hand`. Exclude the delivery under investigation to avoid counting it
twice. For stock that already includes the receipt, use the planner directly.

Supply a local UTF-8 text file with one nonempty confirmation line in
the form shown above. Replace the quantity with a positive whole number,
the product with the exact stock code and the date with `YYYY-MM-DD`.
Use a single product code without spaces. Keep operational messages
outside version control.

| Supplier evidence | Treatment |
| --- | --- |
| Confirmed before dispatch on the chosen day | Add the expected sets only to a conditional plan. |
| Delivery on a later day | Use stock on hand alone. |
| Earlier delivery | Ask whether the quantity is already in stock. |
| Different product, multiple statements, uncertain date or unsupported wording | Request review and withhold the plan. |
| Promises still exceed planning stock | Report the missing sets and withhold the plan. |

Add `--json` for a structured report. Exit status 0 returns a plan
(`conditional` or `on_hand_only`), 1 requests review and 2 indicates
invalid inputs. A review result has no shipment selection. For unsupported
text, the report points to the relevant nonempty lines without reproducing
the message.

## Read-only tools

The [investigation interface](../recovery/investigation.py) operates on
one snapshot supplied by the host. Pass a tool name and an argument
dictionary to `Investigation.call`. The first three tools take `{}`.

| Tool | Result |
| --- | --- |
| `inspect_update` | Text of the supplied update with one-based line numbers, including blank lines. |
| `check_stock` | Product code, dispatch day, current stock and total demand. |
| `check_commitments` | Promised invoices, quantities and shortfall before delivery. |
| `request_plan` | A checked shipment proposal or a request for human review. |

For the example, the request is
`case.call("request_plan", {"line": 1, "sets": 4, "delivery_date": "2010-12-01"})`.
The tool checks all three values against the original confirmation and
verifies its product before calling the planner. The caller cannot supply
an alternate path, increase stock or remove a promise through a tool call.
The host should supply only messages appropriate for the reader because
`inspect_update` exposes the full text.

## Optional local agent

**Experimental.** The model skipped a required check in every case of
the [first recorded comparison](../evaluation/results.md). Use the default
rule for the supported confirmation format.

The default command runs the deterministic rule offline. To use the
agent, start a trusted local llama-server with a compatible instruction
model and JSON schema support. For example, with the model file on disk,
run this in a separate terminal.

```sh
llama-server -m /path/to/model.gguf --alias recovery-local --host 127.0.0.1 --port 18769 --offline --no-ui --no-agent --no-slots --no-mmproj -c 8192 -np 1
```

Add `--local-agent 18769` to the investigation command. Use `--json` to
see the proposed actions alongside the checked report. This opt-in mode
sends the supplier text, stock information and promised invoice details
to the server on this computer. Use only inputs suitable for that server
and its logs. Stop the example server with Ctrl+C when finished.

The model chooses which source to inspect next and whether to request
a plan or ask for human review. The host requires all three reads,
checks the cited quantity and date against the same confirmation format
as the rule, and calculates the shipment list. A failed call ends the
investigation with a review result. The agent has no approval or write
action. See the [comparison protocol](../evaluation/protocol.md) for
the cases, limits and scoring criteria.
