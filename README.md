# Polminer

A Python rebuild of the Polminer analysis of Polish parliament members' Twitter interactions.

## Current state

This is the initial project scaffold. The first proof of concept reads the consolidated baseline, rebuilds the historical Lewica interaction graph, and checks its clusters against the archived seminar output.

The POC reproduces the 38 graph vertices and the exact membership of the three reported clusters (22, 10, and 6 members). Its edge count and total weight are still under reconciliation: the POC gives 240 edges and weight 4,104, while the seminar reports 229 and 3,817. See [`reports/seminar-reproduction-poc.json`](reports/seminar-reproduction-poc.json).

## Local baseline data

The consolidated files are intentionally kept outside normal Git history because the tweet JSON is about 1.88 GB. By default, the POC looks for them in `../data/baseline/`, next to this repository. To use another location, set `POLMINER_BASELINE_DIR`.

Expected files:

- `tweets.json`
- `accounts_clubs.json`

Baseline provenance is captured in [`data/provenance.yaml`](data/provenance.yaml); the full multi-repository inventory remains in the parent workspace's `data/manifest.yaml`. Credentials, wallet files, and local baseline data are ignored by this repository.

## Run the proof of concept

From this directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e .
polminer-seminar-poc
```

To select a baseline elsewhere:

```bash
POLMINER_BASELINE_DIR=/path/to/baseline polminer-seminar-poc
```

The reference cluster membership is in [`references/seminar_clusters.json`](references/seminar_clusters.json).
