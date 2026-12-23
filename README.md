# NEXUS × GAIA

GAIA simulates banks, the debts between them and their central bank reserves. NEXUS chooses which
queued payments to settle. Only GAIA's ledger can move money.

The research question: does choosing payments by optimization settle them sooner, for the same
reserves, than simple rules do?

Phase 1 (GAIA and its ledger) is built. The settlement policies are not. See
[docs/STATUS.md](docs/STATUS.md) for progress and [docs/SPEC.md](docs/SPEC.md) for the approved
requirements.

## Run it

```bash
uv sync
```

Run every test, including the 10,000 random event sequences of Gate 1 (about a minute):

```bash
uv run pytest
```

Run only the quick tests (a few seconds):

```bash
uv run pytest -m "not gate"
```
