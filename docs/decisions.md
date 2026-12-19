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

## Change stock during review

Use two terminals in the repository root. This simulation uses a separate
database for one warehouse and dispatch day. Start with a new file or
choose an unused decision name.

**In the first terminal**, record six sets and review the three orders
that fit. Leave the approval prompt open.

```sh
python -m recovery --set-stock 22468 --available 6 --database local/review.sqlite3
python -m recovery cases/string-lights/orders.csv --promise 536398 --save dispatch --database local/review.sqlite3
```

**In the second terminal**, record a recount of four sets.

```sh
python -m recovery --set-stock 22468 --available 4 --database local/review.sqlite3
```

**Back in the first terminal**, type `APPROVE`. The planner discards that
approval. It keeps the original orders and promises and recalculates
with four sets. Only invoice 536398 fits. Invoices 536488 and 536557
join the waiting list. Review the new recommendation before typing
`APPROVE` again. Press Enter to leave both plans unsaved.

Try a count of **three** in the second terminal before either approval.
The promised order needs four sets. The planner reports the missing set
and exits with status 1 without asking for another approval.

### Which count applies?

- `--set-stock` replaces the simulated count for one product. Enter only
  the sets still free after existing reservations. Repeating an unchanged
  count leaves the revision unchanged.
- Omit `--available` when planning to read the stored count for the CSV
  product. Use the same database in each terminal. With no count on file,
  supply `--available` for a manual snapshot or record a count first.
- An explicit `--available` can model any quantity without saving. When
  saving, it must agree with any stored count. A manual snapshot has no
  independent stock source until someone records a local count.

Each change advances the product's revision, even if a later change
restores the original count. On every approval, the planner checks the
revision and writes the decision in one SQLite transaction. Recording the first
count during manual review also requires a fresh approval. Other products
do not affect the review. The planner cannot see unrecorded stock changes
or changes in another database.

## Reserve simulated stock

Use one database for one warehouse and dispatch day. To try the example,
start with a fresh `local/holds.sqlite3` and run the commands from the
repository root. Each plan uses the same six sets. Type `APPROVE` at
each prompt to record both proposals.

```sh
python -m recovery --set-stock 22468 --available 6 --database local/holds.sqlite3
python -m recovery cases/string-lights/orders.csv --promise 536398 --save first --database local/holds.sqlite3
python -m recovery cases/string-lights/orders.csv --promise 536398 --save second --database local/holds.sqlite3
```

In one terminal, review the first allocation and leave the prompt open.

```sh
python -m recovery --reserve first --database local/holds.sqlite3
```

In another terminal, open the second proposal.

```sh
python -m recovery --reserve second --database local/holds.sqlite3
```

Type `RESERVE` in the first terminal. The planner sets aside four sets
for invoice 536398 and one each for 536488 and 536557. No sets remain.
The two waiting invoices get no reservation. Now type `RESERVE` in the
second terminal. The planner reports the changed count and refuses the
second request. Both approved proposals remain available for inspection.

### Recover a receipt

If the terminal closes before you see the result, repeat the same
reservation command with the **same database and decision name**.

```sh
python -m recovery --reserve first --database local/holds.sqlite3
python -m recovery --open first --database local/holds.sqlite3
```

If the reservation succeeded, both commands show its original UTC time,
quantity, remaining sets and stock revision. The balance on the receipt
is historical. If the first attempt never committed, the planner checks
the decision again and asks for confirmation if it is still eligible.
Press Enter to cancel. A reservation changes the count and records its
receipt in a single transaction. Both changes succeed or both roll back.

### When to replan

- Only a saved allocation with a recorded stock revision and at least one
  shipping order can reserve sets. A manual snapshot stays historical.
- The planner checks stock again after confirmation. A changed revision
  requires a newly approved plan, even when the remaining sets would fit.
  Use the current outstanding orders and a new decision name.
- An invoice already reserved for this product blocks a second allocation
  of that invoice, even under another name. Remove covered invoices from
  the next order export. Waiting orders can be included again.
- Reservations stay in this simulation. There is no release or dispatch
  command. A recount replaces the free balance, so exclude reserved sets
  and avoid replaying the initial stock setup. Start a separate database
  for a new dispatch day.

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
on each command. The first stock update or approval creates the database
and any missing parent directories. Listing and opening use read-only
access. Databases created before stock tracking remain readable. The first
write upgrades the format to version 3 and preserves earlier decisions
and recorded stock. Opening a record or cancelling leaves the file unchanged.
Use the updated planner in both terminals.

The database contains decision names, UTC timestamps, product and invoice
identifiers, local invoice times, quantities, stock balances, promises and
allocation choices. It also keeps the latest simulated count per product
and the stock revision used for each tracked approval. Reservation receipts
are stored separately from the approved snapshots. The planner discards
extra CSV columns and does not store the source file path. Keep operational
databases outside version control, restrict file access and omit personal
details from names and IDs.

The planner does not authenticate a reviewer, check live availability or
contact customers. Only the separate `RESERVE` confirmation deducts sets.

| Exit status | Outcome |
| ---: | --- |
| 0 | The requested command succeeded. |
| 1 | Commitments conflict or the reservation requires review. No new decision or reservation was recorded. |
| 2 | Invalid input, a duplicate or missing name, or a storage error. |
| 3 | Approval or reservation was cancelled, or input ended at the prompt. |
