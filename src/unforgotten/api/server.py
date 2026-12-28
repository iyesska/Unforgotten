from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from unforgotten.config.paths import get_paths
from unforgotten.core.graph import EntityType, entity_id
from unforgotten.core.transform_registry import TransformRegistry
from unforgotten.storage.graph import GraphStore


def _json_default(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return str(value)


class GraphApi:
    """Read-only API facade over the local graph store."""

    def __init__(self, store: GraphStore | None = None) -> None:
        self.store = store or GraphStore()

    def stats(self) -> dict[str, Any]:
        entities = self.store.list_entities(limit=100000)
        edges = self.store.list_edges(limit=100000)
        evidence = self.store.list_evidence(limit=100000)
        by_type: dict[str, int] = {}
        for entity in entities:
            key = entity.type.value
            by_type[key] = by_type.get(key, 0) + 1
        return {
            "path": str(get_paths().graph_db),
            "nodes": len(entities),
            "edges": len(edges),
            "evidence": len(evidence),
            "by_type": dict(sorted(by_type.items())),
        }

    def entities(
        self,
        *,
        entity_type: str | None = None,
        search: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        etype = EntityType(entity_type) if entity_type else None
        return [
            e.to_dict()
            for e in self.store.list_entities(entity_type=etype, search=search, limit=limit)
        ]

    def entity(self, entity_id_value: str) -> dict[str, Any] | None:
        item = self.store.get_entity(entity_id_value)
        return item.to_dict() if item else None

    def subgraph(
        self,
        *,
        root_id: str | None = None,
        username: str | None = None,
        case_id: str | None = None,
        depth: int = 2,
        limit: int = 500,
    ) -> dict[str, Any]:
        resolved = root_id
        if username:
            resolved = entity_id(EntityType.USERNAME, username)
        if case_id:
            resolved = case_id
        if not resolved:
            raise ValueError("root_id, username, or case_id is required")
        entity = self.store.get_entity(resolved)
        if entity is None:
            raise KeyError(resolved)
        return self.store.subgraph(resolved, depth=depth, limit=limit)

    def evidence(
        self,
        *,
        subject_id: str | None = None,
        username: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        resolved = subject_id
        if username:
            resolved = entity_id(EntityType.USERNAME, username)
        return [e.to_dict() for e in self.store.list_evidence(subject_id=resolved, limit=limit)]

    def cases(self, *, limit: int = 200) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for case in self.store.list_cases(limit=limit):
            item = case.to_dict()
            item["member_count"] = self.store.case_member_count(case.id)
            out.append(item)
        return out

    def case_members(self, *, case_id: str, limit: int = 200) -> list[dict[str, Any]]:
        return [e.to_dict() for e in self.store.case_members(case_id, limit=limit)]

    def detach_case_member(self, *, case_id: str, entity_id: str) -> int:
        return self.store.remove_entity_from_case(case_id, entity_id)

    def correlate(
        self, *, username: str | None = None, limit: int = 50, min_score: int = 0
    ) -> list[dict[str, Any]]:
        from unforgotten.intelligence.correlation import correlate_graph

        rows = correlate_graph(self.store, username=username, limit=max(1, limit))
        return [row for row in rows if int(row["score"]) >= min_score]

    def transforms(self, *, search: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        specs = TransformRegistry().specs()
        needle = (search or "").strip().lower()
        if needle:
            specs = [
                s
                for s in specs
                if needle in s.id.lower()
                or needle in s.name.lower()
                or needle in s.provider_id.lower()
                or needle in s.category.lower()
            ]
        specs = specs[: max(1, limit)]
        return [asdict(s) for s in specs]


GRAPH_UI_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Unforgotten Graph</title>
  <style>
    :root { --bg:#0f1115; --panel:#171a21; --line:#2a2f3a; --text:#e7e7e2; --muted:#a7adb7; --accent:#8fd3a8; --warn:#f2c078; }
    * { box-sizing: border-box; }
    body { margin:0; font:14px/1.4 ui-sans-serif, system-ui, sans-serif; background:var(--bg); color:var(--text); }
    header { padding:16px 20px; border-bottom:1px solid var(--line); display:flex; gap:16px; align-items:baseline; flex-wrap:wrap; }
    h1 { margin:0; font-size:18px; }
    .muted { color:var(--muted); }
    main { padding:16px 20px; display:grid; gap:16px; grid-template-columns: 320px 1fr; }
    .panel { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:14px; }
    label { display:block; margin:10px 0 4px; color:var(--muted); font-size:12px; }
    input, select, button { width:100%; padding:9px 10px; border-radius:8px; border:1px solid var(--line); background:#10131a; color:var(--text); }
    button { cursor:pointer; background:#1f2a24; border-color:#355242; margin-top:10px; }
    button:hover { background:#26352d; }
    .row { display:flex; gap:8px; }
    .row > * { flex:1; }
    .stats { display:grid; grid-template-columns: repeat(2, minmax(0,1fr)); gap:8px; margin-top:10px; }
    .stat { padding:8px; border:1px solid var(--line); border-radius:8px; background:#11141b; }
    .stat .k { color:var(--muted); font-size:11px; }
    .stat .v { font-size:18px; margin-top:2px; }
    #graphWrap { min-height:420px; }
    svg { width:100%; height:520px; background:#0c0f14; border:1px solid var(--line); border-radius:8px; display:block; }
    .node circle { stroke:#0c0f14; stroke-width:1.5px; cursor:pointer; }
    .node text { font-size:11px; fill:#d7dbe2; pointer-events:none; }
    .edge { stroke:#556070; stroke-opacity:.7; }
    .edgeLabel { font-size:10px; fill:#8c94a1; }
    table { width:100%; border-collapse:collapse; font-size:12px; }
    th, td { padding:7px 6px; border-bottom:1px solid var(--line); text-align:left; vertical-align:top; }
    th { color:var(--muted); font-weight:600; }
    .pill { display:inline-block; padding:2px 7px; border-radius:999px; background:#18202a; border:1px solid #2d3947; color:#b9d7ff; font-size:11px; }
    .err { color:#ffb3b3; white-space:pre-wrap; margin-top:10px; }
    .two { display:grid; grid-template-columns: 1.2fr .8fr; gap:16px; }
    @media (max-width: 980px) { main, .two { grid-template-columns: 1fr; } svg { height:420px; } }
  </style>
</head>
<body>
  <header>
    <h1>Unforgotten graph</h1>
    <span class="muted">local read-only view over graph.db</span>
    <span id="status" class="muted"></span>
  </header>
  <main>
    <section class="panel">
      <div class="muted">Load a subgraph by username, case, or entity id.</div>
      <label>Username</label>
      <input id="username" placeholder="alice" />
      <label>Case ID</label>
      <input id="caseId" placeholder="case:..." />
      <label>Entity ID (overrides others)</label>
      <input id="entityId" placeholder="username:..." />
      <div class="row">
        <div>
          <label>Depth</label>
          <input id="depth" type="number" min="0" max="4" value="2" />
        </div>
        <div>
          <label>Limit</label>
          <input id="limit" type="number" min="1" max="5000" value="300" />
        </div>
      </div>
      <button id="loadBtn">Load subgraph</button>
      <button id="refreshStatsBtn" type="button">Refresh stats</button>
      <div id="err" class="err"></div>
      <div class="stats" id="stats"></div>
      <label style="margin-top:14px;">Find entity</label>
      <input id="entitySearch" placeholder="search label/value/id..." />
      <div class="row">
        <select id="searchType">
          <option value="">any type</option>
          <option value="username">username</option>
          <option value="profile">profile</option>
          <option value="domain">domain</option>
          <option value="case">case</option>
          <option value="provider">provider</option>
        </select>
        <button id="searchBtn" type="button" style="margin-top:0">Search</button>
      </div>
      <div style="overflow:auto; max-height:180px; margin-top:8px; border:1px solid var(--line); border-radius:8px;">
        <table>
          <thead><tr><th>type</th><th>label</th><th></th></tr></thead>
          <tbody id="searchBody"><tr><td colspan="3" class="muted">No search yet.</td></tr></tbody>
        </table>
      </div>
      <label style="margin-top:14px;">Cases</label>
      <select id="caseSelect"></select>
      <button id="loadCaseBtn" type="button">Open selected case</button>
    </section>

    <section class="panel" id="graphWrap">
      <div class="row" style="align-items:center; margin-bottom:8px;">
        <div><strong>Subgraph</strong> <span id="meta" class="muted"></span></div>
      </div>
      <svg id="svg" viewBox="0 0 1000 520" preserveAspectRatio="xMidYMid meet"></svg>
    </section>

    <section class="panel two" style="grid-column:1 / -1;">
      <div>
        <strong>Nodes</strong>
        <div style="overflow:auto; max-height:320px; margin-top:8px;">
          <table>
            <thead><tr><th>type</th><th>label</th><th>value</th><th>id</th><th></th></tr></thead>
            <tbody id="nodesBody"></tbody>
          </table>
        </div>
      </div>
      <div>
        <strong>Node detail</strong>
        <div id="nodeDetail" class="muted" style="margin:8px 0 10px; white-space:pre-wrap;">Click a node to inspect it.</div>
        <strong>Evidence</strong>
        <div style="overflow:auto; max-height:240px; margin-top:8px;">
          <table>
            <thead><tr><th>when</th><th>kind</th><th>summary</th></tr></thead>
            <tbody id="evidenceBody"></tbody>
          </table>
        </div>
      </div>
    </section>

    <section class="panel" style="grid-column:1 / -1;">
      <strong>Case members</strong> <span id="membersMeta" class="muted"></span>
      <div style="overflow:auto; max-height:260px; margin-top:8px;">
        <table>
          <thead><tr><th>type</th><th>label</th><th>value</th><th>id</th><th></th></tr></thead>
          <tbody id="membersBody"></tbody>
        </table>
      </div>
    </section>

    <section class="panel" style="grid-column:1 / -1;">
      <div class="row" style="align-items:center; margin-bottom:8px;">
        <strong style="flex:0 0 auto">Cross-platform correlation</strong>
        <button id="correlateBtn" type="button" style="margin:0;width:auto">Refresh correlation</button>
      </div>
      <div style="overflow:auto; max-height:260px;">
        <table>
          <thead><tr><th>score</th><th>level</th><th>username</th><th>profiles</th><th>providers</th><th>categories</th><th>domains</th></tr></thead>
          <tbody id="correlationBody"></tbody>
        </table>
      </div>
    </section>
  </main>

<script>
const $ = (id) => document.getElementById(id);
const COLORS = {
  username:'#8fd3a8', profile:'#7cc7ff', provider:'#f2c078', domain:'#d7a6ff',
  url:'#ffb3b3', case:'#ffd37a', image:'#9ad1d4', email:'#c7f464'
};
function esc(s){ return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function colorFor(type){ return COLORS[type] || '#b8c2cc'; }

async function api(path){
  const r = await fetch(path);
  const txt = await r.text();
  let data = null;
  try { data = txt ? JSON.parse(txt) : null; } catch { data = {raw: txt}; }
  if (!r.ok) throw new Error((data && (data.detail || data.error)) || ('HTTP ' + r.status));
  return data;
}

async function loadStats(){
  const s = await api('/api/graph/stats');
  $('stats').innerHTML = `
    <div class="stat"><div class="k">Nodes</div><div class="v">${esc(s.nodes)}</div></div>
    <div class="stat"><div class="k">Edges</div><div class="v">${esc(s.edges)}</div></div>
    <div class="stat"><div class="k">Evidence</div><div class="v">${esc(s.evidence)}</div></div>
    <div class="stat"><div class="k">Types</div><div class="v" style="font-size:12px">${esc(Object.entries(s.by_type||{}).map(([k,v])=>k+':'+v).join(' ? ') || '?')}</div></div>`;
  $('status').textContent = 'graph: ' + (s.path || '');
}

async function loadCases(){
  const data = await api('/api/cases?limit=200');
  const items = data.items || [];
  const opts = ['<option value="">(select a case)</option>']
    .concat(items.map(c => {
      const n = (c.member_count ?? 0);
      return `<option value="${esc(c.id)}">${esc(c.label || c.id)} (${esc(n)})</option>`;
    }));
  $('caseSelect').innerHTML = opts.join('');
}

async function searchEntities(){
  $('err').textContent = '';
  try {
    const q = $('entitySearch').value.trim();
    const type = $('searchType').value;
    const p = new URLSearchParams();
    if (q) p.set('search', q);
    if (type) p.set('type', type);
    p.set('limit', '50');
    const data = await api('/api/entities?' + p.toString());
    const items = data.items || [];
    $('searchBody').innerHTML = items.map(n => `
      <tr>
        <td><span class="pill">${esc(n.type)}</span></td>
        <td title="${esc(n.value || '')}">${esc((n.label || n.value || n.id).slice(0, 28))}</td>
        <td><button type="button" data-open="${esc(n.id)}" style="margin:0;padding:4px 6px;width:auto">open</button></td>
      </tr>`).join('') || '<tr><td colspan="3" class="muted">No matches.</td></tr>';
    $('searchBody').querySelectorAll('button[data-open]').forEach(btn => {
      btn.addEventListener('click', () => {
        $('entityId').value = btn.getAttribute('data-open') || '';
        $('username').value = '';
        $('caseId').value = '';
        loadSubgraph();
      });
    });
  } catch (e) {
    $('err').textContent = String(e.message || e);
  }
}

function layout(nodes, edges, rootId){
  const byId = new Map(nodes.map(n => [n.id, n]));
  const adj = new Map(nodes.map(n => [n.id, []]));
  for (const e of edges) {
    if (adj.has(e.source_id)) adj.get(e.source_id).push(e.target_id);
    if (adj.has(e.target_id)) adj.get(e.target_id).push(e.source_id);
  }
  const depth = new Map();
  const q = [];
  if (rootId && byId.has(rootId)) { depth.set(rootId, 0); q.push(rootId); }
  for (let i=0; i<q.length; i++) {
    const cur = q[i], d = depth.get(cur);
    for (const nb of (adj.get(cur) || [])) {
      if (!depth.has(nb)) { depth.set(nb, d+1); q.push(nb); }
    }
  }
  for (const n of nodes) if (!depth.has(n.id)) depth.set(n.id, 1 + Math.max(0, ...depth.values(), 0));

  const levels = new Map();
  for (const n of nodes) {
    const d = depth.get(n.id) || 0;
    if (!levels.has(d)) levels.set(d, []);
    levels.get(d).push(n);
  }
  const pos = new Map();
  const W=1000, H=520, cx=W/2, cy=H/2;
  const maxD = Math.max(0, ...levels.keys());
  for (const [d, arr] of levels.entries()) {
    if (d === 0) {
      pos.set(arr[0].id, {x:cx, y:cy});
      const rest = arr.slice(1);
      rest.forEach((n,i)=> pos.set(n.id, {x:cx + (i+1)*70, y:cy}));
      continue;
    }
    const r = Math.min(W,H)*0.18 + (d-1) * Math.min(W,H)*0.16;
    const step = (Math.PI*2) / Math.max(arr.length, 1);
    arr.forEach((n,i)=>{
      const a = -Math.PI/2 + i*step;
      pos.set(n.id, {x: cx + r*Math.cos(a), y: cy + r*Math.sin(a)});
    });
  }
  if (maxD === 0 && nodes.length > 1) {
    nodes.forEach((n,i)=>{ if(!pos.has(n.id)) pos.set(n.id,{x:120+(i%6)*150,y:100+Math.floor(i/6)*90}); });
  }
  return pos;
}

function renderGraph(data){
  const nodes = data.nodes || [];
  const edges = data.edges || [];
  const rootId = data.root_id;
  const pos = layout(nodes, edges, rootId);
  const edgeSvg = edges.map(e=>{
    const a = pos.get(e.source_id), b = pos.get(e.target_id);
    if (!a || !b) return '';
    const mx=(a.x+b.x)/2, my=(a.y+b.y)/2;
    return `<line class="edge" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" />
      <text class="edgeLabel" x="${mx}" y="${my-3}">${esc(e.type||'')}</text>`;
  }).join('');
  const nodeSvg = nodes.map(n=>{
    const p = pos.get(n.id) || {x:50,y:50};
    const r = n.id === rootId ? 18 : 13;
    const label = (n.label || n.value || n.id).slice(0, 26);
    return `<g class="node" data-id="${esc(n.id)}">
      <circle cx="${p.x}" cy="${p.y}" r="${r}" fill="${colorFor(n.type)}"></circle>
      <text x="${p.x + r + 4}" y="${p.y + 4}">${esc(label)}</text>
    </g>`;
  }).join('');
  $('svg').innerHTML = edgeSvg + nodeSvg;
  $('svg').querySelectorAll('.node').forEach(g=>{
    g.addEventListener('click', ()=>{
      const id = g.getAttribute('data-id');
      const node = nodes.find(n => n.id === id);
      if (node) showNodeDetail(node);
      $('entityId').value = id;
      $('username').value = '';
      $('caseId').value = '';
      loadSubgraph();
    });
  });

  $('meta').textContent = `root=${data.root_id || '?'} nodes=${nodes.length} edges=${edges.length} evidence=${(data.evidence||[]).length}`;
  const root = nodes.find(n => n.id === rootId) || nodes[0];
  if (root) showNodeDetail(root);
  $('nodesBody').innerHTML = nodes.map(n => `
    <tr>
      <td><span class="pill">${esc(n.type)}</span></td>
      <td>${esc(n.label||'')}</td>
      <td>${esc(n.value||'')}</td>
      <td class="muted" style="word-break:break-all">${esc(n.id)}</td>
      <td><button type="button" data-open-node="${esc(n.id)}" style="margin:0;padding:4px 6px;width:auto">open</button></td>
    </tr>`).join('') || '<tr><td colspan="5" class="muted">No nodes.</td></tr>';
  $('nodesBody').querySelectorAll('button[data-open-node]').forEach(btn => {
    btn.addEventListener('click', () => {
      const id = btn.getAttribute('data-open-node') || '';
      const node = nodes.find(n => n.id === id);
      if (node) showNodeDetail(node);
      $('entityId').value = id;
      $('username').value = '';
      $('caseId').value = '';
      loadSubgraph();
    });
  });
  const ev = data.evidence || [];
  $('evidenceBody').innerHTML = ev.map(e => `
    <tr>
      <td class="muted">${esc((e.observed_at||'').slice(0,19))}</td>
      <td><span class="pill">${esc(e.kind||'')}</span></td>
      <td>${esc(e.summary||'')}</td>
    </tr>`).join('') || '<tr><td colspan="3" class="muted">No evidence.</td></tr>';
}

function showNodeDetail(node){
  if (!node) {
    $('nodeDetail').textContent = 'Click a node to inspect it.';
    return;
  }
  const props = node.properties && Object.keys(node.properties).length
    ? JSON.stringify(node.properties, null, 2)
    : '{}';
  $('nodeDetail').textContent =
    `type: ${node.type || ''}\nlabel: ${node.label || ''}\nvalue: ${node.value || ''}\nid: ${node.id || ''}\nfirst_seen: ${node.first_seen || ''}\nlast_seen: ${node.last_seen || ''}\nproperties: ${props}`;
}

async function renderMembers(caseId){
  if (!caseId) {
    $('membersMeta').textContent = '';
    $('membersBody').innerHTML = '<tr><td colspan="5" class="muted">Select a case to see members.</td></tr>';
    return;
  }
  const data = await api('/api/case-members?case=' + encodeURIComponent(caseId) + '&limit=200');
  const items = data.items || [];
  $('membersMeta').textContent = `case=${caseId} members=${items.length}`;
  $('membersBody').innerHTML = items.map(n => `
    <tr>
      <td><span class="pill">${esc(n.type)}</span></td>
      <td>${esc(n.label||'')}</td>
      <td>${esc(n.value||'')}</td>
      <td class="muted" style="word-break:break-all">${esc(n.id)}</td>
      <td style="white-space:nowrap">
        <button type="button" data-open-member="${esc(n.id)}" style="margin:0;padding:4px 6px;width:auto">open</button>
        <button type="button" data-detach-member="${esc(n.id)}" style="margin:0 0 0 4px;padding:4px 6px;width:auto;background:#2a1d1d;border-color:#5a3333">detach</button>
      </td>
    </tr>`).join('') || '<tr><td colspan="5" class="muted">No members.</td></tr>';
  $('membersBody').querySelectorAll('button[data-open-member]').forEach(btn => {
    btn.addEventListener('click', () => {
      $('entityId').value = btn.getAttribute('data-open-member') || '';
      $('username').value = '';
      $('caseId').value = '';
      loadSubgraph();
    });
  });
  $('membersBody').querySelectorAll('button[data-detach-member]').forEach(btn => {
    btn.addEventListener('click', async () => {
      const entityId = btn.getAttribute('data-detach-member') || '';
      if (!caseId || !entityId) return;
      $('err').textContent = '';
      try {
        await api(`/api/case-members/remove?case=${encodeURIComponent(caseId)}&entity=${encodeURIComponent(entityId)}`);
        await renderMembers(caseId);
        await loadSubgraph();
        await loadStats();
      } catch (e) {
        $('err').textContent = String(e.message || e);
      }
    });
  });
}

async function loadCorrelation(){
  const data = await api('/api/correlate?limit=50');
  const items = data.items || [];
  $('correlationBody').innerHTML = items.map(r => `
    <tr>
      <td><strong>${esc(r.score)}</strong></td>
      <td><span class="pill">${esc(r.level)}</span></td>
      <td>${esc(r.username)}</td>
      <td>${esc(r.profiles)}</td>
      <td>${esc(r.providers)}</td>
      <td>${esc((r.categories || []).join(', '))}</td>
      <td class="muted">${esc((r.domains || []).join(', '))}</td>
    </tr>`).join('') || '<tr><td colspan="7" class="muted">No correlated usernames yet.</td></tr>';
}

async function loadSubgraph(){
  $('err').textContent = '';
  try {
    const username = $('username').value.trim();
    const caseId = $('caseId').value.trim();
    const entityId = $('entityId').value.trim();
    const depth = $('depth').value || '2';
    const limit = $('limit').value || '300';
    const p = new URLSearchParams();
    if (entityId) p.set('id', entityId);
    else if (caseId) p.set('case', caseId);
    else if (username) p.set('username', username);
    else throw new Error('Provide username, case id, or entity id.');
    p.set('depth', depth);
    p.set('limit', limit);
    const data = await api('/api/subgraph?' + p.toString());
    renderGraph(data);
    if (caseId) await renderMembers(caseId); else await renderMembers('');
  } catch (e) {
    $('err').textContent = String(e.message || e);
  }
}

$('loadBtn').addEventListener('click', loadSubgraph);
$('correlateBtn').addEventListener('click', ()=>loadCorrelation().catch(e=>$('err').textContent=String(e.message||e)));
$('searchBtn').addEventListener('click', searchEntities);
$('entitySearch').addEventListener('keydown', (e)=>{ if (e.key === 'Enter') { e.preventDefault(); searchEntities(); } });
$('refreshStatsBtn').addEventListener('click', ()=>Promise.all([loadStats(), loadCases()]).catch(e=>$('err').textContent=String(e.message||e)));
$('loadCaseBtn').addEventListener('click', ()=>{
  const id = $('caseSelect').value;
  $('caseId').value = id;
  $('entityId').value = '';
  $('username').value = '';
  if (id) loadSubgraph(); else renderMembers('').catch(e=>$('err').textContent=String(e.message||e));
});
Promise.all([loadStats(), loadCases(), loadCorrelation()]).then(()=>renderMembers('')).catch(e=>$('err').textContent=String(e.message||e));
</script>
</body>
</html>"""


def make_handler(api: GraphApi):
    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, ensure_ascii=False, default=_json_default).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _q(self, key: str, default: str | None = None) -> str | None:
            qs = parse_qs(urlparse(self.path).query)
            vals = qs.get(key)
            return vals[0] if vals else default

        def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
            return

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            try:
                if path == "/api/health":
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return
                if path == "/api/graph/stats":
                    self._send_json(HTTPStatus.OK, api.stats())
                    return
                if path == "/api/entities":
                    etype = self._q("type")
                    search = self._q("search") or self._q("q")
                    limit = int(self._q("limit", "200") or "200")
                    self._send_json(
                        HTTPStatus.OK,
                        {"items": api.entities(entity_type=etype, search=search, limit=limit)},
                    )
                    return
                if path == "/api/entity":
                    item = api.entity(self._q("id", "") or "")
                    if item is None:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
                        return
                    self._send_json(HTTPStatus.OK, item)
                    return
                if path == "/api/subgraph":
                    data = api.subgraph(
                        root_id=self._q("root_id") or self._q("id"),
                        username=self._q("username"),
                        case_id=self._q("case") or self._q("case_id"),
                        depth=int(self._q("depth", "2") or "2"),
                        limit=int(self._q("limit", "500") or "500"),
                    )
                    self._send_json(HTTPStatus.OK, data)
                    return
                if path == "/api/evidence":
                    items = api.evidence(
                        subject_id=self._q("subject_id") or self._q("subject"),
                        username=self._q("username"),
                        limit=int(self._q("limit", "200") or "200"),
                    )
                    self._send_json(HTTPStatus.OK, {"items": items})
                    return
                if path == "/api/cases":
                    self._send_json(
                        HTTPStatus.OK,
                        {"items": api.cases(limit=int(self._q("limit", "200") or "200"))},
                    )
                    return
                if path == "/api/case-members":
                    case_id = self._q("case") or self._q("case_id") or self._q("id")
                    if not case_id:
                        raise ValueError("case is required")
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "case_id": case_id,
                            "items": api.case_members(
                                case_id=case_id,
                                limit=int(self._q("limit", "200") or "200"),
                            ),
                        },
                    )
                    return
                if path == "/api/case-members/remove":
                    case_id = self._q("case") or self._q("case_id")
                    entity_id = self._q("entity") or self._q("entity_id")
                    if not case_id or not entity_id:
                        raise ValueError("case and entity are required")
                    removed = api.detach_case_member(case_id=case_id, entity_id=entity_id)
                    if removed <= 0:
                        self._send_json(
                            HTTPStatus.NOT_FOUND,
                            {"error": "not_found", "detail": "No case membership edge found"},
                        )
                        return
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "case_id": case_id,
                            "entity_id": entity_id,
                            "removed": removed,
                        },
                    )
                    return
                if path == "/api/correlate":
                    items = api.correlate(
                        username=self._q("username"),
                        limit=int(self._q("limit", "50") or "50"),
                        min_score=int(self._q("min_score", "0") or "0"),
                    )
                    self._send_json(HTTPStatus.OK, {"items": items})
                    return
                if path == "/api/transforms":
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "items": api.transforms(
                                search=self._q("search"),
                                limit=int(self._q("limit", "500") or "500"),
                            )
                        },
                    )
                    return
                if path == "/ui":
                    body = GRAPH_UI_HTML.encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if path == "/":
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "name": "unforgotten-graph-api",
                            "ok": True,
                            "endpoints": [
                                "/ui",
                                "/api/health",
                                "/api/graph/stats",
                                "/api/entities?type=username&search=alice&limit=200",
                                "/api/entity?id=<id>",
                                "/api/subgraph?username=alice&depth=2",
                                "/api/evidence?username=alice",
                                "/api/cases",
                                "/api/case-members?case=<case_id>",
                                "/api/case-members/remove?case=<case_id>&entity=<entity_id>",
                                "/api/correlate?limit=50&min_score=0",
                                "/api/transforms?search=github",
                            ],
                        },
                    )
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found", "path": path})
            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found", "id": str(exc)})
            except ValueError as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, {"error": "bad_request", "detail": str(exc)}
                )
            except Exception as exc:  # noqa: BLE001
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": "internal_error", "detail": str(exc)},
                )

    return Handler


def serve_graph_api(
    *, host: str = "127.0.0.1", port: int = 8787, store: GraphStore | None = None
) -> ThreadingHTTPServer:
    api = GraphApi(store=store)
    server = ThreadingHTTPServer((host, port), make_handler(api))
    return server
