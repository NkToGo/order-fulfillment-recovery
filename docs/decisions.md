# Review and reopen a dispatch decision

Use a named decision to answer a later question such as “Why did invoice
536412 wait when six sets were available?” The record keeps the allocation
that the coordinator reviewed, even if the input file is replaced.

## Review the recommendation

Add `--save` and a unique name to a [planning command](planner.md).

```sh
python -m recovery cases/string-lights/orders.csv --available 6 --promise 536398 --save morning
```

The comparisons appear first. Only the final **Recommendation for approval**
can be saved. Check the stock, promises, invoice times and quantities. In
this example, invoice 536398 takes four sets and invoices 536488 and
536557 take one each. No sets remain for the two waiting orders.

Type `APPROVE` exactly and press Enter to record the decision. Any other
answer cancels. If stock cannot cover all promises, the planner reports
the shortage and never prompts for approval. Ordinary planning without
`--save` leaves the database untouched.

## Reopen the original choices

```sh
python -m recovery --list
python -m recovery --open morning
```

The list shows the approval time in UTC, product code and name, newest
first. Names are case-sensitive. Use a new name for a revised plan.
Reusing a name leaves the original record intact.

Opening a record reads the saved ship and wait choices. It uses the
stored quantities to show the shortfall for each waiting invoice.
It needs neither the CSV nor another run of the optimizer. The record
is historical. When conditions change, run the planner again with
updated stock and promises.

## Local storage

Commands use `local/decisions.sqlite3` relative to the working directory.
Run them from the same directory or pass `--database /path/to/decisions.sqlite3`
on each command. The first approval creates the database and any missing
parent directories. Listing and opening use read-only access. Each save
writes the decision and all its orders in one SQLite transaction.

The database contains decision names, UTC timestamps, product and invoice
identifiers, local invoice times, quantities, stock balances, promises and
allocation choices. The planner discards extra CSV columns and does not
store the source file path. Keep operational databases outside version
control, restrict file access and omit personal details from names and IDs.

Approval records a local simulation. It does not authenticate a reviewer,
check live availability, reserve stock or contact customers.

| Exit status | Outcome |
| ---: | --- |
| 0 | The requested command succeeded. |
| 1 | Commitments conflict. No decision was saved. |
| 2 | Invalid input, a duplicate or missing name, or a storage error. |
| 3 | Approval was cancelled or input ended at the prompt. |
