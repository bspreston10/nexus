# NEXUS × GAIA

GAIA simulates banks, the debts between them and their central bank reserves. NEXUS chooses which
queued payments to settle. Only GAIA's ledger can move money.

The research question: does choosing payments by optimization settle them sooner, for the same
reserves, than simple rules do?

GAIA, its ledger and the baseline policies (FIFO, LSM and LSM+) are built. The NEXUS optimizer is
not. See
[docs/STATUS.md](docs/STATUS.md) for progress and [docs/SPEC.md](docs/SPEC.md) for the approved
requirements.

## Run it

```bash
uv sync
```

Run every test, including the full phase gates (about a minute):

```bash
uv run pytest
```

Run only the quick tests (a few seconds):

```bash
uv run pytest -m "not gate"
```
