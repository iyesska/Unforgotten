"""Self-contained HTML/CSS/JS UI served by the local graph API."""

GRAPH_UI_HTML = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Unforgotten Graph</title>
  <style>
    :root { --bg:#0f1115; --panel:#171a21; --line:#2a2f3a; --text:#e7e7e2; --muted:#a7adb7; --accent:#8fd3a8; --warn:#f2c078; --hot:#8fd3a8; }
    * { box-sizing: border-box; }
    body { margin:0; font:14px/1.4 ui-sans-serif, system-ui, sans-serif; background:var(--bg); color:var(--text); }
    header { padding:16px 20px; border-bottom:1px solid var(--line); display:flex; gap:16px; align-items:baseline; flex-wrap:wrap; }
    h1 { margin:0; font-size:18px; }
    .muted { color:var(--muted); }
    main { padding:16px 20px; display:grid; gap:16px; grid-template-columns: 320px 1fr; }
    .panel { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:14px; }
    label { display:block; margin:10px 0 4px; color:var(--muted); font-size:12px; }
    input, select, button { width:100%; padding:9px 10px; border-radius:8px; border:1px solid var(--line); background:#10131a; color:var(--text); font:inherit; }
    button { cursor:pointer; background:#1f2a24; border-color:#355242; margin-top:10px; }
    button:hover:not(:disabled) { background:#26352d; }
    button:disabled { opacity:.45; cursor:default; }
    .row { display:flex; gap:8px; }
    .row > * { flex:1; }
    .stats { display:grid; grid-template-columns: repeat(2, minmax(0,1fr)); gap:8px; margin-top:10px; }
    .stat { padding:8px; border:1px solid var(--line); border-radius:8px; background:#11141b; }
    .stat .k { color:var(--muted); font-size:11px; }
    .stat .v { font-size:18px; margin-top:2px; }
    .toolbar { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-bottom:8px; }
    .toolbar input, .toolbar select { width:auto; flex:1 1 150px; padding:6px 8px; margin:0; }
    .toolbar button { width:auto; margin:0; padding:6px 10px; white-space:nowrap; }
    .toolbar .spacer { flex:1 1 8px; }
    .toolbar label.check { display:flex; align-items:center; gap:5px; margin:0; white-space:nowrap; }
    .toolbar label.check input { flex:0 0 auto; width:auto; }
    .chips { display:flex; gap:6px; flex-wrap:wrap; margin-bottom:8px; }
    .chip { display:inline-flex; align-items:center; gap:5px; padding:3px 8px; border-radius:999px; border:1px solid var(--line); background:#11141b; font-size:11px; color:var(--text); cursor:pointer; user-select:none; }
    .chip input { width:auto; margin:0; padding:0; }
    .chip .dot { width:9px; height:9px; border-radius:50%; display:inline-block; }
    .legend { display:flex; gap:10px; flex-wrap:wrap; margin-top:8px; font-size:11px; color:var(--muted); }
    .legend .item { display:inline-flex; align-items:center; gap:4px; }
    .legend .dot { width:9px; height:9px; border-radius:50%; display:inline-block; }
    #graphWrap { min-height:420px; }
    svg { width:100%; height:600px; background:#0c0f14; border:1px solid var(--line); border-radius:8px; display:block; cursor:grab; touch-action:none; }
    svg.panning { cursor:grabbing; }
    .node { cursor:pointer; }
    .node circle { stroke:#0c0f14; stroke-width:1.5px; }
    .node:hover circle { stroke:#ffffff; stroke-opacity:.75; }
    .node.selected circle { stroke:#ffffff; stroke-width:3px; }
    .node.match circle { stroke:var(--warn); stroke-width:2.5px; }
    .node text { font-size:11px; fill:#d7dbe2; pointer-events:none; }
    .node.selected text { fill:#ffffff; font-weight:600; }
    .edgeGroup .edge { stroke:#556070; stroke-opacity:.85; }
    .edgeGroup .edge.hot { stroke:var(--hot); stroke-opacity:1; }
    .edgeGroup .edgeLabel { font-size:10px; fill:#8c94a1; pointer-events:none; }
    table { width:100%; border-collapse:collapse; font-size:12px; }
    th, td { padding:7px 6px; border-bottom:1px solid var(--line); text-align:left; vertical-align:top; }
    th { color:var(--muted); font-weight:600; }
    .pill { display:inline-block; padding:2px 7px; border-radius:999px; background:#18202a; border:1px solid #2d3947; color:#b9d7ff; font-size:11px; }
    .err { color:#ffb3b3; white-space:pre-wrap; margin-top:10px; }
    .two { display:grid; grid-template-columns: 1.2fr .8fr; gap:16px; }
    details summary { cursor:pointer; color:var(--muted); font-size:12px; margin-bottom:6px; }
    .pathbar { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
    .pathbar input:not([type=checkbox]) { flex:1 1 190px; width:auto; margin:0; padding:6px 8px; }
    .pathbar label.check { display:flex; align-items:center; gap:5px; margin:0; white-space:nowrap; }
    .pathbar label.check input { width:auto; }
    .pathbar button { width:auto; margin:0; padding:6px 10px; white-space:nowrap; }
    .pathbar strong { flex:0 0 auto; }
    .editrow { display:flex; gap:6px; align-items:center; margin-top:8px; }
    .editrow > * { min-width:0; }
    .editrow input, .editrow select { flex:1 1 auto; margin:0; padding:6px 8px; }
    .editrow button { width:auto; margin:0; padding:6px 10px; white-space:nowrap; }
    @media (max-width: 980px) { main, .two { grid-template-columns: 1fr; } svg { height:440px; } }
  </style>
</head>
<body>
  <header>
    <h1>Unforgotten graph</h1>
    <span class="muted">local view + editor over graph.db</span>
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
      <label style="margin-top:14px;">Search graph (entities, evidence, edges)</label>
      <input id="entitySearch" placeholder="search text..." />
      <div class="row">
        <select id="searchType">
          <option value="">any type</option>
          <option value="username">username</option>
          <option value="profile">profile</option>
          <option value="domain">domain</option>
          <option value="case">case</option>
          <option value="provider">provider</option>
          <option value="email">email</option>
          <option value="url">url</option>
          <option value="ip">ip</option>
          <option value="person">person</option>
          <option value="source">source</option>
        </select>
        <button id="searchBtn" type="button" style="margin-top:0">Search</button>
      </div>
      <div style="overflow:auto; max-height:220px; margin-top:8px; border:1px solid var(--line); border-radius:8px;">
        <table>
          <thead><tr><th>kind</th><th>match</th><th>detail</th><th></th></tr></thead>
          <tbody id="searchBody"><tr><td colspan="4" class="muted">No search yet.</td></tr></tbody>
        </table>
      </div>
      <details style="margin-top:14px;">
        <summary>Create entity</summary>
        <label>Type</label>
        <select id="newEntityType">
          <option value="username">username</option>
          <option value="profile">profile</option>
          <option value="domain">domain</option>
          <option value="url">url</option>
          <option value="email">email</option>
          <option value="ip">ip</option>
          <option value="provider">provider</option>
          <option value="person">person</option>
          <option value="source">source</option>
        </select>
        <label>Value</label>
        <input id="newEntityValue" placeholder="alice or https://..." />
        <label>Label (optional)</label>
        <input id="newEntityLabel" placeholder="defaults to the value" />
        <label>Properties JSON (optional)</label>
        <input id="newEntityProps" placeholder='{"note": "..."}' />
        <button id="createEntityBtn" type="button">Create entity</button>
      </details>
      <label style="margin-top:14px;">Cases</label>
      <select id="caseSelect"></select>
      <button id="loadCaseBtn" type="button">Open selected case</button>
      <label style="margin-top:10px;">New case</label>
      <input id="newCaseName" placeholder="case name" />
      <input id="newCaseDesc" placeholder="description (optional)" style="margin-top:6px;" />
      <button id="createCaseBtn" type="button">Create case</button>
      <details style="margin-top:14px;">
        <summary>Transforms</summary>
        <input id="transformsSearch" placeholder="filter transforms..." />
        <div style="overflow:auto; max-height:190px; margin-top:8px; border:1px solid var(--line); border-radius:8px;">
          <table>
            <thead><tr><th>transform</th><th>provider</th><th>category</th></tr></thead>
            <tbody id="transformsBody"><tr><td colspan="3" class="muted">Loading...</td></tr></tbody>
          </table>
        </div>
      </details>
    </section>

    <section class="panel" id="graphWrap">
      <div class="row" style="align-items:center; margin-bottom:8px;">
        <div><strong>Subgraph</strong> <span id="meta" class="muted"></span></div>
      </div>
      <div class="toolbar">
        <input id="nodeSearch" placeholder="filter nodes in view (label, value, id, type)..." />
        <select id="edgeFilter" title="Edge type filter"></select>
        <label class="check"><input type="checkbox" id="toggleEdgeLabels" checked /> edge labels</label>
        <span class="spacer"></span>
        <button id="zoomOut" type="button" title="Zoom out (-)">-</button>
        <button id="zoomIn" type="button" title="Zoom in (+)">+</button>
        <button id="zoomReset" type="button" title="Reset view (0)">Reset</button>
        <button id="saveLayoutBtn" type="button" title="Save node positions and view for this root in this browser">Save layout</button>
        <button id="clearLayoutBtn" type="button" title="Forget the saved layout and re-run automatic layout">Clear layout</button>
        <button id="exportLayoutBtn" type="button" title="Download this layout as JSON">Export layout</button>
        <button id="importLayoutBtn" type="button" title="Load node positions from a layout JSON file">Import layout</button>
        <input id="layoutFile" type="file" accept="application/json,.json" style="display:none" />
        <input id="layoutName" placeholder="layout name" style="width:130px;" title="Name for a shared layout on the graph server" />
        <button id="saveSharedLayoutBtn" type="button" title="Save this layout on the graph server so other browsers can load it">Save shared</button>
        <select id="sharedLayoutSelect" title="Shared layouts saved on the graph server"><option value="">shared layouts...</option></select>
        <button id="loadSharedLayoutBtn" type="button" title="Load the selected shared layout">Load shared</button>
        <button id="deleteSharedLayoutBtn" type="button" title="Delete the selected shared layout from the graph server">Delete shared</button>
        <span id="layoutStatus" class="muted"></span>
        <button id="exportSvgBtn" type="button" title="Download current view as SVG">Export SVG</button>
        <button id="exportJsonBtn" type="button" title="Download current subgraph as JSON">Export JSON</button>
      </div>
      <div id="typeFilter" class="chips"></div>
      <svg id="svg" viewBox="0 0 1200 760" preserveAspectRatio="xMidYMid meet"><g id="viewport"></g></svg>
      <div class="legend" id="legend"></div>
      <div class="muted" style="margin-top:6px; font-size:12px;">
        Drag background to pan, wheel to zoom, drag a node to reposition it. Click a node to focus its neighborhood; double-click to pivot.
      </div>
    </section>

    <section class="panel" style="grid-column:1 / -1;">
      <div class="pathbar" style="margin-bottom:8px;">
        <strong>Shortest path</strong>
        <input id="pathFrom" placeholder="from: username, value, or entity id" />
        <input id="pathTo" placeholder="to: username, value, or entity id" />
        <label class="check"><input type="checkbox" id="pathDirected" /> directed</label>
        <button id="findPathBtn" type="button">Find path</button>
      </div>
      <div id="pathMeta" class="muted"></div>
      <div id="pathResult" style="overflow:auto; margin-top:8px;"></div>
    </section>

    <section class="panel" style="grid-column:1 / -1;">
      <div class="toolbar" style="margin-bottom:8px;">
        <strong style="flex:0 0 auto">Evidence timeline</strong>
        <input id="timelineUser" placeholder="username filter (optional)" />
        <input id="timelineCase" placeholder="case id filter (optional)" />
        <input id="timelineKind" placeholder="kind filter (e.g. username_probe)" />
        <button id="timelineBtn" type="button">Load timeline</button>
      </div>
      <div id="timelineMeta" class="muted"></div>
      <div style="overflow:auto; max-height:300px; margin-top:8px;">
        <table>
          <thead><tr><th>when</th><th>subject</th><th>kind</th><th>summary</th><th>source</th></tr></thead>
          <tbody id="timelineBody"><tr><td colspan="5" class="muted">Load a subgraph or press Load timeline.</td></tr></tbody>
        </table>
      </div>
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
        <div class="row">
          <button id="pivotBtn" type="button" disabled>Pivot from selected node</button>
          <button id="clearSelBtn" type="button" disabled>Clear selection</button>
        </div>
        <div id="nodeDetail" class="muted" style="margin:8px 0 10px; white-space:pre-wrap;">Click a node to inspect it. Double-click a node to pivot the subgraph there.</div>
        <div class="editrow">
          <select id="attachCaseSelect" title="Case to attach the selected node to"></select>
          <button id="attachCaseBtn" type="button" disabled>Add selected node to case</button>
        </div>
        <div class="editrow">
          <input id="mergeDuplicate" placeholder="duplicate id or value to merge into selected node" />
          <button id="mergeBtn" type="button" disabled>Merge into selected</button>
        </div>
        <div id="editMeta" class="muted" style="margin-top:6px;"></div>
        <strong>Evidence</strong> <span id="evidenceMeta" class="muted"></span>
        <div style="overflow:auto; max-height:240px; margin-top:8px;">
          <table>
            <thead><tr><th>when</th><th>kind</th><th>summary</th><th>actions</th></tr></thead>
            <tbody id="evidenceBody"></tbody>
          </table>
        </div>
        <details style="margin-top:10px;">
          <summary>Add evidence / note</summary>
          <label>Subject (defaults to selected node)</label>
          <input id="evSubject" placeholder="entity id, value, or case label" />
          <div class="row">
            <div>
              <label>Kind</label>
              <input id="evKind" value="note" />
            </div>
            <div>
              <label>Source</label>
              <input id="evSource" value="analyst" />
            </div>
          </div>
          <label>Summary</label>
          <input id="evSummary" placeholder="what was observed..." />
          <button id="addEvidenceBtn" type="button">Add evidence</button>
        </details>
        <details id="editEvidenceBox" style="margin-top:10px; display:none;">
          <summary>Edit evidence <span id="editEvId" class="muted"></span></summary>
          <div class="row">
            <div>
              <label>Kind</label>
              <input id="editEvKind" />
            </div>
            <div>
              <label>Source</label>
              <input id="editEvSource" />
            </div>
          </div>
          <label>Summary</label>
          <input id="editEvSummary" />
          <button id="saveEvidenceBtn" type="button">Save evidence</button>
          <button id="cancelEvidenceBtn" type="button">Cancel</button>
        </details>
      </div>
    </section>

    <section class="panel" style="grid-column:1 / -1;">
      <div class="row" style="align-items:center; margin-bottom:8px;">
        <strong style="flex:0 0 auto">Case members</strong>
        <span id="membersMeta" class="muted" style="flex:1 1 auto"></span>
        <button id="casePackBtn" type="button" style="margin:0;width:auto" disabled>Download case pack (zip)</button>
      </div>
      <div id="caseSummary" class="muted" style="margin-bottom:8px;"></div>
      <div style="overflow:auto; max-height:260px;">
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

    <section class="panel" style="grid-column:1 / -1;">
      <div class="row" style="align-items:center; margin-bottom:8px;">
        <strong style="flex:0 0 auto">Watchlist</strong>
        <span id="watchMeta" class="muted" style="flex:1 1 auto"></span>
        <button id="watchRefreshBtn" type="button" style="margin:0;width:auto">Refresh</button>
      </div>
      <div class="editrow" style="margin-top:0;">
        <input id="watchUser" placeholder="username to watch" />
        <input id="watchPlatforms" placeholder="platforms (optional, comma-separated)" />
        <input id="watchHours" type="number" min="0.1" step="0.5" value="6" title="Interval in hours" style="max-width:110px;" />
        <button id="watchAddBtn" type="button">Add / update watch</button>
      </div>
      <div id="watchError" class="err"></div>
      <div style="overflow:auto; max-height:260px; margin-top:8px;">
        <table>
          <thead><tr><th>username</th><th>interval</th><th>found</th><th>last run</th><th>status</th><th></th></tr></thead>
          <tbody id="watchBody"><tr><td colspan="6" class="muted">No watches loaded.</td></tr></tbody>
        </table>
      </div>
      <strong style="display:block; margin-top:12px;">Recent watch runs</strong>
      <div style="overflow:auto; max-height:220px; margin-top:6px;">
        <table>
          <thead><tr><th>when</th><th>username</th><th>found</th><th>changes</th><th>status</th></tr></thead>
          <tbody id="watchHistoryBody"><tr><td colspan="5" class="muted">No watch runs recorded.</td></tr></tbody>
        </table>
      </div>
    </section>
  </main>

<script>
const $ = (id) => document.getElementById(id);
const W = 1200, H = 760;
const COLORS = {
  username:'#8fd3a8', profile:'#7cc7ff', provider:'#f2c078', domain:'#d7a6ff',
  url:'#ffb3b3', case:'#ffd37a', image:'#9ad1d4', email:'#c7f464'
};
const SVG_EXPORT_STYLE = `
  .edgeGroup .edge { stroke:#556070; stroke-opacity:.85; fill:none; }
  .edgeGroup .edge.hot { stroke:#8fd3a8; stroke-opacity:1; }
  .edgeGroup .edgeLabel { font-size:10px; fill:#8c94a1; }
  .node circle { stroke:#0c0f14; stroke-width:1.5px; }
  .node.selected circle { stroke:#ffffff; stroke-width:3px; }
  .node.match circle { stroke:#f2c078; stroke-width:2.5px; }
  .node text { font-size:11px; fill:#d7dbe2; }
  .node.selected text { fill:#ffffff; font-weight:600; }
`;
const state = {
  data: { nodes: [], edges: [], evidence: [], root_id: null },
  pos: new Map(),
  degree: new Map(),
  selected: null,
  hiddenTypes: new Set(),
  edgeType: '',
  search: '',
  edgeLabels: true,
  view: { x: 0, y: 0, k: 1 },
  drag: null,
  pan: null,
  suppressClick: false,
  transforms: [],
  memberCase: '',
};

function esc(s){ return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function clamp(v, lo, hi){ return Math.max(lo, Math.min(hi, v)); }
function colorFor(type){ return COLORS[type] || '#b8c2cc'; }

async function api(path){
  const r = await fetch(path);
  const txt = await r.text();
  let data = null;
  try { data = txt ? JSON.parse(txt) : null; } catch { data = {raw: txt}; }
  if (!r.ok) throw new Error((data && (data.detail || data.error)) || ('HTTP ' + r.status));
  return data;
}

async function postJson(path, body){
  const r = await fetch(path, {
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body: JSON.stringify(body),
  });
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
  const prevCase = $('caseSelect').value || '';
  const prevAttach = $('attachCaseSelect').value || '';
  const labelOf = (c) => `${esc(c.label || c.id)} (${esc(c.member_count ?? 0)})`;
  $('caseSelect').innerHTML = ['<option value="">(select a case)</option>']
    .concat(items.map(c => `<option value="${esc(c.id)}">${labelOf(c)}</option>`)).join('');
  if (prevCase && items.some(c => c.id === prevCase)) $('caseSelect').value = prevCase;
  $('attachCaseSelect').innerHTML = items.length
    ? items.map(c => `<option value="${esc(c.id)}">${labelOf(c)}</option>`).join('')
    : '<option value="">(no cases yet)</option>';
  if (prevAttach && items.some(c => c.id === prevAttach)) $('attachCaseSelect').value = prevAttach;
  syncEditButtons();
  return items;
}

function syncEditButtons(){
  const hasSel = !!(state.selected && (state.data.nodes || []).some(n => n.id === state.selected));
  const hasCase = !!($('attachCaseSelect').value || '');
  $('attachCaseBtn').disabled = !(hasSel && hasCase);
  $('mergeBtn').disabled = !hasSel;
}

async function createCase(){
  $('err').textContent = '';
  const name = ($('newCaseName').value || '').trim();
  if (!name) { $('err').textContent = 'Case name is required.'; return; }
  try {
    const data = await postJson('/api/cases', {name, description: ($('newCaseDesc').value || '').trim()});
    const created = data.case || {};
    $('newCaseName').value = '';
    $('newCaseDesc').value = '';
    $('editMeta').textContent = 'Created case ' + (created.id || '');
    await loadCases();
    if (created.id) {
      $('caseSelect').value = created.id;
      $('attachCaseSelect').value = created.id;
    }
    syncEditButtons();
    await loadStats();
  } catch (e) {
    $('err').textContent = String(e.message || e);
  }
}

async function createEntity(){
  $('err').textContent = '';
  const type = $('newEntityType').value;
  const value = ($('newEntityValue').value || '').trim();
  if (!value) { $('err').textContent = 'Entity value is required.'; return; }
  let props = {};
  const rawProps = ($('newEntityProps').value || '').trim();
  if (rawProps) {
    try { props = JSON.parse(rawProps); } catch { $('err').textContent = 'Properties must be valid JSON.'; return; }
    if (!props || Array.isArray(props) || typeof props !== 'object') {
      $('err').textContent = 'Properties must be a JSON object.';
      return;
    }
  }
  const payload = {type, value, properties: props};
  const label = ($('newEntityLabel').value || '').trim();
  if (label) payload.label = label;
  try {
    const data = await postJson('/api/entities', payload);
    const entity = data.entity || {};
    $('newEntityValue').value = '';
    $('newEntityLabel').value = '';
    $('newEntityProps').value = '';
    $('editMeta').textContent = 'Created entity ' + (entity.id || '');
    await loadStats();
    if (entity.id) {
      $('entityId').value = entity.id;
      $('username').value = '';
      $('caseId').value = '';
      await loadSubgraph();
    }
  } catch (e) {
    $('err').textContent = String(e.message || e);
  }
}

async function attachSelectedToCase(){
  $('err').textContent = '';
  const nodeId = state.selected;
  const caseId = $('attachCaseSelect').value || '';
  if (!nodeId) { $('err').textContent = 'Select a node first.'; return; }
  if (!caseId) { $('err').textContent = 'Pick a case first (create one if needed).'; return; }
  try {
    await postJson('/api/case-members', {case_id: caseId, entity_id: nodeId});
    $('editMeta').textContent = `Attached ${nodeId} to ${caseId}.`;
    await loadCases();
    $('attachCaseSelect').value = caseId;
    syncEditButtons();
    await loadStats();
    if (($('caseId').value || '').trim() === caseId) await renderMembers(caseId);
  } catch (e) {
    $('err').textContent = String(e.message || e);
  }
}

async function mergeDuplicate(){
  $('err').textContent = '';
  const primary = state.selected;
  const duplicateRaw = ($('mergeDuplicate').value || '').trim();
  if (!primary) { $('err').textContent = 'Select the primary node first.'; return; }
  if (!duplicateRaw) { $('err').textContent = 'Enter the duplicate entity id or value.'; return; }
  const ok = window.confirm(`Merge "${duplicateRaw}" into selected node ${primary}?\nEdges and evidence move to the primary; the duplicate node is deleted.`);
  if (!ok) return;
  try {
    const data = await postJson('/api/merge', {primary_id: primary, duplicate_id: duplicateRaw});
    const primaryId = (data.primary && data.primary.id) || primary;
    $('mergeDuplicate').value = '';
    $('editMeta').textContent = `Merged ${data.merged_id} into ${primaryId}: ${data.edges_moved} edge(s) moved, ${data.edges_dropped} dropped, ${data.evidence_moved} evidence item(s) moved.`;
    if (($('entityId').value || '').trim() === data.merged_id) $('entityId').value = primaryId;
    await loadStats();
    await loadCases();
    await loadSubgraph();
  } catch (e) {
    $('err').textContent = String(e.message || e);
  }
}

async function searchEntities(){
  $('err').textContent = '';
  try {
    const q = $('entitySearch').value.trim();
    const type = $('searchType').value;
    if (!q) {
      $('searchBody').innerHTML = '<tr><td colspan="4" class="muted">Type something to search.</td></tr>';
      return;
    }
    const p = new URLSearchParams();
    p.set('q', q);
    if (type) p.set('type', type);
    p.set('limit', '25');
    const data = await api('/api/search?' + p.toString());
    const rows = [];
    const openBtn = (id) => `<button type="button" data-open="${esc(id)}" style="margin:0;padding:4px 6px;width:auto">open</button>`;
    for (const n of (data.entities || [])) {
      rows.push(`<tr>
        <td><span class="pill">${esc(n.type)}</span></td>
        <td title="${esc(n.value || '')}">${esc((n.label || n.value || n.id).slice(0, 40))}</td>
        <td class="muted">${esc((n.value || n.id).slice(0, 48))}</td>
        <td>${openBtn(n.id)}</td>
      </tr>`);
    }
    for (const ev of (data.evidence || [])) {
      const target = ev.subject_id || '';
      rows.push(`<tr>
        <td><span class="pill">evidence</span></td>
        <td title="${esc(ev.summary || '')}">${esc((ev.summary || '').slice(0, 60))}</td>
        <td class="muted">${esc(ev.subject_label || target)} &middot; ${esc(ev.kind || '')}</td>
        <td>${target ? openBtn(target) : ''}</td>
      </tr>`);
    }
    for (const edge of (data.edges || [])) {
      const target = edge.source_id || '';
      const text = `${edge.source_label || edge.source_id} \u2192 ${edge.target_label || edge.target_id}`;
      rows.push(`<tr>
        <td><span class="pill">edge</span></td>
        <td title="${esc(text)}">${esc(text.slice(0, 60))}</td>
        <td class="muted">${esc(edge.type || '')}</td>
        <td>${target ? openBtn(target) : ''}</td>
      </tr>`);
    }
    $('searchBody').innerHTML = rows.join('') || '<tr><td colspan="4" class="muted">No matches.</td></tr>';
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

async function loadTransforms(){
  try {
    const data = await api('/api/transforms?limit=500');
    state.transforms = data.items || [];
    renderTransforms();
  } catch (e) {
    $('transformsBody').innerHTML = `<tr><td colspan="3" class="muted">${esc(e.message || e)}</td></tr>`;
  }
}

function renderTransforms(){
  const q = ($('transformsSearch').value || '').trim().toLowerCase();
  const items = state.transforms.filter(t => !q ||
    String(t.id || '').toLowerCase().includes(q) ||
    String(t.name || '').toLowerCase().includes(q) ||
    String(t.provider_id || '').toLowerCase().includes(q) ||
    String(t.category || '').toLowerCase().includes(q));
  $('transformsBody').innerHTML = items.slice(0, 300).map(t => `
    <tr>
      <td>${esc(t.name || t.id)}</td>
      <td class="muted">${esc(t.provider_id || '')}</td>
      <td><span class="pill">${esc(t.category || '')}</span></td>
    </tr>`).join('') || '<tr><td colspan="3" class="muted">No transforms match.</td></tr>';
}

function computeDegree(nodes, edges){
  const deg = new Map(nodes.map(n => [n.id, 0]));
  for (const e of edges) {
    if (deg.has(e.source_id)) deg.set(e.source_id, deg.get(e.source_id) + 1);
    if (deg.has(e.target_id)) deg.set(e.target_id, deg.get(e.target_id) + 1);
  }
  return deg;
}

function radiusFor(node, isRoot){
  const d = state.degree.get(node.id) || 0;
  return 9 + Math.min(11, Math.sqrt(d) * 3) + (isRoot ? 4 : 0);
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
  let seed = rootId && byId.has(rootId) ? rootId : null;
  if (!seed && nodes.length) seed = nodes[0].id;
  if (seed) { depth.set(seed, 0); q.push(seed); }
  for (let i=0; i<q.length; i++) {
    const cur = q[i], d = depth.get(cur);
    if (d >= 6) continue;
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
  const cx = W/2, cy = H/2;
  const maxD = Math.max(1, ...levels.keys());
  const rxMax = W/2 - 110, ryMax = H/2 - 70;
  for (const [d, arrRaw] of levels.entries()) {
    const arr = arrRaw.slice().sort((a, b) =>
      String(a.type||'').localeCompare(String(b.type||'')) ||
      String(a.label||a.value||a.id).localeCompare(String(b.label||b.value||b.id)));
    if (d === 0) {
      arr.forEach((n, i) => {
        if (i === 0) pos.set(n.id, {x:cx, y:cy});
        else {
          const a = -Math.PI/2 + i * (Math.PI*2 / Math.max(arr.length, 2));
          pos.set(n.id, {x: cx + 70*Math.cos(a), y: cy + 70*Math.sin(a)});
        }
      });
      continue;
    }
    const rx = 120 + (rxMax - 120) * Math.min(1, d / maxD);
    const ry = 95 + (ryMax - 95) * Math.min(1, d / maxD);
    const step = (Math.PI*2) / Math.max(arr.length, 1);
    arr.forEach((n, i) => {
      const a = -Math.PI/2 + i*step + (d % 2 ? step/2 : 0);
      pos.set(n.id, {x: cx + rx*Math.cos(a), y: cy + ry*Math.sin(a)});
    });
  }
  return pos;
}

const LAYOUT_PREFIX = 'unforgotten.layout.v1.';
function layoutKey(rootId){ return LAYOUT_PREFIX + String(rootId || 'graph'); }

function readLayout(rootId){
  try {
    const raw = localStorage.getItem(layoutKey(rootId));
    if (!raw) return null;
    const obj = JSON.parse(raw);
    return (obj && typeof obj === 'object') ? obj : null;
  } catch (e) { return null; }
}

function restoreLayout(rootId, pos){
  const saved = readLayout(rootId);
  if (!saved || !saved.positions || typeof saved.positions !== 'object') return false;
  let hits = 0;
  for (const [id, p] of Object.entries(saved.positions)) {
    if (!pos.has(id) || !p) continue;
    const x = Number(p.x), y = Number(p.y);
    if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
    pos.set(id, {x: clamp(x, 20, W - 20), y: clamp(y, 20, H - 20)});
    hits++;
  }
  if (!hits) return false;
  const v = saved.view || {};
  const vx = Number(v.x), vy = Number(v.y), vk = Number(v.k);
  if (Number.isFinite(vx) && Number.isFinite(vy) && Number.isFinite(vk)) {
    state.view = {x: vx, y: vy, k: clamp(vk, 0.2, 8)};
  }
  return true;
}

function layoutPayload(){
  if (!state.data || !Array.isArray(state.data.nodes) || !state.data.nodes.length) return null;
  const positions = {};
  for (const n of state.data.nodes) {
    const p = state.pos.get(n.id);
    if (p) positions[n.id] = {x: Math.round(p.x*10)/10, y: Math.round(p.y*10)/10};
  }
  return {
    schema: 'unforgotten.layout/1',
    root_id: state.data.root_id || null,
    positions,
    view: {
      x: Math.round(state.view.x*10)/10,
      y: Math.round(state.view.y*10)/10,
      k: Math.round(state.view.k*1000)/1000,
    },
    savedAt: new Date().toISOString(),
  };
}

function saveLayout(){
  const payload = layoutPayload();
  if (!payload) return;
  try {
    localStorage.setItem(layoutKey(state.data.root_id), JSON.stringify(payload));
    $('layoutStatus').textContent = `layout saved (${Object.keys(payload.positions).length} nodes)`;
  } catch (e) {
    $('layoutStatus').textContent = 'layout not saved (storage unavailable)';
  }
}

function exportLayout(){
  const payload = layoutPayload();
  if (!payload) { $('layoutStatus').textContent = 'nothing to export'; return; }
  const root = String(state.data.root_id || 'graph').replace(/[^A-Za-z0-9._-]+/g, '-');
  download(`unforgotten-layout-${root}.json`, JSON.stringify(payload, null, 2), 'application/json');
  $('layoutStatus').textContent = `layout exported (${Object.keys(payload.positions).length} nodes)`;
}

function applyLayoutObject(obj){
  if (!state.data) throw new Error('load a subgraph first');
  if (!obj || typeof obj !== 'object' || !obj.positions || typeof obj.positions !== 'object') {
    throw new Error('layout has no positions object');
  }
  const known = new Set((state.data.nodes || []).map(n => n.id));
  const positions = {};
  let matched = 0;
  for (const [id, p] of Object.entries(obj.positions)) {
    if (!p) continue;
    const x = Number(p.x), y = Number(p.y);
    if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
    positions[id] = {x: clamp(x, 20, W - 20), y: clamp(y, 20, H - 20)};
    if (known.has(id)) matched++;
  }
  if (!matched) throw new Error('no node ids in this layout match the current subgraph');
  const payload = {
    schema: 'unforgotten.layout/1',
    root_id: state.data.root_id || null,
    positions,
    view: (obj.view && typeof obj.view === 'object') ? obj.view : {},
    savedAt: new Date().toISOString(),
  };
  try { localStorage.setItem(layoutKey(state.data.root_id), JSON.stringify(payload)); } catch (e) {}
  renderGraph(state.data);
  return {matched, total: known.size};
}

async function importLayoutFile(file){
  if (!file) return;
  $('layoutStatus').textContent = '';
  try {
    const text = await file.text();
    const obj = JSON.parse(text);
    if (!obj || typeof obj !== 'object' || !obj.positions || typeof obj.positions !== 'object') {
      throw new Error('layout file has no positions object');
    }
    const result = applyLayoutObject(obj);
    $('layoutStatus').textContent = `layout imported (${result.matched}/${result.total} nodes matched)`;
  } catch (e) {
    $('layoutStatus').textContent = 'layout import failed: ' + String(e.message || e);
  }
}

async function refreshSharedLayouts(selected){
  try {
    const data = await api('/api/layouts');
    const items = (data && data.items) || [];
    const sel = $('sharedLayoutSelect');
    const keep = selected || sel.value || '';
    sel.innerHTML = '<option value="">shared layouts...</option>' + items.map(it =>
      `<option value="${esc(it.name)}">${esc(it.name)} (${esc(it.node_count)} nodes)</option>`).join('');
    if (keep && items.some(it => it.name === keep)) sel.value = keep;
    return items;
  } catch (e) {
    return [];
  }
}

async function saveSharedLayout(){
  const name = ($('layoutName').value || '').trim();
  if (!name) { $('layoutStatus').textContent = 'enter a layout name first'; $('layoutName').focus(); return; }
  const payload = layoutPayload();
  if (!payload) { $('layoutStatus').textContent = 'nothing to save'; return; }
  try {
    const data = await postJson('/api/layouts', {name, layout: payload});
    const savedName = (data && data.layout && data.layout.name) || name;
    await refreshSharedLayouts(savedName);
    $('layoutStatus').textContent = `shared layout saved: ${savedName} (${Object.keys(payload.positions).length} nodes)`;
  } catch (e) {
    $('layoutStatus').textContent = 'shared layout save failed: ' + String(e.message || e);
  }
}

async function loadSharedLayout(){
  const name = $('sharedLayoutSelect').value || ($('layoutName').value || '').trim();
  if (!name) { $('layoutStatus').textContent = 'pick a shared layout first'; return; }
  try {
    const obj = await api('/api/layout?name=' + encodeURIComponent(name));
    const result = applyLayoutObject(obj);
    $('layoutName').value = name;
    $('layoutStatus').textContent = `shared layout loaded: ${name} (${result.matched}/${result.total} nodes matched)`;
  } catch (e) {
    $('layoutStatus').textContent = 'shared layout load failed: ' + String(e.message || e);
  }
}

async function deleteSharedLayout(){
  const name = $('sharedLayoutSelect').value;
  if (!name) { $('layoutStatus').textContent = 'pick a shared layout first'; return; }
  try {
    await postJson('/api/layout/delete', {name});
    await refreshSharedLayouts('');
    $('layoutStatus').textContent = `shared layout deleted: ${name}`;
  } catch (e) {
    $('layoutStatus').textContent = 'shared layout delete failed: ' + String(e.message || e);
  }
}

function clearSavedLayout(){
  if (!state.data) return;
  try { localStorage.removeItem(layoutKey(state.data.root_id)); } catch (e) {}
  $('layoutStatus').textContent = 'layout cleared';
  renderGraph(state.data);
  $('layoutStatus').textContent = 'layout cleared';
}

function svgPoint(ev){
  const svg = $('svg');
  const ctm = svg.getScreenCTM();
  if (!ctm) return {x:0, y:0};
  const pt = svg.createSVGPoint();
  pt.x = ev.clientX; pt.y = ev.clientY;
  return pt.matrixTransform(ctm.inverse());
}

function viewportPoint(ev){
  const ctm = $('viewport').getScreenCTM();
  if (!ctm) return {x:0, y:0};
  const pt = $('svg').createSVGPoint();
  pt.x = ev.clientX; pt.y = ev.clientY;
  return pt.matrixTransform(ctm.inverse());
}

function applyView(){
  const v = state.view;
  $('viewport').setAttribute('transform', `translate(${v.x} ${v.y}) scale(${v.k})`);
  $('zoomReset').textContent = `Reset (${Math.round(v.k*100)}%)`;
}

function zoomAt(px, py, factor){
  const v = state.view;
  const k2 = clamp(v.k * factor, 0.2, 8);
  const f = k2 / v.k;
  v.x = px - (px - v.x) * f;
  v.y = py - (py - v.y) * f;
  v.k = k2;
  applyView();
}
function zoomCenter(factor){ zoomAt(W/2, H/2, factor); }
function resetView(){ state.view = {x:0, y:0, k:1}; applyView(); }

function updateEdgesFor(id){
  $('viewport').querySelectorAll('.edgeGroup').forEach(g => {
    if (g.dataset.source !== id && g.dataset.target !== id) return;
    const a = state.pos.get(g.dataset.source), b = state.pos.get(g.dataset.target);
    if (!a || !b) return;
    const line = g.querySelector('line'), label = g.querySelector('.edgeLabel');
    line.setAttribute('x1', a.x); line.setAttribute('y1', a.y);
    line.setAttribute('x2', b.x); line.setAttribute('y2', b.y);
    label.setAttribute('x', (a.x+b.x)/2); label.setAttribute('y', (a.y+b.y)/2 - 4);
  });
}

function renderGraph(data){
  state.data = data;
  state.selected = null;
  state.search = '';
  $('nodeSearch').value = '';
  const nodes = data.nodes || [];
  const edges = data.edges || [];
  state.degree = computeDegree(nodes, edges);
  state.pos = layout(nodes, edges, data.root_id);
  state.view = {x:0, y:0, k:1};
  const restoredLayout = restoreLayout(data.root_id, state.pos);
  applyView();
  $('layoutStatus').textContent = restoredLayout ? 'saved layout restored' : '';

  const types = Array.from(new Set(nodes.map(n => n.type).filter(Boolean))).sort();
  const counts = {};
  nodes.forEach(n => { counts[n.type] = (counts[n.type] || 0) + 1; });
  $('typeFilter').innerHTML = types.map(t => `
    <label class="chip" title="Show or hide ${esc(t)} nodes">
      <input type="checkbox" data-type="${esc(t)}" ${state.hiddenTypes.has(t) ? '' : 'checked'} />
      <span class="dot" style="background:${colorFor(t)}"></span>${esc(t)} (${counts[t]})
    </label>`).join('');
  $('legend').innerHTML = types.map(t => `
    <span class="item"><span class="dot" style="background:${colorFor(t)}"></span>${esc(t)}</span>`).join('');

  const edgeTypes = Array.from(new Set(edges.map(e => e.type).filter(Boolean))).sort();
  if (!edgeTypes.includes(state.edgeType)) state.edgeType = '';
  $('edgeFilter').innerHTML = '<option value="">all edge types</option>' + edgeTypes.map(t =>
    `<option value="${esc(t)}" ${t === state.edgeType ? 'selected' : ''}>${esc(t)}</option>`).join('');

  const edgeSvg = edges.map(e => {
    const a = state.pos.get(e.source_id), b = state.pos.get(e.target_id);
    if (!a || !b) return '';
    const mx = (a.x+b.x)/2, my = (a.y+b.y)/2;
    return `<g class="edgeGroup" data-edge="${esc(e.id)}" data-source="${esc(e.source_id)}" data-target="${esc(e.target_id)}" data-type="${esc(e.type||'')}">
      <line class="edge" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" />
      <text class="edgeLabel" x="${mx}" y="${my-4}" text-anchor="middle">${esc(e.type||'')}</text>
    </g>`;
  }).join('');

  const nodeSvg = nodes.map(n => {
    const p = state.pos.get(n.id) || {x:cxFallback(n), y:80};
    const r = radiusFor(n, n.id === data.root_id);
    const rawLabel = String(n.label || n.value || n.id || '');
    const label = rawLabel.length > 30 ? rawLabel.slice(0, 28) + '...' : rawLabel;
    const tip = `${n.type || ''}: ${rawLabel}`;
    return `<g class="node" data-id="${esc(n.id)}" data-type="${esc(n.type||'')}" transform="translate(${p.x},${p.y})">
      <title>${esc(tip)}</title>
      <circle r="${r}" fill="${colorFor(n.type)}"></circle>
      <text x="${r + 5}" y="4">${esc(label)}</text>
    </g>`;
  }).join('');

  $('viewport').innerHTML = edgeSvg + nodeSvg;
  $('viewport').querySelectorAll('.node').forEach(g => {
    g.addEventListener('pointerdown', onNodePointerDown);
    g.addEventListener('dblclick', ev => {
      ev.preventDefault();
      pivotTo(g.getAttribute('data-id'));
    });
  });

  renderNodeTable(nodes);
  applyState();
  updateMeta();
}

function cxFallback(n){ return 60 + (String(n.id || '').length % 10) * 90; }

function updateMeta(){
  const d = state.data;
  $('meta').textContent = `root=${d.root_id || '?'} nodes=${(d.nodes||[]).length} edges=${(d.edges||[]).length} evidence=${(d.evidence||[]).length}`;
}

function applyState(){
  const nodes = state.data.nodes || [];
  const edges = state.data.edges || [];
  const visible = new Set(nodes.filter(n => !state.hiddenTypes.has(n.type)).map(n => n.id));
  const selected = state.selected && nodes.some(n => n.id === state.selected) ? state.selected : null;
  state.selected = selected;
  const neighbors = new Set();
  if (selected) {
    for (const e of edges) {
      if (e.source_id === selected) neighbors.add(e.target_id);
      if (e.target_id === selected) neighbors.add(e.source_id);
    }
  }
  const search = state.search.trim().toLowerCase();
  const matches = new Set();
  if (search) {
    for (const n of nodes) {
      const hay = `${n.label||''} ${n.value||''} ${n.id||''} ${n.type||''}`.toLowerCase();
      if (hay.includes(search)) matches.add(n.id);
    }
  }

  $('viewport').querySelectorAll('.node').forEach(el => {
    const id = el.getAttribute('data-id');
    const node = nodes.find(n => n.id === id);
    const vis = visible.has(id);
    el.style.display = vis ? '' : 'none';
    if (!vis) return;
    let op = 1;
    if (selected) op = (id === selected || neighbors.has(id)) ? 1 : 0.14;
    else if (search) op = matches.has(id) ? 1 : 0.18;
    el.style.opacity = op;
    el.classList.toggle('selected', id === selected);
    el.classList.toggle('match', !!(search && matches.has(id)));
  });

  $('viewport').querySelectorAll('.edgeGroup').forEach(g => {
    const s = g.getAttribute('data-source'), t = g.getAttribute('data-target');
    const vis = visible.has(s) && visible.has(t) && (!state.edgeType || g.getAttribute('data-type') === state.edgeType);
    g.style.display = vis ? '' : 'none';
    if (!vis) return;
    const connected = !!(selected && (s === selected || t === selected));
    let op = 0.8;
    if (selected) op = connected ? 1 : 0.06;
    else if (search) {
      const sm = matches.has(s), tm = matches.has(t);
      op = (sm && tm) ? 0.95 : (sm || tm) ? 0.5 : 0.12;
    }
    g.style.opacity = op;
    const line = g.querySelector('line');
    line.classList.toggle('hot', connected);
    line.style.strokeWidth = connected ? '2.4' : '';
    const label = g.querySelector('.edgeLabel');
    label.style.display = (state.edgeLabels && (!selected || connected)) ? '' : 'none';
  });

  $('pivotBtn').disabled = !selected;
  $('clearSelBtn').disabled = !selected;
  syncEditButtons();
  updateDetail();
  renderEvidence();
}

function selectNode(id){
  if (!id) return;
  state.selected = state.selected === id ? state.selected : id;
  applyState();
  const nodes = state.data.nodes || [];
  const node = nodes.find(n => n.id === id);
  if (node) {
    const rows = $('nodesBody').querySelectorAll('tr[data-id]');
    rows.forEach(tr => { tr.style.background = tr.getAttribute('data-id') === id ? '#1b2630' : ''; });
  }
}

function clearSelection(){
  state.selected = null;
  applyState();
  $('nodesBody').querySelectorAll('tr[data-id]').forEach(tr => { tr.style.background = ''; });
}

function pivotTo(id){
  if (!id) return;
  $('entityId').value = id;
  $('username').value = '';
  $('caseId').value = '';
  loadSubgraph();
}

function updateDetail(){
  const node = (state.data.nodes || []).find(n => n.id === state.selected);
  if (!node) {
    $('nodeDetail').textContent = 'Click a node to inspect it. Double-click a node to pivot the subgraph there.';
    return;
  }
  const props = node.properties && Object.keys(node.properties).length
    ? JSON.stringify(node.properties, null, 2)
    : '{}';
  const deg = state.degree.get(node.id) || 0;
  $('nodeDetail').textContent =
    `type: ${node.type || ''}\nlabel: ${node.label || ''}\nvalue: ${node.value || ''}\nid: ${node.id || ''}\ndegree: ${deg}\nfirst_seen: ${node.first_seen || ''}\nlast_seen: ${node.last_seen || ''}\nproperties: ${props}`;
}

function renderNodeTable(nodes){
  $('nodesBody').innerHTML = nodes.map(n => `
    <tr data-id="${esc(n.id)}">
      <td><span class="pill">${esc(n.type)}</span></td>
      <td>${esc(n.label||'')}</td>
      <td>${esc(n.value||'')}</td>
      <td class="muted" style="word-break:break-all">${esc(n.id)}</td>
      <td style="white-space:nowrap">
        <button type="button" data-select-node="${esc(n.id)}" style="margin:0;padding:4px 6px;width:auto">select</button>
        <button type="button" data-pivot-node="${esc(n.id)}" style="margin:0 0 0 4px;padding:4px 6px;width:auto">pivot</button>
      </td>
    </tr>`).join('') || '<tr><td colspan="5" class="muted">No nodes.</td></tr>';
  $('nodesBody').querySelectorAll('button[data-select-node]').forEach(btn => {
    btn.addEventListener('click', () => selectNode(btn.getAttribute('data-select-node') || ''));
  });
  $('nodesBody').querySelectorAll('button[data-pivot-node]').forEach(btn => {
    btn.addEventListener('click', () => pivotTo(btn.getAttribute('data-pivot-node') || ''));
  });
}

function focusOrOpenNode(id){
  if (!id) return;
  if ((state.data.nodes || []).some(n => n.id === id)) selectNode(id);
  else pivotTo(id);
}

async function findPath(){
  $('err').textContent = '';
  const from = ($('pathFrom').value || '').trim();
  const to = ($('pathTo').value || '').trim();
  if (!from || !to) {
    $('pathMeta').textContent = 'Enter both endpoints (username, value, or entity id).';
    $('pathResult').innerHTML = '';
    return;
  }
  try {
    const p = new URLSearchParams();
    p.set('from', from);
    p.set('to', to);
    p.set('max_depth', '5');
    p.set('directed', $('pathDirected').checked ? '1' : '0');
    const data = await api('/api/path?' + p.toString());
    renderPath(data);
  } catch (e) {
    $('pathMeta').textContent = String(e.message || e);
    $('pathResult').innerHTML = '';
  }
}

function renderPath(data){
  const dir = data.directed ? 'directed' : 'undirected';
  if (!data.found) {
    $('pathMeta').textContent = `No path within ${data.max_depth} hop(s) (${dir}); explored ${data.explored ?? 0} node(s).`;
    $('pathResult').innerHTML = '';
    return;
  }
  const nodes = data.nodes || [];
  const edges = data.edges || [];
  $('pathMeta').textContent = `${data.source.label || data.source.value} -> ${data.target.label || data.target.value}: ${data.hops} hop(s) (${dir}), explored ${data.explored ?? nodes.length} node(s).`;
  $('pathResult').innerHTML = `<table>
    <thead><tr><th>step</th><th>node</th><th>type</th><th>via edge</th><th></th></tr></thead>
    <tbody>${nodes.map((n, i) => `
      <tr>
        <td class="muted">${i}</td>
        <td>${esc(n.label || n.value || n.id)}</td>
        <td><span class="pill">${esc(n.type || '')}</span></td>
        <td class="muted">${i > 0 ? esc((edges[i-1] && edges[i-1].type) || '') : '-'}</td>
        <td><button type="button" data-path-node="${esc(n.id)}" style="margin:0;padding:4px 6px;width:auto">focus</button></td>
      </tr>`).join('')}</tbody>
  </table>`;
  $('pathResult').querySelectorAll('button[data-path-node]').forEach(btn => {
    btn.addEventListener('click', () => focusOrOpenNode(btn.getAttribute('data-path-node') || ''));
  });
}

async function loadTimeline(){
  $('timelineMeta').textContent = '';
  try {
    const p = new URLSearchParams();
    const user = ($('timelineUser').value || '').trim();
    const caseId = ($('timelineCase').value || '').trim();
    const kind = ($('timelineKind').value || '').trim();
    if (user) p.set('username', user);
    if (caseId) p.set('case', caseId);
    if (kind) p.set('kind', kind);
    p.set('limit', '100');
    const data = await api('/api/timeline?' + p.toString());
    renderTimeline(data);
  } catch (e) {
    $('timelineMeta').textContent = String(e.message || e);
    $('timelineBody').innerHTML = '';
  }
}

function renderTimeline(data){
  const items = data.items || [];
  const kinds = Object.entries(data.kinds || {}).map(([k,v]) => `${k}:${v}`).join(', ');
  const scope = [
    data.username ? `username=${data.username}` : '',
    data.case_id ? `case=${data.case_id}` : '',
    data.kind ? `kind=${data.kind}` : '',
  ].filter(Boolean).join(' ');
  $('timelineMeta').textContent = `${items.length} of ${data.total ?? items.length} evidence item(s)`
    + (scope ? ` [${scope}]` : '') + (kinds ? ` - ${kinds}` : '');
  $('timelineBody').innerHTML = items.map(e => `
    <tr>
      <td class="muted" style="white-space:nowrap">${esc((e.observed_at||'').slice(0,19).replace('T',' '))}</td>
      <td>${e.subject_id ? `<button type="button" data-tl-subject="${esc(e.subject_id)}" style="margin:0;padding:3px 6px;width:auto">${esc(e.subject_label || e.subject_id)}</button>` : ''} <span class="muted">${esc(e.subject_type || '')}</span></td>
      <td><span class="pill">${esc(e.kind || '')}</span></td>
      <td>${esc(e.summary || '')}</td>
      <td class="muted">${esc(e.source || '')}</td>
    </tr>`).join('') || '<tr><td colspan="5" class="muted">No timeline entries.</td></tr>';
  $('timelineBody').querySelectorAll('button[data-tl-subject]').forEach(btn => {
    btn.addEventListener('click', () => focusOrOpenNode(btn.getAttribute('data-tl-subject') || ''));
  });
}

function renderEvidence(){
  const all = state.data.evidence || [];
  const selected = state.selected;
  let rows = all;
  let suffix = '';
  if (selected) {
    const mine = all.filter(e => e.subject_id === selected);
    if (mine.length) { rows = mine; suffix = ' (selected node)'; }
  }
  $('evidenceMeta').textContent = selected ? (rows === all ? '' : `showing ${rows.length} for selected node`) : '';
  $('evidenceBody').innerHTML = rows.map(e => `
    <tr>
      <td class="muted">${esc((e.observed_at||'').slice(0,19).replace('T',' '))}</td>
      <td><span class="pill">${esc(e.kind||'')}</span></td>
      <td>${esc(e.summary||'')}</td>
      <td><button type="button" data-ev-edit="${esc(e.id||'')}">edit</button> <button type="button" data-ev-del="${esc(e.id||'')}">delete</button></td>
    </tr>`).join('') || '<tr><td colspan="4" class="muted">No evidence.</td></tr>';
  $('evidenceBody').querySelectorAll('[data-ev-edit]').forEach(btn => btn.addEventListener('click', ()=>beginEditEvidence(btn.getAttribute('data-ev-edit'))));
  $('evidenceBody').querySelectorAll('[data-ev-del]').forEach(btn => btn.addEventListener('click', ()=>deleteEvidence(btn.getAttribute('data-ev-del'))));
}

function findEvidence(id){
  return ((state.data && state.data.evidence) || []).find(e => e.id === id) || null;
}

function beginEditEvidence(id){
  const item = findEvidence(id);
  if (!item) { $('err').textContent = 'Evidence record not loaded.'; return; }
  $('editEvId').textContent = id;
  $('editEvKind').value = item.kind || 'note';
  $('editEvSource').value = item.source || 'analyst';
  $('editEvSummary').value = item.summary || '';
  const box = $('editEvidenceBox');
  box.style.display = '';
  box.open = true;
}

function closeEditEvidence(){
  $('editEvidenceBox').open = false;
  $('editEvidenceBox').style.display = 'none';
  $('editEvId').textContent = '';
}

async function saveEvidenceEdit(){
  $('err').textContent = '';
  const id = $('editEvId').textContent.trim();
  if (!id) { $('err').textContent = 'Pick an evidence record to edit.'; return; }
  const payload = {
    id,
    kind: $('editEvKind').value.trim(),
    source: $('editEvSource').value.trim(),
    summary: $('editEvSummary').value.trim(),
  };
  if (!payload.summary) { $('err').textContent = 'Summary is required.'; return; }
  try {
    const r = await fetch('/api/evidence/update', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
    const data = await r.json();
    if (!r.ok) throw new Error(data.detail || data.error || ('HTTP ' + r.status));
    state.data.evidence = (state.data.evidence || []).map(e => e.id === id ? data.evidence : e);
    closeEditEvidence();
    renderEvidence();
    await loadTimeline();
  } catch (e) {
    $('err').textContent = String(e.message || e);
  }
}

async function deleteEvidence(id){
  $('err').textContent = '';
  const item = findEvidence(id);
  if (!item) { $('err').textContent = 'Evidence record not loaded.'; return; }
  if (typeof window.confirm === 'function' && !window.confirm('Delete evidence: ' + (item.summary || id) + '?')) return;
  try {
    const r = await fetch('/api/evidence/delete', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({id}),
    });
    const data = await r.json();
    if (!r.ok) throw new Error(data.detail || data.error || ('HTTP ' + r.status));
    state.data.evidence = (state.data.evidence || []).filter(e => e.id !== id);
    if ($('editEvId').textContent.trim() === id) closeEditEvidence();
    renderEvidence();
    await loadTimeline();
  } catch (e) {
    $('err').textContent = String(e.message || e);
  }
}

function onNodePointerDown(ev){
  if (ev.button !== undefined && ev.button !== 0) return;
  ev.stopPropagation();
  const g = ev.currentTarget;
  const id = g.getAttribute('data-id');
  selectNode(id);
  const start = viewportPoint(ev);
  const orig = state.pos.get(id) || {x:0, y:0};
  state.drag = { id, el: g, start, orig: {x: orig.x, y: orig.y}, moved: false };
  ev.preventDefault();
}

function onSvgPointerDown(ev){
  if (ev.target && ev.target.closest && ev.target.closest('.node')) return;
  if (ev.button !== undefined && ev.button !== 0) return;
  state.pan = { cx: ev.clientX, cy: ev.clientY, vx: state.view.x, vy: state.view.y, start: svgPoint(ev), moved: false };
  $('svg').classList.add('panning');
  ev.preventDefault();
}

function onPointerMove(ev){
  if (state.drag) {
    const d = state.drag;
    const p = viewportPoint(ev);
    const dx = p.x - d.start.x, dy = p.y - d.start.y;
    if (Math.abs(dx) + Math.abs(dy) > 2) d.moved = true;
    if (d.moved) {
      const nx = clamp(d.orig.x + dx, 20, W - 20);
      const ny = clamp(d.orig.y + dy, 20, H - 20);
      state.pos.set(d.id, {x: nx, y: ny});
      d.el.setAttribute('transform', `translate(${nx},${ny})`);
      updateEdgesFor(d.id);
      state.suppressClick = true;
    }
    return;
  }
  if (state.pan) {
    const p = state.pan;
    const cur = svgPoint(ev);
    const dx = cur.x - p.start.x, dy = cur.y - p.start.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) p.moved = true;
    if (p.moved) {
      state.view.x = p.vx + dx;
      state.view.y = p.vy + dy;
      applyView();
    }
  }
}

function onPointerUp(){
  if (state.drag) {
    const moved = state.drag.moved;
    state.drag = null;
    if (moved) saveLayout();
    setTimeout(() => { state.suppressClick = false; }, 0);
  }
  if (state.pan) {
    const moved = state.pan.moved;
    state.pan = null;
    $('svg').classList.remove('panning');
    if (!moved) clearSelection();
  }
}

async function renderMembers(caseId){
  state.memberCase = caseId || '';
  $('casePackBtn').disabled = !caseId;
  if (!caseId) {
    $('membersMeta').textContent = '';
    $('caseSummary').textContent = '';
    $('membersBody').innerHTML = '<tr><td colspan="5" class="muted">Select a case to see members.</td></tr>';
    return;
  }
  const data = await api('/api/case-members?case=' + encodeURIComponent(caseId) + '&limit=200');
  const items = data.items || [];
  $('membersMeta').textContent = `case=${caseId} members=${items.length}`;
  try {
    const summary = await api('/api/case-summary?case=' + encodeURIComponent(caseId));
    const kinds = Object.entries(summary.evidence_kinds || {}).map(([k, n]) => `${k}:${n}`).join(', ');
    const types = Object.entries(summary.member_types || {}).map(([k, n]) => `${k}:${n}`).join(', ');
    const range = summary.first_observed || summary.last_observed
      ? ` · observed ${String(summary.first_observed || '?').slice(0,10)} → ${String(summary.last_observed || '?').slice(0,10)}`
      : '';
    $('caseSummary').textContent =
      `${summary.member_count} member(s) (${types || 'none'}) · ${summary.edge_count} edge(s) · ` +
      `${summary.evidence_count} evidence item(s) (${kinds || 'none'})${range}` +
      (summary.top_members && summary.top_members.length
        ? ` · top: ${summary.top_members.slice(0,3).map(m => `${m.label || m.value} (${m.edges})`).join(', ')}`
        : '');
  } catch (e) {
    $('caseSummary').textContent = '';
  }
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
        await loadCases();
        await renderMembers(caseId);
        await loadSubgraph();
        await loadStats();
      } catch (e) {
        $('err').textContent = String(e.message || e);
      }
    });
  });
}

function downloadCasePack(){
  const caseId = state.memberCase || ($('caseId').value || '').trim();
  if (!caseId) { $('err').textContent = 'Open a case first.'; return; }
  const link = document.createElement('a');
  link.href = '/api/case-pack?case=' + encodeURIComponent(caseId) + '&formats=html,md';
  link.download = '';
  document.body.appendChild(link);
  link.click();
  link.remove();
}

async function addEvidence(){
  $('err').textContent = '';
  const subject = ($('evSubject').value.trim() || state.selected || '');
  if (!subject) { $('err').textContent = 'Pick a node or enter a subject id/value.'; return; }
  const summary = $('evSummary').value.trim();
  if (!summary) { $('err').textContent = 'Summary is required.'; return; }
  const payload = {
    subject_id: subject,
    kind: ($('evKind').value.trim() || 'note'),
    source: ($('evSource').value.trim() || 'analyst'),
    summary,
  };
  try {
    const r = await fetch('/api/evidence', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
    const data = await r.json();
    if (!r.ok) throw new Error(data.detail || data.error || ('HTTP ' + r.status));
    $('evSummary').value = '';
    if (state.data) {
      state.data.evidence = [data.evidence, ...(state.data.evidence || [])];
      renderEvidence();
    }
    await loadTimeline();
  } catch (e) {
    $('err').textContent = String(e.message || e);
  }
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

function fmtInterval(seconds){
  const s = Number(seconds || 0);
  if (s % 86400 === 0) return (s / 86400) + 'd';
  if (s % 3600 === 0) return (s / 3600) + 'h';
  if (s % 60 === 0) return (s / 60) + 'm';
  return s + 's';
}

function watchStatus(w){
  if (w.last_error) return 'error: ' + w.last_error;
  if (!w.last_run_at) return 'pending';
  const c = w.last_change;
  if (!c) return 'baseline';
  const a = (c.added || []).length, r = (c.removed || []).length, m = (c.changed || []).length;
  if (!a && !r && !m) return 'clean';
  return `+${a} -${r} ~${m}`;
}

async function loadWatches(){
  const [watches, history] = await Promise.all([
    api('/api/watchlist?limit=500'),
    api('/api/watch-history?limit=25'),
  ]);
  const items = watches.items || [];
  $('watchMeta').textContent = items.length + ' watch' + (items.length === 1 ? '' : 'es');
  $('watchBody').innerHTML = items.map(w => `
    <tr>
      <td><strong>${esc(w.username)}</strong></td>
      <td>${esc(fmtInterval(w.interval_seconds))}</td>
      <td>${esc(w.last_found_count)}</td>
      <td class="muted">${esc((w.last_run_at || '-').slice(0, 19).replace('T', ' '))}</td>
      <td>${esc(watchStatus(w))}</td>
      <td><button type="button" data-remove-watch="${esc(w.username)}" style="margin:0;width:auto;padding:3px 8px;">Remove</button></td>
    </tr>`).join('') || '<tr><td colspan="6" class="muted">No watches configured. Add one above or with: unforgotten watch add &lt;username&gt;</td></tr>';
  const runs = history.items || [];
  $('watchHistoryBody').innerHTML = runs.map(r => {
    let changes = '-';
    let status = 'baseline';
    if (r.error) { status = 'error: ' + r.error; }
    else if (r.first_run) { status = 'baseline'; }
    else {
      changes = `+${r.added} -${r.removed} ~${r.changed}`;
      status = r.has_changes ? 'changed' : 'clean';
    }
    return `
      <tr>
        <td class="muted">${esc((r.run_at || '-').slice(0, 19).replace('T', ' '))}</td>
        <td>${esc(r.username)}</td>
        <td>${esc(r.found)}</td>
        <td>${esc(changes)}</td>
        <td>${esc(status)}</td>
      </tr>`;
  }).join('') || '<tr><td colspan="5" class="muted">No watch runs recorded.</td></tr>';
}

async function addWatch(){
  $('watchError').textContent = '';
  const username = $('watchUser').value.trim();
  if (!username) { $('watchError').textContent = 'Username is required.'; return; }
  const hours = Number($('watchHours').value || '6');
  if (!isFinite(hours) || hours <= 0) { $('watchError').textContent = 'Interval must be a positive number of hours.'; return; }
  const body = { username, interval_seconds: Math.max(60, Math.round(hours * 3600)) };
  const platforms = $('watchPlatforms').value.split(',').map(s => s.trim()).filter(Boolean);
  if (platforms.length) body.platforms = platforms;
  try {
    await postJson('/api/watch/add', body);
    $('watchUser').value = '';
    $('watchPlatforms').value = '';
    await loadWatches();
  } catch (e) {
    $('watchError').textContent = String(e.message || e);
  }
}

async function removeWatch(username){
  $('watchError').textContent = '';
  try {
    await postJson('/api/watch/remove', { username });
    await loadWatches();
  } catch (e) {
    $('watchError').textContent = String(e.message || e);
  }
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
    if (username) { $('timelineUser').value = username; $('timelineCase').value = ''; }
    else if (caseId) { $('timelineUser').value = ''; $('timelineCase').value = caseId; }
    else { $('timelineUser').value = ''; $('timelineCase').value = ''; }
    await loadTimeline();
    if (caseId) await renderMembers(caseId); else await renderMembers('');
  } catch (e) {
    $('err').textContent = String(e.message || e);
  }
}

function download(name, content, mime){
  const blob = new Blob([content], {type: mime});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function exportSvg(){
  const clone = $('svg').cloneNode(true);
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
  rect.setAttribute('width', '100%'); rect.setAttribute('height', '100%'); rect.setAttribute('fill', '#0c0f14');
  const style = document.createElementNS('http://www.w3.org/2000/svg', 'style');
  style.textContent = SVG_EXPORT_STYLE;
  clone.insertBefore(rect, clone.firstChild);
  clone.insertBefore(style, clone.firstChild);
  const xml = new XMLSerializer().serializeToString(clone);
  download('unforgotten-subgraph.svg', xml, 'image/svg+xml');
}

$('loadBtn').addEventListener('click', loadSubgraph);
$('correlateBtn').addEventListener('click', ()=>loadCorrelation().catch(e=>$('err').textContent=String(e.message||e)));
$('searchBtn').addEventListener('click', searchEntities);
$('entitySearch').addEventListener('keydown', (e)=>{ if (e.key === 'Enter') { e.preventDefault(); searchEntities(); } });
$('addEvidenceBtn').addEventListener('click', addEvidence);
['evSubject','evSummary','evKind','evSource'].forEach(id => {
  $(id).addEventListener('keydown', (e)=>{ if (e.key === 'Enter') { e.preventDefault(); addEvidence(); } });
});
$('saveEvidenceBtn').addEventListener('click', saveEvidenceEdit);
$('cancelEvidenceBtn').addEventListener('click', closeEditEvidence);
['editEvKind','editEvSource','editEvSummary'].forEach(id => {
  $(id).addEventListener('keydown', (e)=>{ if (e.key === 'Enter') { e.preventDefault(); saveEvidenceEdit(); } });
});
$('refreshStatsBtn').addEventListener('click', ()=>Promise.all([loadStats(), loadCases()]).catch(e=>$('err').textContent=String(e.message||e)));
$('watchAddBtn').addEventListener('click', addWatch);
['watchUser','watchPlatforms','watchHours'].forEach(id => {
  $(id).addEventListener('keydown', (e)=>{ if (e.key === 'Enter') { e.preventDefault(); addWatch(); } });
});
$('watchRefreshBtn').addEventListener('click', ()=>loadWatches().catch(e=>$('watchError').textContent=String(e.message||e)));
$('watchBody').addEventListener('click', (ev)=>{
  const btn = ev.target.closest('[data-remove-watch]');
  if (btn) removeWatch(btn.getAttribute('data-remove-watch'));
});
$('loadCaseBtn').addEventListener('click', ()=>{
  const id = $('caseSelect').value;
  $('caseId').value = id;
  $('entityId').value = '';
  $('username').value = '';
  if (id) loadSubgraph(); else renderMembers('').catch(e=>$('err').textContent=String(e.message||e));
});
$('pivotBtn').addEventListener('click', ()=>{ if (state.selected) pivotTo(state.selected); });
$('clearSelBtn').addEventListener('click', clearSelection);
$('nodeSearch').addEventListener('input', ()=>{ state.search = $('nodeSearch').value || ''; applyState(); });
$('edgeFilter').addEventListener('change', ()=>{ state.edgeType = $('edgeFilter').value || ''; applyState(); });
$('toggleEdgeLabels').addEventListener('change', ()=>{ state.edgeLabels = !!$('toggleEdgeLabels').checked; applyState(); });
$('typeFilter').addEventListener('change', (ev)=>{
  const input = ev.target;
  if (!input || !input.matches || !input.matches('input[data-type]')) return;
  const type = input.getAttribute('data-type');
  if (input.checked) state.hiddenTypes.delete(type); else state.hiddenTypes.add(type);
  applyState();
});
$('zoomIn').addEventListener('click', ()=>zoomCenter(1.25));
$('zoomOut').addEventListener('click', ()=>zoomCenter(0.8));
$('zoomReset').addEventListener('click', resetView);
$('exportSvgBtn').addEventListener('click', exportSvg);
$('exportJsonBtn').addEventListener('click', ()=>download('unforgotten-subgraph.json', JSON.stringify(state.data, null, 2), 'application/json'));
$('transformsSearch').addEventListener('input', renderTransforms);
$('createCaseBtn').addEventListener('click', createCase);
$('createEntityBtn').addEventListener('click', createEntity);
$('attachCaseBtn').addEventListener('click', attachSelectedToCase);
$('attachCaseSelect').addEventListener('change', syncEditButtons);
$('mergeBtn').addEventListener('click', mergeDuplicate);
$('mergeDuplicate').addEventListener('keydown', (e)=>{ if (e.key === 'Enter') { e.preventDefault(); mergeDuplicate(); } });
$('findPathBtn').addEventListener('click', findPath);
$('pathFrom').addEventListener('keydown', (e)=>{ if (e.key === 'Enter') { e.preventDefault(); findPath(); } });
$('pathTo').addEventListener('keydown', (e)=>{ if (e.key === 'Enter') { e.preventDefault(); findPath(); } });
$('timelineBtn').addEventListener('click', loadTimeline);
$('saveLayoutBtn').addEventListener('click', saveLayout);
$('clearLayoutBtn').addEventListener('click', clearSavedLayout);
$('exportLayoutBtn').addEventListener('click', exportLayout);
$('importLayoutBtn').addEventListener('click', ()=>$('layoutFile').click());
$('layoutFile').addEventListener('change', async ()=>{
  const input = $('layoutFile');
  const file = input.files && input.files[0];
  input.value = '';
  await importLayoutFile(file);
});
$('saveSharedLayoutBtn').addEventListener('click', saveSharedLayout);
$('loadSharedLayoutBtn').addEventListener('click', loadSharedLayout);
$('deleteSharedLayoutBtn').addEventListener('click', deleteSharedLayout);
$('layoutName').addEventListener('keydown', (e)=>{ if (e.key === 'Enter') { e.preventDefault(); saveSharedLayout(); } });
$('sharedLayoutSelect').addEventListener('change', ()=>{
  const name = $('sharedLayoutSelect').value;
  if (name) $('layoutName').value = name;
});
$('casePackBtn').addEventListener('click', downloadCasePack);
['timelineUser','timelineCase','timelineKind'].forEach(id => {
  $(id).addEventListener('keydown', (e)=>{ if (e.key === 'Enter') { e.preventDefault(); loadTimeline(); } });
});
$('svg').addEventListener('pointerdown', onSvgPointerDown);
$('svg').addEventListener('wheel', (ev)=>{
  ev.preventDefault();
  const p = svgPoint(ev);
  zoomAt(p.x, p.y, Math.exp(-ev.deltaY * 0.0015));
}, {passive:false});
window.addEventListener('pointermove', onPointerMove);
window.addEventListener('pointerup', onPointerUp);
window.addEventListener('pointercancel', onPointerUp);
window.addEventListener('keydown', (ev)=>{
  const tag = (ev.target && ev.target.tagName || '').toLowerCase();
  if (['input','select','textarea'].includes(tag)) return;
  if (ev.key === 'Escape') clearSelection();
  else if (ev.key === '+' || ev.key === '=') { ev.preventDefault(); zoomCenter(1.25); }
  else if (ev.key === '-') { ev.preventDefault(); zoomCenter(0.8); }
  else if (ev.key === '0') resetView();
});
Promise.all([loadStats(), loadCases(), loadCorrelation(), loadTransforms(), refreshSharedLayouts(), loadWatches()])
  .then(()=>renderMembers(''))
  .catch(e=>$('err').textContent=String(e.message||e));
</script>
</body>
</html>"""
