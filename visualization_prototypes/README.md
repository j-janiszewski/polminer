# Visualization prototypes

Open `index.html` in a browser. The standalone page compares four views built from the local DuckDB data layer:

1. A directed party-to-party flow matrix with interaction-type and raw/share controls.
2. The whole connected parliament-account graph in one stable spring layout, colored by historical club and filterable by interaction type or club. After filtering, click **Reposition filtered network** to recompute positions for only the visible connected accounts; **Reset layout** restores the original positions.
3. A community-separated view of the same graph with a party-composition summary for each detected community.
4. A temporal view with a shared 60-day interaction TTL and 14-day frame steps. Play, pause, scrub, and filter interaction type while node positions stay fixed.

The page includes hover details, click-to-pin, search, pan, and zoom for graph views. Repositioning loads a deterministic NetworkX spring layout precomputed for the selected interaction type and club filter; reset restores the whole-network layout. Louvain communities are computed on an undirected, weighted projection of the retweet/reply/quote graph using a fixed seed; they are descriptive groups, not official affiliations. The layout and graph are prototypes for comparing visual structures, not a finished production renderer.

Regenerate from the project root after `polminer-data build`:

```bash
python visualization_prototypes/build.py
```

The generic frame generator lives in `src/polminer/transforms/temporal.py`. It accepts an `AnalysisSpec`, TTL days, and step days and returns JSON-ready snapshots with active event totals and weighted directed edges. TTL should be treated as a sensitivity parameter; it does not mean an interaction ceases to have happened after the TTL.
