# Install the offline planner

**To explore the five orders in a browser**, open
[walkthrough.html](../walkthrough.html) from the source or installed folder.
The single file works offline with JavaScript enabled. It covers a stock
shortage, an expected delivery, a partial arrival and conflicting updates.
Use **Case notes** to see how the examples and recorded results differ.

## Command line requirements

Use Python 3.10 or later with SQLite support. The planner, the examples
and the checks below use the standard library. No package download,
account or model is needed. Use `python3` if that is your Python command.
If you already have `dispatch.zip`, [start with the ZIP](installation.md#transfer-by-zip).

## Install from source

From the top of the downloaded project, install into a **new folder**
next to it. Move up one level to run the example.

```sh
python install.py ../dispatch
cd ..
python dispatch/run.py demo
```

The [five historical invoices](../cases/string-lights/README.md) need
ten sets. With six sets and a simulated promise to the first customer,
the planner selects **536398, 536488 and 536557**. Oldest first fills two
orders. The four-order alternative breaks the promise. The demo saves
nothing.

## Transfer by ZIP

**On the receiving computer**, extract `dispatch.zip` into an empty working
folder. Open a terminal there, one level above `dispatch`, and run
`python dispatch/run.py demo`. The ZIP contains the same files as a direct
install, including this guide in `dispatch/docs/installation.md`.

**To prepare a ZIP**, run this command at the top of a clean source
checkout. Transfer only `dispatch.zip`.

```sh
python install.py --zip dist/dispatch.zip
```

Both methods use a fixed list of files. The installer checks the example
data and saved results against their published fingerprints before writing.
If a file differs, use a fresh copy of the source. Keep your inputs separate.

## Check receipts at dispatch

From the folder containing `dispatch`, try the simulated partial delivery.

```sh
python dispatch/run.py investigate dispatch/cases/string-lights/orders.csv --update dispatch/cases/string-lights/supplier.txt --on-hand 2 --dispatch 2010-12-01 --promise 536398 --receipts dispatch/cases/string-lights/receipts.csv --cutoff 15:00
```

Two sets arrived before the cutoff. With two more already on hand, only
invoice 536398 fits. Change `15:00` to `15:20` to include the second receipt
and recover the three-order plan. The investigation only reads the inputs.

## Save and reopen a practice decision

Use a new practice database. Review the six-set plan and type `APPROVE`
when prompted. Pressing Enter cancels. Reopen it from the same working
folder, even after restarting the terminal.

```sh
python dispatch/run.py plan dispatch/cases/string-lights/orders.csv --available 6 --promise 536398 --save morning --database practice.sqlite3
python dispatch/run.py plan --open morning --database practice.sqlite3
```

To try [your own CSV](planner.md#prepare-a-csv), put `orders.csv` in the
working folder. Adjust the count and promised invoice to match your data.

```sh
python dispatch/run.py plan orders.csv --available 5 --promise A
```

For the [stock and reservation exercises](decisions.md) and
[delivery checks](investigation.md), use these substitutions from the
same working folder. All other arguments stay the same.

| Source guide | Portable installation |
| --- | --- |
| `python -m recovery` | `python dispatch/run.py plan` |
| `python -m recovery.investigate` | `python dispatch/run.py investigate` |
| `cases/string-lights/` | `dispatch/cases/string-lights/` |

## Verify the recorded results

```sh
python dispatch/run.py verify
```

This checks the data fingerprints and all 32 order selections, then replays
the [nine recorded agent attempts](../evaluation/results.md) and scores
the [18 saved dispatch reports](../evaluation/holdout/results.md). Expect
8/9 matches for the rule, 0/9 for the recorded agent and 16/18 for the
dispatch reports. The two mismatches, `direct-assurance` and
`dispatch-notice`, are part of the published results. This command makes
no model requests and runs no new dispatch trial.

## Keep decisions when updating

The launcher resolves relative inputs and databases from the terminal's
working folder. Without `--database`, it uses `local/decisions.sqlite3`
there. The launcher rejects database paths inside the application.
Use one database per warehouse and dispatch day. Keep practice data
separate from operational records.

Close active sessions and back up your databases before updating. Install
into a new folder, then use its `run.py` from the same working folder.
Use `plan --list` and `plan --open NAME` with the original database to
check earlier decisions before making new writes. See
[local storage](decisions.md#local-storage) for schema upgrades.
To uninstall, remove only the application folder. Keep your own inputs,
databases and backups.
