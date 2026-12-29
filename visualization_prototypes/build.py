"""Build standalone visual design prototypes from Polminer's local DuckDB."""

from __future__ import annotations

import json
import math
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import networkx as nx

from polminer.transforms import (
    AnalysisSpec,
    aggregate_club_flows,
    build_interaction_graph,
    generate_temporal_frames,
    serialize_temporal_frames,
)


ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / "data" / "processed" / "polminer.duckdb"
OUTPUT = Path(__file__).resolve().parent / "index.html"
START = date(2019, 9, 1)
END = date(2020, 6, 28)
TTL_DAYS = 60
FRAME_STEP_DAYS = 14
CLUBS = (
    "Koalicja Obywatelska",
    "Koalicja Polska",
    "Konfederacja",
    "Lewica",
    "Zjednoczona Prawica",
    "No historical label",
)
CLUB_COLORS = {
    "Koalicja Obywatelska": "#2276d2",
    "Koalicja Polska": "#b68700",
    "Konfederacja": "#7652c8",
    "Lewica": "#c23983",
    "Zjednoczona Prawica": "#d84a43",
    "No historical label": "#8693a3",
}
COMMUNITY_COLORS = [
    "#0f766e", "#e76f51", "#4f6dbe", "#a23e8c", "#b07d28", "#5b8c5a", "#8556a7", "#3e7891",
    "#bd5b37", "#65746b", "#9b789f", "#526da8",
]


def build_payload(connection: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    spec = AnalysisSpec(
        start_date=START,
        end_date=END,
        interaction_types=("retweet", "reply", "quote"),
        registered_accounts_only=True,
    )
    graph = build_interaction_graph(connection, spec)
    account_identity = {
        account_id: {"full_name": full_name, "handle": handle, "screen_name": screen_name}
        for account_id, full_name, handle, screen_name in connection.execute(
            "SELECT twitter_account_id, historical_person_name, historical_twitter_handle, screen_name FROM accounts"
        ).fetchall()
    }

    undirected = nx.Graph()
    undirected.add_nodes_from(graph.nodes(data=True))
    for source, target, attrs in graph.edges(data=True):
        if source == target:
            continue
        if undirected.has_edge(source, target):
            undirected[source][target]["weight"] += attrs["weight"]
        else:
            undirected.add_edge(source, target, weight=attrs["weight"])

    communities = nx.community.louvain_communities(undirected, weight="weight", seed=17)
    communities = sorted(communities, key=lambda group: (-len(group), min(group)))
    community_for = {
        account_id: f"C{index + 1}"
        for index, group in enumerate(communities)
        for account_id in group
    }

    lewica_ids = sorted(
        account_id for account_id, attrs in undirected.nodes(data=True)
        if attrs.get("historical_club") == "Lewica"
    )
    lewica_subgraph = undirected.subgraph(lewica_ids)
    lewica_graph = nx.Graph()
    lewica_graph.add_nodes_from((account_id, undirected.nodes[account_id]) for account_id in lewica_ids)
    lewica_graph.add_edges_from(
        (source, target, attrs)
        for source, target, attrs in sorted(lewica_subgraph.edges(data=True))
    )
    lewica_graph.remove_nodes_from(list(nx.isolates(lewica_graph)))
    lewica_groups = nx.community.louvain_communities(lewica_graph, weight="weight", seed=17)
    lewica_groups = sorted(lewica_groups, key=lambda group: (-len(group), min(group)))
    lewica_community_for = {
        account_id: f"L{index + 1}"
        for index, group in enumerate(lewica_groups)
        for account_id in group
    }
    lewica_centers = [(0.18, 0.5), (0.50, 0.5), (0.82, 0.5)]
    lewica_positions: dict[str, tuple[float, float]] = {}
    for index, group in enumerate(lewica_groups):
        group_graph = lewica_graph.subgraph(group)
        if len(group) == 1:
            positions = {next(iter(group)): (0.0, 0.0)}
        else:
            positions = nx.spring_layout(group_graph, weight="weight", seed=17, iterations=160)
        x_values = [float(position[0]) for position in positions.values()]
        y_values = [float(position[1]) for position in positions.values()]
        x_min, x_max = min(x_values), max(x_values)
        y_min, y_max = min(y_values), max(y_values)
        x_span, y_span = max(x_max - x_min, 1e-9), max(y_max - y_min, 1e-9)
        center_x, center_y = lewica_centers[index]
        for account_id, (x, y) in positions.items():
            lewica_positions[account_id] = (
                center_x + (float(x) - x_min) / x_span * 0.24 - 0.12,
                center_y + (float(y) - y_min) / y_span * 0.56 - 0.28,
            )

    lewica_communities = [
        {
            "id": f"L{index + 1}",
            "size": len(group),
            "subparty_counts": dict(Counter(
                graph.nodes[account_id].get("historical_subparty") or "No historical subparty"
                for account_id in group
            )),
        }
        for index, group in enumerate(lewica_groups)
    ]
    lewica_nodes = []
    for account_id in sorted(lewica_graph.nodes):
        x, y = lewica_positions[account_id]
        lewica_nodes.append({
            "id": account_id,
            "name": account_identity[account_id]["full_name"] or account_identity[account_id]["screen_name"] or account_id,
            "handle": account_identity[account_id]["handle"] or f"@{account_identity[account_id]['screen_name']}",
            "community": lewica_community_for[account_id],
            "x": x,
            "y": y,
        })
    lewica_edges = [
        {"source": source, "target": target, "weight": attrs["weight"]}
        for source, target, attrs in lewica_graph.edges(data=True)
    ]

    zjednoczona_ids = sorted(
        account_id for account_id, attrs in undirected.nodes(data=True)
        if attrs.get("historical_club") == "Zjednoczona Prawica"
    )
    zjednoczona_subgraph = undirected.subgraph(zjednoczona_ids)
    zjednoczona_graph = nx.Graph()
    zjednoczona_graph.add_nodes_from(
        (account_id, undirected.nodes[account_id]) for account_id in zjednoczona_ids
    )
    zjednoczona_graph.add_edges_from(
        (source, target, attrs)
        for source, target, attrs in sorted(zjednoczona_subgraph.edges(data=True))
    )
    zjednoczona_graph.remove_nodes_from(list(nx.isolates(zjednoczona_graph)))
    zjednoczona_groups = nx.community.louvain_communities(
        zjednoczona_graph, weight="weight", seed=17
    )
    zjednoczona_groups = sorted(zjednoczona_groups, key=lambda group: (-len(group), min(group)))
    zjednoczona_owner = {
        account_id: index
        for index, group in enumerate(zjednoczona_groups)
        for account_id in group
    }
    zjednoczona_summaries = [
        {
            "id": f"P{index + 1}",
            "size": len(group),
            "subparty_counts": dict(Counter(
                graph.nodes[account_id].get("historical_subparty") or "No historical subparty"
                for account_id in group
            )),
        }
        for index, group in enumerate(zjednoczona_groups)
    ]
    zjednoczona_between_events: Counter[tuple[int, int]] = Counter()
    for source, target, attrs in graph.edges(data=True):
        if source in zjednoczona_owner and target in zjednoczona_owner:
            source_group, target_group = zjednoczona_owner[source], zjednoczona_owner[target]
            if source_group != target_group:
                zjednoczona_between_events[(source_group, target_group)] += attrs["weight"]

    spring_positions = nx.spring_layout(undirected, weight="weight", seed=17, iterations=120)
    community_positions: dict[str, tuple[float, float]] = {}
    centers = [
        (0.13, 0.28), (0.38, 0.28), (0.63, 0.28), (0.88, 0.28),
        (0.13, 0.72), (0.38, 0.72), (0.63, 0.72), (0.88, 0.72),
        (0.26, 0.50), (0.50, 0.50), (0.74, 0.50), (0.90, 0.50),
    ]
    golden_angle = math.pi * (3 - math.sqrt(5))
    for index, group in enumerate(communities):
        center_x, center_y = centers[index]
        radius = min(0.105, 0.018 + 0.007 * math.sqrt(len(group)))
        for rank, account_id in enumerate(sorted(group)):
            radial = radius * math.sqrt((rank + 0.5) / len(group))
            angle = rank * golden_angle
            community_positions[account_id] = (
                center_x + radial * math.cos(angle),
                center_y + radial * math.sin(angle),
            )

    weighted_in = Counter()
    weighted_out = Counter()
    for source, target, attrs in graph.edges(data=True):
        weighted_out[source] += attrs["weight"]
        weighted_in[target] += attrs["weight"]

    nodes: list[dict[str, Any]] = []
    for account_id, attrs in sorted(graph.nodes(data=True)):
        x, y = spring_positions[account_id]
        cx, cy = community_positions[account_id]
        club = attrs.get("historical_club") or "No historical label"
        nodes.append({
            "id": account_id,
            "politician_id": attrs.get("politician_id"),
            "club": club,
            "subparty": attrs.get("historical_subparty"),
            "community": community_for[account_id],
            "handle": account_identity[account_id]["handle"] or f"@{account_identity[account_id]['screen_name']}",
            "name": account_identity[account_id]["full_name"] or account_identity[account_id]["screen_name"] or account_id,
            "in_weight": weighted_in[account_id],
            "out_weight": weighted_out[account_id],
            "party_x": (float(x) + 1) / 2,
            "party_y": (float(y) + 1) / 2,
            "community_x": cx,
            "community_y": cy,
        })

    edges = [
        {
            "source": source,
            "target": target,
            "weight": attrs["weight"],
            "types": attrs["interaction_counts"],
        }
        for source, target, attrs in sorted(graph.edges(data=True))
    ]
    temporal_frames = generate_temporal_frames(
        connection,
        spec,
        ttl_days=TTL_DAYS,
        step_days=FRAME_STEP_DAYS,
    )
    nodes_by_id = {node["id"]: node for node in nodes}
    filtered_layouts: dict[str, dict[str, dict[str, float]]] = {}
    for interaction_type in ("all", "retweet", "reply", "quote"):
        for club in ("all", *CLUBS):
            selected = [
                edge for edge in edges
                if (interaction_type == "all" or edge["types"].get(interaction_type, 0) > 0)
                and (club == "all" or (nodes_by_id[edge["source"]]["club"] == club
                                        and nodes_by_id[edge["target"]]["club"] == club))
            ]
            visible_ids = sorted({account_id for edge in selected for account_id in (edge["source"], edge["target"])})
            layout_graph = nx.Graph()
            layout_graph.add_nodes_from(visible_ids)
            for edge in selected:
                source, target = edge["source"], edge["target"]
                if source == target:
                    continue
                if layout_graph.has_edge(source, target):
                    layout_graph[source][target]["weight"] += edge["weight"]
                else:
                    layout_graph.add_edge(source, target, weight=edge["weight"])

            if len(visible_ids) > 1:
                positions = nx.spring_layout(layout_graph, weight="weight", seed=17, iterations=160)
                x_values = [float(position[0]) for position in positions.values()]
                y_values = [float(position[1]) for position in positions.values()]
                x_min, x_max = min(x_values), max(x_values)
                y_min, y_max = min(y_values), max(y_values)
                x_span, y_span = max(x_max - x_min, 1e-9), max(y_max - y_min, 1e-9)
                normalized = {
                    account_id: {
                        "x": round(0.10 + 0.80 * (float(positions[account_id][0]) - x_min) / x_span, 6),
                        "y": round(0.10 + 0.80 * (float(positions[account_id][1]) - y_min) / y_span, 6),
                    }
                    for account_id in visible_ids
                }
            elif visible_ids:
                normalized = {visible_ids[0]: {"x": 0.5, "y": 0.5}}
            else:
                normalized = {}
            filtered_layouts[f"{interaction_type}|{club}"] = normalized

    flows = aggregate_club_flows(graph)
    community_summary = []
    for index, group in enumerate(communities):
        party_counts = Counter(nodes_by_id[account_id]["club"] for account_id in group)
        community_summary.append({
            "id": f"C{index + 1}",
            "size": len(group),
            "party_counts": dict(party_counts),
            "color": COMMUNITY_COLORS[index % len(COMMUNITY_COLORS)],
        })

    return {
        "period": {"start": START.isoformat(), "end": END.isoformat()},
        "nodes": nodes,
        "edges": edges,
        "temporal": {
            "ttl_days": TTL_DAYS,
            "step_days": FRAME_STEP_DAYS,
            "frames": serialize_temporal_frames(temporal_frames),
        },
        "filtered_layouts": filtered_layouts,
        "flows": flows,
        "clubs": list(CLUBS),
        "club_colors": CLUB_COLORS,
        "communities": community_summary,
        "lewica_communities": {
            "nodes": lewica_nodes,
            "edges": lewica_edges,
            "groups": lewica_communities,
        },
        "zjednoczona_prawica_communities": {
            "groups": zjednoczona_summaries,
            "between_group_events": [
                {"source": f"P{source + 1}", "target": f"P{target + 1}", "count": count}
                for (source, target), count in sorted(zjednoczona_between_events.items())
            ],
        },
        "totals": {
            "nodes": graph.number_of_nodes(),
            "edges": graph.number_of_edges(),
            "interaction_events": sum(attrs["weight"] for _, _, attrs in graph.edges(data=True)),
            "community_count": len(communities),
        },
    }


HTML = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Polminer · visualization prototypes</title>
<style>
:root{--ink:#17232d;--muted:#60717e;--line:#dce3e8;--paper:#f6f8f9;--panel:#fff;--accent:#0f766e}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
header{background:#10252c;color:#f2f7f6;padding:38px max(24px,calc((100vw - 1200px)/2)) 32px}
header .eyebrow{text-transform:uppercase;letter-spacing:.13em;font-size:12px;color:#8ab9b2;font-weight:700}h1{font-size:clamp(28px,4vw,48px);line-height:1.04;margin:10px 0 12px;letter-spacing:-.03em}header p{max-width:760px;color:#c4d2d1;margin:0}
.stats{display:flex;gap:26px;flex-wrap:wrap;margin-top:24px}.stat b{display:block;font-size:21px;color:#fff}.stat span{font-size:12px;color:#9eb4b3}
main{max-width:1200px;margin:0 auto;padding:24px}.nav{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 18px}.nav button{border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--ink);font:inherit;font-weight:650;padding:10px 14px;cursor:pointer}.nav button.active{background:var(--accent);border-color:var(--accent);color:white}
.prototype{display:none;background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:22px;box-shadow:0 4px 18px #122b3210}.prototype.active{display:block}.prototype h2{margin:0 0 5px;font-size:25px;letter-spacing:-.02em}.lede{margin:0 0 18px;color:var(--muted);max-width:850px}.controls{display:flex;align-items:end;gap:12px;flex-wrap:wrap;margin:16px 0}.control label{display:block;font-size:12px;color:var(--muted);font-weight:700;margin-bottom:4px}.control select,.control input{font:inherit;border:1px solid #cad4da;border-radius:7px;background:white;padding:8px 10px;min-width:145px}.note{font-size:12px;color:var(--muted)}.action{font:inherit;font-weight:650;border:1px solid #b8c9ca;border-radius:7px;padding:8px 11px;background:#eef5f4;color:#145850;cursor:pointer}.action.secondary{background:#fff;color:#4c5c66}.layout-status{font-size:12px;color:var(--muted);max-width:210px}
.matrix-wrap{overflow:auto}.matrix{border-collapse:separate;border-spacing:5px;width:100%;min-width:760px}.matrix th{font-size:12px;text-align:center;color:#4c5c66;padding:6px}.matrix th.rowhead{text-align:right;white-space:nowrap}.matrix td{min-width:82px;height:63px;text-align:center;border-radius:6px;font-weight:700;font-variant-numeric:tabular-nums;position:relative}.matrix td small{display:block;font-size:10px;font-weight:500;opacity:.72}.party-dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px}
.graph-shell{display:grid;grid-template-columns:minmax(0,1fr) 245px;gap:14px}.canvas-wrap{position:relative;height:min(68vh,670px);min-height:460px;border:1px solid #e3e8eb;border-radius:9px;overflow:hidden;background:radial-gradient(ellipse at center,#fbfcfc,#f6f8f9)}canvas{display:block;width:100%;height:100%;cursor:grab}canvas:active{cursor:grabbing}.detail{border:1px solid #e3e8eb;border-radius:9px;padding:15px;background:#fbfcfc;min-height:140px}.detail h3{margin:0 0 4px;font-size:18px}.detail .meta{color:var(--muted);font-size:13px}.detail dl{display:grid;grid-template-columns:1fr auto;gap:5px 12px;font-size:13px;margin:14px 0 0}.detail dt{color:var(--muted)}.detail dd{margin:0;font-weight:650;font-variant-numeric:tabular-nums}.legend{display:flex;gap:8px 14px;flex-wrap:wrap;margin:11px 0;color:#43535d;font-size:12px}.legend span{white-space:nowrap}.swatch{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px}
.community-grid{display:grid;grid-template-columns:minmax(0,1fr) 260px;gap:14px}.community-list{display:grid;gap:8px;align-content:start;max-height:650px;overflow:auto}.community-card{border:1px solid #e3e8eb;border-radius:8px;padding:10px 12px}.community-card strong{display:flex;justify-content:space-between;font-size:14px}.stack{height:8px;display:flex;border-radius:5px;overflow:hidden;margin:8px 0 6px}.community-card small{color:var(--muted);font-size:11px}.warning{border-left:3px solid #c79330;background:#fffaf0;color:#685323;padding:10px 13px;margin-top:16px;font-size:12px}
footer{max-width:1200px;margin:16px auto 30px;padding:0 24px;color:var(--muted);font-size:12px}a{color:#176a73}
@media(max-width:850px){main{padding:14px}.prototype{padding:15px}.graph-shell,.community-grid{grid-template-columns:1fr}.graph-shell .detail{order:2}.canvas-wrap{height:58vh;min-height:380px}.community-list{grid-template-columns:repeat(2,minmax(0,1fr));max-height:none}}
</style>
</head><body>
<header><div class="eyebrow">Polminer · interaction networks · visual design sketches</div><h1>How do Polish MPs interact online?</h1><p>Three views of the same observed parliament-account network. Each prototype emphasizes a different question; this page is a working visual comparison, not a finished analysis.</p>
<div class="stats"><div class="stat"><b id="statNodes"></b><span>connected accounts</span></div><div class="stat"><b id="statEdges"></b><span>directed ties</span></div><div class="stat"><b id="statEvents"></b><span>interaction events</span></div><div class="stat"><b>Sep 2019–Jun 2020</b><span>observed tweet window</span></div></div></header>
<main><nav class="nav" aria-label="Visualization prototypes"><button class="active" data-tab="matrix">01 · Party flow matrix</button><button data-tab="network">02 · Whole parliament network</button><button data-tab="communities">03 · Community map</button><button data-tab="animation">04 · TTL animation</button></nav>
<section class="prototype active" id="matrix"><h2>Which groups interact with which?</h2><p class="lede">A directed overview of inter-party activity. Rows are the authors’ historical club labels; columns are the target accounts’ labels. Use the controls to compare interaction types and raw volume with each source group’s share of activity.</p>
<div class="controls"><div class="control"><label for="matrixType">Interaction type</label><select id="matrixType"><option value="all">All types</option><option value="retweet">Retweets</option><option value="reply">Replies</option><option value="quote">Quotes</option></select></div><div class="control"><label for="matrixScale">Cell value</label><select id="matrixScale"><option value="count">Event count</option><option value="share">Share of source group</option></select></div><span class="note">Direction: row group → column group. Hover a cell for exact counts.</span></div><div id="matrixContainer" class="matrix-wrap"></div><div id="clubLegend" class="legend"></div></section>
<section class="prototype" id="network"><h2>Who is connected to whom?</h2><p class="lede">A node-link view for inspecting specific people and ties. This prototype keeps all connected account nodes in a stable force layout, colors by historical club, and makes the heavy network easier to read with interaction and club filters.</p>
<div class="controls"><div class="control"><label for="networkType">Edges</label><select id="networkType"><option value="all">All interaction types</option><option value="retweet">Retweets</option><option value="reply">Replies</option><option value="quote">Quotes</option></select></div><div class="control"><label for="networkClub">Show accounts</label><select id="networkClub"><option value="all">All clubs</option></select></div><div class="control"><label for="networkSearch">Find account</label><input id="networkSearch" type="search" placeholder="Name or handle"></div><button class="action" id="repositionNetwork" type="button">Reposition filtered network</button><button class="action secondary" id="resetNetworkLayout" type="button">Reset layout</button><span class="layout-status" id="layoutStatus">Stable whole-network positions.</span><span class="note">Scroll to zoom · drag to pan · hover for details · click to pin</span></div>
<div class="graph-shell"><div><div class="canvas-wrap"><canvas id="networkCanvas" aria-label="Interactive directed graph of parliament-account interactions"></canvas></div><div id="networkLegend" class="legend"></div></div><aside class="detail" id="networkDetail"><h3>Explore the network</h3><div class="meta">Hover over a node or search for an account.</div></aside></div></section>
<section class="prototype" id="communities"><h2>Do interaction communities match party lines?</h2><p class="lede">A community-separated view of the same graph. Node color indicates a weighted Louvain community; card bars show each community’s historical party composition. The layout is organized to make groups inspectable, so distances between islands are not evidence of tie strength.</p>
<div class="controls"><div class="control"><label for="communityType">Edges</label><select id="communityType"><option value="all">All interaction types</option><option value="retweet">Retweets</option><option value="reply">Replies</option><option value="quote">Quotes</option></select></div><span class="note">Hover or click nodes; use the cards to compare community size and party mix.</span></div>
<div class="community-grid"><div><div class="canvas-wrap"><canvas id="communityCanvas" aria-label="Interaction network arranged by detected communities"></canvas></div><div id="communityLegend" class="legend"></div></div><div class="community-list" id="communityList"></div></div></section>
<section class="prototype" id="animation"><h2>How does the network change when ties fade?</h2><p class="lede">Each observed interaction is active for <strong><span id="ttlLabel"></span> days</strong>. It contributes to its directed tie while alive, then expires. The date slider samples every <span id="stepLabel"></span> days; node positions stay fixed so only the interaction layer changes.</p>
<div class="controls"><div class="control"><label for="animationType">Interaction type</label><select id="animationType"><option value="all">All interaction types</option><option value="retweet">Retweets</option><option value="reply">Replies</option><option value="quote">Quotes</option></select></div><button class="action" id="playAnimation" type="button">Play</button><div class="control" style="flex:1;min-width:220px"><label for="animationSlider">Frame date <span id="animationDate"></span></label><input id="animationSlider" type="range" min="0" max="0" value="0" style="width:100%;padding:0"></div><span class="layout-status" id="animationSummary"></span></div>
<div class="graph-shell"><div><div class="canvas-wrap"><canvas id="animationCanvas" aria-label="Animated parliament interaction network with expiring events"></canvas></div><div id="animationLegend" class="legend"></div></div><aside class="detail"><h3>Rolling event window</h3><div class="meta">Edge weight is the number of events still alive at the selected date. An event does not become false when it expires; it leaves this visualization window.</div></aside></div>
<div class="warning">TTL is a modeling choice, not a duration recorded by Twitter. This prototype uses one shared 60-day TTL for all event types; the visual should be checked across alternative TTL values before making a claim about persistence.</div></section>
<div class="warning">Affiliations are historical roster labels without effective dates. The graph covers registered accounts with qualifying observed ties; it does not represent every MP or every Twitter interaction. Community labels are algorithmic groupings, not official affiliations.</div>
</main><footer>Prototype data is generated locally from the Polminer DuckDB baseline. No external scripts or network connection are required.</footer>
<script>const DATA = __DATA__;</script>
<script>
const CLUBS=DATA.clubs, COLORS=DATA.club_colors, COMMUNITY_COLORS=DATA.communities.map(c=>c.color);
const nodeById=new Map(DATA.nodes.map(n=>[n.id,n]));
document.getElementById('statNodes').textContent=DATA.totals.nodes.toLocaleString();
document.getElementById('statEdges').textContent=DATA.totals.edges.toLocaleString();
document.getElementById('statEvents').textContent=DATA.totals.interaction_events.toLocaleString();
document.querySelectorAll('.nav button').forEach(button=>button.addEventListener('click',()=>{
 if(button.dataset.tab!=='animation')stopAnimation();
 document.querySelectorAll('.nav button').forEach(b=>b.classList.toggle('active',b===button));
 document.querySelectorAll('.prototype').forEach(p=>p.classList.toggle('active',p.id===button.dataset.tab));
 if(button.dataset.tab==='network') drawNetwork(); if(button.dataset.tab==='communities') drawCommunities(); if(button.dataset.tab==='animation') drawAnimation();
}));
function showClubLegend(target){document.getElementById(target).innerHTML=CLUBS.map(c=>`<span><i class="swatch" style="background:${COLORS[c]}"></i>${c}</span>`).join('')}
showClubLegend('clubLegend');showClubLegend('networkLegend');
function clubLabel(node){return node.club||'No historical label'}
function renderMatrix(){
 const kind=document.getElementById('matrixType').value,scale=document.getElementById('matrixScale').value;
 const counts=new Map(),rowSums=new Map();let max=0;
 for(const f of DATA.flows){if(kind!=='all'&&f.type!==kind)continue;const key=f.source+'\u0000'+f.target;counts.set(key,(counts.get(key)||0)+f.count);rowSums.set(f.source,(rowSums.get(f.source)||0)+f.count)}
 for(const value of counts.values())max=Math.max(max,value);
 let html='<table class="matrix"><thead><tr><th></th>'+CLUBS.map(c=>`<th><i class="party-dot" style="background:${COLORS[c]}"></i>${c}</th>`).join('')+'</tr></thead><tbody>';
 for(const source of CLUBS){html+=`<tr><th class="rowhead"><i class="party-dot" style="background:${COLORS[source]}"></i>${source}</th>`;
  for(const target of CLUBS){const n=counts.get(source+'\u0000'+target)||0,share=rowSums.get(source)?n/rowSums.get(source):0;const intensity=max?Math.sqrt(n/max):0;const bg=n?`rgba(15,118,110,${0.08+0.78*intensity})`:'#f1f4f5';const fg=intensity>.58?'#fff':'#23333a';const display=scale==='share'?(share*100).toFixed(1)+'%':n.toLocaleString();html+=`<td title="${source} → ${target}: ${n.toLocaleString()} events (${(share*100).toFixed(1)}% of source-group events)" style="background:${bg};color:${fg}">${display}<small>${n.toLocaleString()} events</small></td>`}
  html+='</tr>'}
 html+='</tbody></table>';document.getElementById('matrixContainer').innerHTML=html;
}
document.getElementById('matrixType').addEventListener('change',renderMatrix);document.getElementById('matrixScale').addEventListener('change',renderMatrix);renderMatrix();
for(const selectId of ['networkClub']){const el=document.getElementById(selectId);for(const club of CLUBS){const o=document.createElement('option');o.value=club;o.textContent=club;el.appendChild(o)}}
function makeCanvas(canvas){const rect=canvas.getBoundingClientRect(),dpr=window.devicePixelRatio||1;canvas.width=Math.round(rect.width*dpr);canvas.height=Math.round(rect.height*dpr);const ctx=canvas.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);return {ctx,w:rect.width,h:rect.height}}
const views={network:{zoom:1,dx:0,dy:0,hover:null,pin:null,drag:false,visibleIds:null},community:{zoom:1,dx:0,dy:0,hover:null,pin:null,drag:false},animation:{zoom:1,dx:0,dy:0,hover:null,pin:null,drag:false,visibleIds:null}};
const networkLayout=new Map();
function getPoint(node,mode,w,h,view){const override=mode==='party'?networkLayout.get(node.id):null,x=mode==='community'?node.community_x:(override?override.x:node.party_x),y=mode==='community'?node.community_y:(override?override.y:node.party_y);const pad=32,bx=pad+x*(w-pad*2),by=pad+y*(h-pad*2);return {x:w/2+(bx-w/2)*view.zoom+view.dx,y:h/2+(by-h/2)*view.zoom+view.dy}}
function filteredEdges(type,club,edgeData=DATA.edges){return edgeData.filter(e=>{
 const s=nodeById.get(e.source),t=nodeById.get(e.target);if(club!=='all'&&(s.club!==club||t.club!==club))return false;
 return type==='all'||(e.types[type]||0)>0;
})}
function edgeWeight(e,type){return type==='all'?e.weight:(e.types[type]||0)}
function repositionFilteredNetwork(){
 const type=document.getElementById('networkType').value,club=document.getElementById('networkClub').value,key=`${type}|${club}`,positions=DATA.filtered_layouts[key]||{};
 const visible=new Set(Object.keys(positions));
 if(visible.size<2){document.getElementById('layoutStatus').textContent='This filter has fewer than two connected accounts.';return}
 networkLayout.clear();for(const [id,p] of Object.entries(positions))networkLayout.set(id,p);
 views.network.visibleIds=visible;views.network.pin=null;views.network.hover=null;document.getElementById('networkSearch').value='';
 document.getElementById('layoutStatus').textContent=`Repositioned ${visible.size} filtered accounts. Reset restores all positions.`;detailFor(null);drawNetwork();
}
function resetNetworkLayout(){networkLayout.clear();views.network.visibleIds=null;views.network.zoom=1;views.network.dx=0;views.network.dy=0;views.network.pin=null;views.network.hover=null;document.getElementById('networkSearch').value='';document.getElementById('layoutStatus').textContent='Stable whole-network positions.';detailFor(null);drawNetwork()}
function clearFilteredLayout(){networkLayout.clear();views.network.visibleIds=null;views.network.zoom=1;views.network.dx=0;views.network.dy=0;views.network.pin=null;views.network.hover=null;document.getElementById('layoutStatus').textContent='Stable whole-network positions.';detailFor(null)}
function drawNetwork(){drawGraph('networkCanvas','party',document.getElementById('networkType').value,document.getElementById('networkClub').value,views.network)}
function drawCommunities(){drawGraph('communityCanvas','community',document.getElementById('communityType').value,'all',views.community);renderCommunityCards()}
function drawAnimation(){const frames=DATA.temporal.frames,index=Number(document.getElementById('animationSlider').value),frame=frames[index],type=document.getElementById('animationType').value,edges=filteredEdges(type,'all',frame.edges);views.animation.visibleIds=new Set(edges.flatMap(e=>[e.source,e.target]));document.getElementById('animationDate').textContent=frame.date;document.getElementById('animationSummary').textContent=`${edges.length.toLocaleString()} active ties · ${edges.reduce((sum,e)=>sum+edgeWeight(e,type),0).toLocaleString()} active events`;drawGraph('animationCanvas','animation',type,'all',views.animation,frame.edges)}
function drawGraph(canvasId,mode,type,club,view,edgeData=DATA.edges){const canvas=document.getElementById(canvasId);if(!canvas)return;const {ctx,w,h}=makeCanvas(canvas);ctx.clearRect(0,0,w,h);const points=new Map(DATA.nodes.map(n=>[n.id,getPoint(n,mode,w,h,view)]));
 const edges=filteredEdges(type,club,edgeData).filter(e=>!view.visibleIds||(view.visibleIds.has(e.source)&&view.visibleIds.has(e.target))),active=view.pin||view.hover;
 if(mode==='community')for(let i=0;i<DATA.communities.length;i++){const c=DATA.communities[i],members=DATA.nodes.filter(n=>n.community===c.id);if(!members.length)continue;const center=getCommunityCenter(i,w,h,view);const radius=Math.min(70,Math.min(w,h)*.065,14+Math.sqrt(members.length)*3.2)*view.zoom;ctx.beginPath();ctx.arc(center.x,center.y,radius,0,Math.PI*2);ctx.fillStyle=c.color+'12';ctx.fill();ctx.strokeStyle=c.color+'44';ctx.lineWidth=1;ctx.stroke();ctx.fillStyle=c.color;ctx.font='600 12px system-ui';ctx.textAlign='center';ctx.fillText(`${c.id} · ${members.length}`,center.x,center.y-radius-7)}
 for(const e of edges){const a=points.get(e.source),b=points.get(e.target);if(!a||!b)continue;const focused=active&&(e.source===active.id||e.target===active.id),weight=edgeWeight(e,type);ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.strokeStyle=focused?'rgba(26,65,72,.72)':'rgba(55,76,84,.055)';ctx.lineWidth=focused?Math.min(3,0.8+Math.sqrt(weight)*.12):Math.min(1.05,.35+Math.sqrt(weight)*.025);ctx.stroke();if(focused&&a.x!==b.x&&a.y!==b.y)drawArrow(ctx,a,b,ctx.strokeStyle)}
 for(const n of DATA.nodes){if(club!=='all'&&n.club!==club)continue;if(view.visibleIds&&!view.visibleIds.has(n.id))continue;const p=points.get(n.id),chosen=active&&active.id===n.id;const r=Math.min(7,2.4+Math.sqrt(n.in_weight+n.out_weight)*.055);ctx.beginPath();ctx.arc(p.x,p.y,chosen?r+2:r,0,Math.PI*2);ctx.fillStyle=mode==='community'?DATA.communities.find(c=>c.id===n.community).color:COLORS[n.club];ctx.globalAlpha=chosen?1:.86;ctx.fill();ctx.globalAlpha=1;if(chosen){ctx.strokeStyle='#fff';ctx.lineWidth=2;ctx.stroke()}}
 const hovered=view.pin||view.hover;if(hovered){const p=points.get(hovered.id);if(p){ctx.font='600 12px system-ui';ctx.textAlign='left';ctx.fillStyle='#13262d';ctx.fillText(hovered.name,p.x+10,p.y-10)}}
}
function getCommunityCenter(index,w,h,view){const centers=[[.13,.28],[.38,.28],[.63,.28],[.88,.28],[.13,.72],[.38,.72],[.63,.72],[.88,.72],[.26,.5],[.5,.5],[.74,.5],[.9,.5]],c=centers[index]||[.5,.5],pad=32,bx=pad+c[0]*(w-pad*2),by=pad+c[1]*(h-pad*2);return{x:w/2+(bx-w/2)*view.zoom+view.dx,y:h/2+(by-h/2)*view.zoom+view.dy}}
function drawArrow(ctx,a,b,color){const t=.62,x=a.x+(b.x-a.x)*t,y=a.y+(b.y-a.y)*t,angle=Math.atan2(b.y-a.y,b.x-a.x),size=5;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x-size*Math.cos(angle-.48),y-size*Math.sin(angle-.48));ctx.lineTo(x-size*Math.cos(angle+.48),y-size*Math.sin(angle+.48));ctx.closePath();ctx.fillStyle=color;ctx.fill()}
function renderCommunityCards(){const el=document.getElementById('communityList');el.innerHTML=DATA.communities.map(c=>{const parts=Object.entries(c.party_counts).sort((a,b)=>b[1]-a[1]);const total=c.size;return `<article class="community-card"><strong><span style="color:${c.color}">${c.id}</span><span>${c.size} accounts</span></strong><div class="stack">${parts.map(([club,n])=>`<i title="${club}: ${n}" style="width:${100*n/total}%;background:${COLORS[club]}"></i>`).join('')}</div><small>${parts.map(([club,n])=>`${club}: ${n}`).join(' · ')}</small></article>`}).join('')}
function detailFor(node){const box=document.getElementById('networkDetail');if(!node){box.innerHTML='<h3>Explore the network</h3><div class="meta">Hover over a node or search for an account.</div>';return}box.innerHTML=`<h3>${escapeHtml(node.name)}</h3><div class="meta">${escapeHtml(node.club)}${node.subparty?' · '+escapeHtml(node.subparty):''}</div><dl><dt>Account ID</dt><dd>${escapeHtml(node.id)}</dd><dt>Community</dt><dd>${node.community}</dd><dt>Weighted incoming</dt><dd>${node.in_weight.toLocaleString()}</dd><dt>Weighted outgoing</dt><dd>${node.out_weight.toLocaleString()}</dd></dl>`}
function escapeHtml(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function attachGraphInteractions(canvasId,mode,view,typeId,clubId){const canvas=document.getElementById(canvasId);let down=null;
 function locate(ev){const rect=canvas.getBoundingClientRect(),x=ev.clientX-rect.left,y=ev.clientY-rect.top;let best=null,bestD=14;for(const n of DATA.nodes){if(clubId&&document.getElementById(clubId).value!=='all'&&n.club!==document.getElementById(clubId).value)continue;if(view.visibleIds&&!view.visibleIds.has(n.id))continue;const p=getPoint(n,mode,rect.width,rect.height,view),d=Math.hypot(x-p.x,y-p.y);if(d<bestD){best=n;bestD=d}}return best}
 canvas.addEventListener('pointermove',ev=>{if(view.drag&&down){view.dx+=ev.clientX-down.x;view.dy+=ev.clientY-down.y;down.x=ev.clientX;down.y=ev.clientY;drawGraph(canvasId,mode,document.getElementById(typeId).value,clubId?document.getElementById(clubId).value:'all',view);return}const n=locate(ev);view.hover=n;if(!view.pin)detailFor(n);drawGraph(canvasId,mode,document.getElementById(typeId).value,clubId?document.getElementById(clubId).value:'all',view)});
 canvas.addEventListener('pointerleave',()=>{view.hover=null;if(!view.pin)detailFor(null);drawGraph(canvasId,mode,document.getElementById(typeId).value,clubId?document.getElementById(clubId).value:'all',view)});
 canvas.addEventListener('pointerdown',ev=>{canvas.setPointerCapture(ev.pointerId);down={x:ev.clientX,y:ev.clientY,startX:ev.clientX,startY:ev.clientY};view.drag=true});canvas.addEventListener('pointerup',ev=>{view.drag=false;const moved=down&&Math.hypot(ev.clientX-down.startX,ev.clientY-down.startY)>3;if(!moved){view.pin=locate(ev);detailFor(view.pin)}down=null;drawGraph(canvasId,mode,document.getElementById(typeId).value,clubId?document.getElementById(clubId).value:'all',view)});
 canvas.addEventListener('wheel',ev=>{ev.preventDefault();view.zoom=Math.max(.65,Math.min(3.2,view.zoom*(ev.deltaY<0?1.1:.91)));drawGraph(canvasId,mode,document.getElementById(typeId).value,clubId?document.getElementById(clubId).value:'all',view)},{passive:false});
}
document.getElementById('networkType').addEventListener('change',()=>{clearFilteredLayout();drawNetwork()});document.getElementById('networkClub').addEventListener('change',()=>{clearFilteredLayout();drawNetwork()});document.getElementById('repositionNetwork').addEventListener('click',repositionFilteredNetwork);document.getElementById('resetNetworkLayout').addEventListener('click',resetNetworkLayout);document.getElementById('communityType').addEventListener('change',drawCommunities);
document.getElementById('networkSearch').addEventListener('input',ev=>{const q=ev.target.value.toLowerCase();const found=DATA.nodes.find(n=>n.name.toLowerCase().includes(q)||n.id.includes(q));views.network.pin=q&&found?found:null;detailFor(views.network.pin);drawNetwork()});
attachGraphInteractions('networkCanvas','party',views.network,'networkType','networkClub');attachGraphInteractions('communityCanvas','community',views.community,'communityType',null);
document.getElementById('ttlLabel').textContent=DATA.temporal.ttl_days;document.getElementById('stepLabel').textContent=DATA.temporal.step_days;
const animationSlider=document.getElementById('animationSlider');animationSlider.max=DATA.temporal.frames.length-1;
let animationTimer=null;
function stopAnimation(){if(animationTimer!==null){clearInterval(animationTimer);animationTimer=null}document.getElementById('playAnimation').textContent='Play'}
function toggleAnimation(){if(animationTimer!==null){stopAnimation();return}document.getElementById('playAnimation').textContent='Pause';animationTimer=setInterval(()=>{const last=DATA.temporal.frames.length-1;animationSlider.value=Number(animationSlider.value)>=last?0:Number(animationSlider.value)+1;drawAnimation()},700)}
animationSlider.addEventListener('input',drawAnimation);document.getElementById('animationType').addEventListener('change',drawAnimation);document.getElementById('playAnimation').addEventListener('click',toggleAnimation);
window.addEventListener('resize',()=>{drawNetwork();drawCommunities();if(document.getElementById('animation').classList.contains('active'))drawAnimation()});
function activateInitial(){drawNetwork();drawCommunities();document.getElementById('animationSlider').value=0}requestAnimationFrame(activateInitial);
</script></body></html>'''


def main() -> None:
    if not DATABASE.exists():
        raise FileNotFoundError(f"Database missing: {DATABASE}; run `polminer-data build` first")
    with duckdb.connect(str(DATABASE), read_only=True) as connection:
        payload = build_payload(connection)
    html = HTML.replace("__DATA__", json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
    OUTPUT.write_text(html, encoding="utf-8")
    print(f"Wrote {OUTPUT} ({OUTPUT.stat().st_size:,} bytes)")
    print(json.dumps(payload["totals"], indent=2))
    print("Communities:", ", ".join(f"{c['id']}={c['size']}" for c in payload["communities"]))


if __name__ == "__main__":
    main()
