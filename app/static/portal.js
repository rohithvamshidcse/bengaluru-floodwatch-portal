const COLORS = { Low: '#16a34a', Medium: '#eab308', High: '#ea580c', Critical: '#dc2626' };

let engine = 'ml';
let lead = 0;
let startNode = null;
let endNode = null;
let byId = {};
let allNodes = [];
let currentUser = null;
let userAlerts = [];
let unreadCount = 0;
let newsFilter = 'ALL';
let mapRiskFilter = 'ALL';
let latestNews = [];
let activeView = 'overview';
let soundAlertsEnabled = true;
let eocAlarmTimer = null;
let lastBroadcastId = null;
let audioCtx = null;

const map = L.map('map').setView([12.965, 77.625], 12);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18 }).addTo(map);
const edgeL = L.layerGroup().addTo(map);
const nodeL = L.layerGroup().addTo(map);
const routeL = L.layerGroup().addTo(map);

function esc(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function updateClock() {
  const el = document.getElementById('liveClock');
  if (el) el.textContent = new Date().toLocaleTimeString('en-IN', { hour12: true });
}
setInterval(updateClock, 1000);
updateClock();

/* ---------------- Web Audio Sound Alerts, Sirens & EOC Tactical Klaxon ---------------- */
function getAudioCtx() {
  if (!audioCtx) {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (AC) audioCtx = new AC();
  }
  if (audioCtx && audioCtx.state === 'suspended') {
    audioCtx.resume().catch(() => {});
  }
  return audioCtx;
}

function tone(ctx, freq, startOffset, duration, type = 'sine', gainVal = 0.14) {
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, ctx.currentTime + startOffset);
  gain.gain.setValueAtTime(0.001, ctx.currentTime + startOffset);
  gain.gain.exponentialRampToValueAtTime(gainVal, ctx.currentTime + startOffset + 0.02);
  gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + startOffset + duration);
  osc.connect(gain);
  gain.connect(ctx.destination);
  osc.start(ctx.currentTime + startOffset);
  osc.stop(ctx.currentTime + startOffset + duration + 0.02);
}

function playSoundAlarm(mode = 'chime', force = false) {
  if (!soundAlertsEnabled && !force && mode !== 'eoc_once') return;
  const ctx = getAudioCtx();
  if (!ctx) return;

  if (mode === 'chime') {
    tone(ctx, 880, 0, 0.14, 'sine', 0.14);
    tone(ctx, 1175, 0.16, 0.22, 'sine', 0.16);
  } else if (mode === 'siren') {
    for (let i = 0; i < 3; i++) {
      tone(ctx, 740, i * 0.42, 0.2, 'triangle', 0.18);
      tone(ctx, 980, i * 0.42 + 0.21, 0.2, 'triangle', 0.18);
    }
  } else if (mode === 'broadcast') {
    for (let i = 0; i < 2; i++) {
      tone(ctx, 853, i * 0.55, 0.42, 'sine', 0.15);
      tone(ctx, 960, i * 0.55, 0.42, 'sine', 0.15);
    }
  } else if (mode === 'eoc_once') {
    tone(ctx, 440, 0, 0.35, 'sawtooth', 0.14);
    tone(ctx, 587, 0.36, 0.35, 'sawtooth', 0.14);
    tone(ctx, 440, 0.75, 0.35, 'sawtooth', 0.14);
  }
}

function toggleSoundAlerts() {
  soundAlertsEnabled = !soundAlertsEnabled;
  const btn = document.getElementById('soundToggleBtn');
  btn.textContent = soundAlertsEnabled ? 'Sound Alerts: ON' : 'Sound Alerts: MUTED';
  btn.classList.toggle('btn-danger', !soundAlertsEnabled);
  if (soundAlertsEnabled) playSoundAlarm('chime', true);
}

function toggleEocAlarm() {
  const btn = document.getElementById('eocAlarmBtn');
  const hdr = document.getElementById('eocStrobePanel');
  const navState = document.getElementById('navEocState');

  if (eocAlarmTimer) {
    clearInterval(eocAlarmTimer);
    eocAlarmTimer = null;
    btn.textContent = 'SOUND EOC ALARM';
    hdr.classList.remove('eoc-alarm-active');
    navState.textContent = 'STANDBY';
    navState.style.color = '#16a34a';
    showToast('EOC Alarm Silenced', 'Tactical war room alarm returned to standby.', true);
    return;
  }

  playSoundAlarm('eoc_once', true);
  eocAlarmTimer = setInterval(() => playSoundAlarm('eoc_once', true), 1500);
  btn.textContent = 'SILENCE EOC ALARM';
  hdr.classList.add('eoc-alarm-active');
  navState.textContent = 'ALARM ACTIVE';
  navState.style.color = '#dc2626';
  showToast('EOC TACTICAL ALARM ACTIVE', 'Emergency Operations Center tactical klaxon triggered.');
}

function stopAllAlarms() {
  if (eocAlarmTimer) toggleEocAlarm();
  acknowledgeCellBroadcast();
}

function acknowledgeCellBroadcast() {
  const banner = document.getElementById('cellBroadcastBanner');
  if (banner) banner.style.display = 'none';
}

function showCellBroadcastBanner(b, playAudio = true) {
  if (!b) return;
  const badge = document.getElementById('cbBadge');
  if (badge) {
    badge.textContent = b.target_location_id && b.target_location_id !== 'ALL'
      ? `CITIZEN AREA SOUND ALERT · ${b.target_zone.toUpperCase()}`
      : 'MASS CELL BROADCAST · EMERGENCY ALERT';
  }
  document.getElementById('cbTitle').textContent = `${b.title} [${b.target_zone}]`;
  document.getElementById('cbMsg').textContent = `${b.message} — ${b.sender_name} (${b.sender_role})`;
  document.getElementById('cellBroadcastBanner').style.display = 'block';
  if (playAudio && b.sound_alarm) {
    playSoundAlarm(b.severity === 'Critical' ? 'siren' : 'broadcast');
  }
}

/* ---------------- Left Navigation Menu & Shared Map Slotting ---------------- */
function attachMapToView(viewName) {
  const slotMap = {
    floodmap: 'map-slot-floodmap',
    saferoute: 'map-slot-saferoute',
  };
  const slotId = slotMap[viewName];
  const wrap = document.getElementById('mapWrap');
  const storage = document.getElementById('sharedMapStorage');
  if (slotId) {
    const slot = document.getElementById(slotId);
    if (slot && wrap.parentElement !== slot) slot.appendChild(wrap);
    setTimeout(() => map.invalidateSize(), 60);
  } else if (storage && wrap.parentElement !== storage) {
    storage.appendChild(wrap);
  }
}

function switchView(viewName) {
  activeView = viewName;
  document.querySelectorAll('.nav-item').forEach((b) => b.classList.toggle('active', b.dataset.view === viewName));
  document.querySelectorAll('.view-section').forEach((s) => s.classList.toggle('active', s.id === `view-${viewName}`));
  attachMapToView(viewName);

  if (viewName === 'streetrisk') renderStreetTable();
  if (viewName === 'rainfall') renderRainfallPanel();
  if (viewName === 'drainage') loadDrainageTasks();
  if (viewName === 'eoc_warroom' || viewName === 'eoc_commander') loadEocBroadcasts();
  if (viewName === 'ward_engineer') loadEngineerConsole();
  if (viewName === 'sys_admin') loadAdminConsole();
}

function switchRightTab(tabName) {
  document.querySelectorAll('.col-tab').forEach((b) => b.classList.toggle('active', b.dataset.tab === tabName));
  document.querySelectorAll('.tab-pane').forEach((p) => p.classList.toggle('active', p.id === `pane-${tabName}`));
}

/* ---------------- Simulation Parameters & Presets ---------------- */
function qs() {
  return `rain=${rain.value}&trend=${trend.value}&rain24=${rain24.value}&block=${block.value}&lead=${lead}&engine=${engine}`;
}

function setEngine(e) {
  engine = e;
  btnMl.classList.toggle('active', e === 'ml');
  btnFormula.classList.toggle('active', e === 'formula');
  navEngineBadge.textContent = e === 'ml' ? 'ML Random Forest' : 'Rule Baseline';
  refresh();
}

function setLead(h, el) {
  lead = h;
  document.querySelectorAll('#leadRow button').forEach((b) => b.classList.remove('active'));
  el.classList.add('active');
  refresh();
}

function applyPreset(mode) {
  if (mode === 'moderate') {
    rain.value = 25; trend.value = 'steady'; rain24.value = 30; block.value = 0;
  } else if (mode === 'heavy') {
    rain.value = 65; trend.value = 'increasing'; rain24.value = 95; block.value = 0.15;
  } else if (mode === 'extreme') {
    rain.value = 130; trend.value = 'increasing'; rain24.value = 180; block.value = 0.30;
  }
  vRain.textContent = `${rain.value} mm/hr`;
  vRain24.textContent = `${rain24.value} mm`;
  vBlock.textContent = `${Math.round(block.value * 100)}%`;
  refresh();
}

function showToast(title, body, isInfo = false) {
  const stack = document.getElementById('toast-stack');
  const t = document.createElement('div');
  t.className = `toast${isInfo ? ' toast-info' : ''}`;
  t.innerHTML = `<div class="toast-title">${esc(title)}</div><div>${esc(body)}</div>`;
  stack.appendChild(t);
  setTimeout(() => t.remove(), 6500);
}

function populateLocationSelects(nodes) {
  if (!nodes.length) return;
  const selects = ['routeStartSel', 'routeEndSel', 'regHomeLoc', 'prefHomeLoc', 'reportLocSel', 'drainLocSel', 'mapFocusSel', 'areaAlertLocSel'];
  const sorted = [...nodes].sort((a, b) => a.name.localeCompare(b.name));
  selects.forEach((id) => {
    const sel = document.getElementById(id);
    if (!sel || sel.dataset.populated === '1') return;
    if (id === 'areaAlertLocSel') {
      sel.innerHTML = '<option value="ALL">All Bengaluru Zones</option>';
    } else {
      const placeholder =
        id === 'routeStartSel' ? '-- Select Origin --' :
        id === 'routeEndSel' ? '-- Select Destination --' :
        id === 'mapFocusSel' ? '-- Jump to Junction --' : '';
      sel.innerHTML = placeholder ? `<option value="">${placeholder}</option>` : '';
    }
    sorted.forEach((n) => {
      const opt = document.createElement('option');
      opt.value = n.id;
      opt.textContent = n.name;
      sel.appendChild(opt);
    });
    sel.dataset.populated = '1';
  });
  if (startNode) routeStartSel.value = startNode;
  if (endNode) routeEndSel.value = endNode;
}

/* ---------------- Dashboard Overview Blocks & Citizen Allocations ---------------- */
function renderDashboardOverview(d) {
  const s = d.summary || {};
  blkStreetsVal.textContent = s.total || allNodes.length;
  blkStreetsSub.textContent = `Avg flood risk ${s.avg_prob ?? 0}% across Bengaluru`;

  blkRainVal.textContent = `${s.peak_rain ?? rain.value} mm/hr`;
  blkRainSub.textContent = `Trend: ${s.trend || trend.value} · 24h: ${s.rain_24h ?? rain24.value} mm`;

  const hrCount = (s.critical || 0) + (s.high || 0);
  blkHighRiskVal.textContent = `${hrCount} Zones`;
  blkHighRiskSub.textContent = `${s.critical || 0} Critical · ${s.high || 0} High Risk`;

  blkBlockedVal.textContent = `${s.blocked_drains ?? 0} Drains`;
  const maxBlk = allNodes.length ? Math.round(Math.max(...allNodes.map((n) => n.blockage)) * 100) : 0;
  blkBlockedSub.textContent = `Peak silt blockage: ${maxBlk}%`;

  const body = document.getElementById('citizenAllocationsBody');
  if (!body) return;
  const rows = (d.allocations || []).slice(0, 14);
  body.innerHTML = rows.map((a) => `
    <tr>
      <td><b>${esc(a.location_name)}</b></td>
      <td><span class="tag tag-${a.level === 'Critical' ? 'red' : a.level === 'High' ? 'amber' : a.level === 'Medium' ? 'sky' : 'emerald'}">${esc(a.level.toUpperCase())}</span></td>
      <td>${Math.round(a.flood_prob * 100)}%</td>
      <td>${Math.round(a.blockage * 100)}%</td>
      <td>
        <b>${a.subscriber_count}</b> citizen(s)
        ${a.subscribers_preview ? `<div class="text-muted" style="font-size:11.5px;">${esc(a.subscribers_preview)}</div>` : ''}
      </td>
      <td>
        <button class="btn btn-sm btn-warn" onclick="quickAreaSoundAlert('${a.location_id}', '${esc(a.location_name)}', '${a.level}')">Sound Alert</button>
      </td>
    </tr>
  `).join('');
}

async function sendAreaCitizenAlert(e) {
  e.preventDefault();
  const locId = areaAlertLocSel.value;
  const sev = areaAlertSevSel.value;
  const title = areaAlertTitle.value.trim();
  const message = areaAlertMsg.value.trim();
  const res = await fetch('/api/citizen-alert', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ location_id: locId, severity: sev, title, message, sound_alarm: true }),
  });
  const d = await res.json();
  if (!res.ok) { showToast('Alert Error', d.error || 'Could not send citizen alert.'); return; }
  areaAlertTitle.value = '';
  areaAlertMsg.value = '';
  showCellBroadcastBanner(d.broadcast, true);
  showToast('Citizen Area Alert Sent', `Delivered sound alert to ${d.delivered_count} subscriber(s) in ${d.broadcast.target_zone}.`);
  loadUserAlerts();
  refreshPortalFeed();
}

async function quickAreaSoundAlert(locId, locName, level) {
  const sev = level === 'Critical' ? 'Critical' : 'High';
  const res = await fetch('/api/citizen-alert', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      location_id: locId,
      severity: sev,
      title: `Flood Sound Alert: ${locName}`,
      message: `Active ${sev} flood risk detected at ${locName}. Avoid waterlogged stretches and check Safe Route.`,
      sound_alarm: true,
    }),
  });
  const d = await res.json();
  if (res.ok) {
    showCellBroadcastBanner(d.broadcast, true);
    showToast('Sound Alert Dispatched', `Alerted ${d.delivered_count} citizen(s) subscribed to ${locName}.`);
    loadUserAlerts();
    refreshPortalFeed();
  }
}

/* ---------------- Map & Other Views Rendering ---------------- */
function setMapRiskFilter(lvl, el) {
  mapRiskFilter = lvl;
  document.querySelectorAll('#view-floodmap .filter-pill').forEach((p) => p.classList.remove('active'));
  el.classList.add('active');
  renderNetworkLayers();
}

function focusJunctionOnMap(id) {
  const n = byId[id];
  if (!n) return;
  if (activeView !== 'floodmap') switchView('floodmap');
  setTimeout(() => map.setView([n.lat, n.lon], 14), 90);
}

function renderNetworkLayers(edgesData) {
  if (edgesData) window._lastEdges = edgesData;
  const edges = window._lastEdges || [];
  edgeL.clearLayers();
  nodeL.clearLayers();

  edges.forEach((e) => L.polyline(e.coords, { color: COLORS[e.level], weight: 4, opacity: 0.72 }).addTo(edgeL));

  const watched = new Set(currentUser ? currentUser.watchlist : []);
  allNodes.forEach((n) => {
    if (mapRiskFilter === 'WATCHED' && !watched.has(n.id)) return;
    if (mapRiskFilter !== 'ALL' && mapRiskFilter !== 'WATCHED' && n.level !== mapRiskFilter) return;

    const isRouteEnd = n.id === startNode || n.id === endNode;
    const isWatched = watched.has(n.id);
    const marker = L.circleMarker([n.lat, n.lon], {
      radius: isRouteEnd ? 10 : isWatched ? 9 : 7,
      fillColor: COLORS[n.level],
      color: isWatched ? '#38bdf8' : '#ffffff',
      weight: isWatched ? 3 : 1.5,
      fillOpacity: 0.95,
    }).addTo(nodeL);

    marker.bindTooltip(n.name.split(' (')[0], { permanent: true, direction: 'right', className: 'loc-lbl' });

    const watchBtnLabel = isWatched ? 'Unwatch Alerts' : 'Watch Alerts';
    const popupHtml = `
      <div style="min-width:210px; font-family:inherit; color:#0f172a;">
        <div style="font-weight:800; font-size:13px; margin-bottom:4px;">${esc(n.name)}</div>
        <div style="font-size:12px; margin-bottom:6px;">
          Risk: <b style="color:${COLORS[n.level]}">${esc(n.level)}</b> (${Math.round(n.flood_prob * 100)}%)
        </div>
        <div style="font-size:11px; color:#475569; line-height:1.4; margin-bottom:8px;">
          Elevation: ${n.elevation} m · Drain: ${n.drain_capacity} mm/hr<br>
          Blockage: ${Math.round(n.blockage * 100)}% · Impervious: ${Math.round(n.imperviousness * 100)}%
        </div>
        <div style="display:flex; gap:4px; flex-wrap:wrap;">
          <button onclick="pickJunctionRoute('${n.id}','start')" style="flex:1; padding:4px 6px; border:none; border-radius:4px; background:#0d9488; color:#fff; cursor:pointer; font-size:11px;">Set Origin</button>
          <button onclick="pickJunctionRoute('${n.id}','end')" style="flex:1; padding:4px 6px; border:none; border-radius:4px; background:#1d4ed8; color:#fff; cursor:pointer; font-size:11px;">Set Dest</button>
          <button onclick="toggleWatchlist('${n.id}')" style="width:100%; margin-top:3px; padding:4px 6px; border:1px solid #0284c7; border-radius:4px; background:#e0f2fe; color:#0369a1; cursor:pointer; font-size:11px; font-weight:700;">${watchBtnLabel}</button>
        </div>
      </div>
    `;
    marker.bindPopup(popupHtml);
    marker.on('click', () => {
      if (!startNode || (startNode && endNode)) {
        startNode = n.id;
        endNode = null;
        routeStartSel.value = startNode;
        routeEndSel.value = '';
        routeL.clearLayers();
        routeOut.textContent = `Origin: ${n.name}. Click Destination or choose from dropdown.`;
      } else if (n.id !== startNode) {
        endNode = n.id;
        routeEndSel.value = endNode;
        fetchRoute();
      }
    });
  });
}

function renderTimeline(timeline) {
  const el = document.getElementById('timelineGrid');
  if (!el || !timeline) return;
  const maxTotal = Math.max(1, ...timeline.map((t) => Math.max(t.high, t.critical, 1)));
  el.innerHTML = timeline.map((t) => {
    const hCrit = Math.round((t.critical / maxTotal) * 38);
    const hHigh = Math.round((t.high / maxTotal) * 38);
    const lbl = t.lead === 0 ? 'Now' : `+${t.lead}h`;
    return `
      <div class="tl-cell">
        <div class="tl-bar-wrap">
          <div class="tl-bar-high" style="height:${Math.max(hHigh, 3)}px" title="High: ${t.high}"></div>
          <div class="tl-bar-crit" style="height:${Math.max(hCrit, 3)}px" title="Critical: ${t.critical}"></div>
        </div>
        <div class="tl-num">${t.critical}C / ${t.high}H</div>
        <div class="tl-lbl">${lbl}</div>
      </div>
    `;
  }).join('');
}

function renderKpis(summary) {
  if (!summary) return;
  kpiCrit.textContent = summary.critical;
  kpiHigh.textContent = summary.high;
  kpiMed.textContent = summary.medium;
  kpiLow.textContent = summary.low;
  kpiAvg.textContent = `${summary.avg_prob}%`;
  navRainBadge.textContent = `${rain.value} mm/hr · ${lead === 0 ? 'Now' : `+${lead}h`}`;
}

function renderTicker(d) {
  const parts = [];
  if (d.alerts && d.alerts.length) {
    d.alerts.forEach((a) => parts.push(`[${a.level.toUpperCase()}] ${a.name}: ${Math.round(a.flood_prob * 100)}% risk`));
  } else {
    parts.push('All 40 monitored Bengaluru junctions within drainage capacity');
  }
  parts.push(`Rainfall: ${rain.value} mm/hr (${trend.value}) | Lead: ${lead === 0 ? 'Now' : `+${lead}h`}`);
  const text = parts.join('   •   ');
  tickerInner.textContent = `${text}   •   ${text}`;
}

function renderRainfallPanel() {
  const tel = document.getElementById('rainTelemetrySummary');
  const tbl = document.getElementById('rainHotspotTable');
  if (!tel || !tbl) return;
  const critCount = allNodes.filter((n) => n.level === 'Critical').length;
  const lakeAlert = allNodes.filter((n) => n.near_lake && n.class >= 2).length;
  tel.innerHTML = `
    <div class="telemetry-row"><span>Instantaneous Rain Rate</span><strong>${rain.value} mm/hr</strong></div>
    <div class="telemetry-row"><span>Storm Trend Trajectory</span><strong style="text-transform:capitalize;">${esc(trend.value)}</strong></div>
    <div class="telemetry-row"><span>24-Hour Antecedent Soil Moisture</span><strong>${rain24.value} mm</strong></div>
    <div class="telemetry-row"><span>Lake-Adjacent Zones at High/Critical</span><strong style="color:#fb923c;">${lakeAlert} Valleys</strong></div>
    <div class="telemetry-row"><span>Critical Overflow Nodes</span><strong style="color:#f87171;">${critCount} / ${allNodes.length}</strong></div>
  `;

  const top = [...allNodes].sort((a, b) => b.flood_prob - a.flood_prob).slice(0, 8);
  tbl.innerHTML = `<div class="feed-list">${top.map((n) => `
    <div class="feed-card tone-${n.level === 'Critical' ? 'critical' : n.level === 'High' ? 'high' : 'info'}">
      <div class="feed-meta">
        <span class="tag tag-${n.level === 'Critical' ? 'red' : n.level === 'High' ? 'amber' : 'teal'}">${esc(n.level.toUpperCase())}</span>
        <span>${Math.round(n.flood_prob * 100)}% probability</span>
      </div>
      <div class="feed-title">${esc(n.name)}</div>
      <div class="feed-body">Drain capacity ${n.drain_capacity} mm/hr · Blockage ${Math.round(n.blockage * 100)}% · Elevation ${n.elevation}m</div>
    </div>
  `).join('')}</div>`;
}

function renderStreetTable() {
  const body = document.getElementById('streetRiskBody');
  if (!body) return;
  const q = (document.getElementById('streetSearch')?.value || '').trim().toLowerCase();
  const rf = document.getElementById('streetRiskFilter')?.value || 'ALL';
  const rows = [...allNodes]
    .sort((a, b) => b.flood_prob - a.flood_prob)
    .filter((n) => (rf === 'ALL' || n.level === rf) && (!q || n.name.toLowerCase().includes(q)));

  const watched = new Set(currentUser ? currentUser.watchlist : []);
  body.innerHTML = rows.map((n) => `
    <tr>
      <td><b>${esc(n.name)}</b></td>
      <td><span class="tag tag-${n.level === 'Critical' ? 'red' : n.level === 'High' ? 'amber' : n.level === 'Medium' ? 'sky' : 'emerald'}">${esc(n.level)}</span></td>
      <td>${Math.round(n.flood_prob * 100)}%</td>
      <td>${n.elevation}m (${n.rel_elev >= 0 ? '+' : ''}${n.rel_elev}m)</td>
      <td>${n.drain_capacity} mm/hr</td>
      <td>${Math.round(n.blockage * 100)}%</td>
      <td>${Math.round(n.imperviousness * 100)}%</td>
      <td>
        <button class="btn btn-sm" onclick="focusJunctionOnMap('${n.id}')">Map</button>
        <button class="btn btn-sm ${watched.has(n.id) ? 'btn-primary' : ''}" onclick="toggleWatchlist('${n.id}')">${watched.has(n.id) ? 'Watched' : 'Watch'}</button>
      </td>
    </tr>
  `).join('');
}

function renderEocCriticalList() {
  const el = document.getElementById('eocCriticalList');
  const sum = document.getElementById('eocWarSummary');
  if (!el) return;
  const crits = allNodes.filter((n) => n.class >= 2).sort((a, b) => b.flood_prob - a.flood_prob).slice(0, 5);
  if (sum) sum.textContent = `${allNodes.filter((n) => n.level === 'Critical').length} Critical and ${allNodes.filter((n) => n.level === 'High').length} High-risk junctions active at ${rain.value} mm/hr.`;
  el.innerHTML = crits.length
    ? crits.map((n) => `
      <div class="feed-card tone-${n.level === 'Critical' ? 'critical' : 'high'}">
        <div class="feed-meta">
          <span class="tag tag-${n.level === 'Critical' ? 'red' : 'amber'}">${esc(n.level.toUpperCase())}</span>
          <span>${Math.round(n.flood_prob * 100)}% Risk</span>
        </div>
        <div class="feed-title">${esc(n.name)}</div>
        <div class="feed-body">Drain ${n.drain_capacity} mm/hr · Blockage ${Math.round(n.blockage * 100)}%</div>
      </div>
    `).join('')
    : '<div class="text-muted" style="font-size:12.5px;">No Critical or High-risk junctions currently flagged.</div>';
}

/* ---------------- Safe Route ---------------- */
function onRouteDropdownChange() {
  startNode = routeStartSel.value || null;
  endNode = routeEndSel.value || null;
  if (startNode && endNode && startNode !== endNode) {
    fetchRoute();
  } else {
    routeL.clearLayers();
    if (startNode && endNode && startNode === endNode) {
      routeOut.textContent = 'Origin and Destination must be different junctions.';
    }
  }
  renderNetworkLayers();
}

function pickJunctionRoute(id, which) {
  if (which === 'start') { startNode = id; routeStartSel.value = id; }
  else { endNode = id; routeEndSel.value = id; }
  if (startNode && endNode && startNode !== endNode) fetchRoute();
  map.closePopup();
  renderNetworkLayers();
}

async function fetchRoute() {
  if (!startNode || !endNode || startNode === endNode) return;
  const res = await fetch(`/api/route?start=${startNode}&end=${endNode}&${qs()}`);
  const d = await res.json();
  if (d.error) { routeOut.textContent = d.error; return; }
  routeL.clearLayers();
  if (d.shortest.path.join() !== d.safe.path.join()) {
    L.polyline(d.shortest.coords, { color: '#94a3b8', weight: 4, dashArray: '6 8' }).addTo(routeL);
  }
  const line = L.polyline(d.safe.coords, { color: '#14b8a6', weight: 6 }).addTo(routeL);
  map.fitBounds(line.getBounds(), { padding: [45, 45] });
  routeOut.innerHTML = `
    <div><b>Safe Route:</b> ${d.safe.length_km} km (${esc(d.safe.worst_level)}) &mdash; ${esc(d.safe.path.join(' -> '))}</div>
    <div style="margin-top:3px;"><b>Shortest Route:</b> ${d.shortest.length_km} km (${esc(d.shortest.worst_level)})</div>
    <div class="text-accent" style="margin-top:4px;">${esc(d.message)}</div>
  `;
}

function clearRoute() {
  startNode = null;
  endNode = null;
  routeStartSel.value = '';
  routeEndSel.value = '';
  routeL.clearLayers();
  routeOut.textContent = 'Pick Origin and Destination above or click any 2 junctions on the map.';
  renderNetworkLayers();
}

/* ---------------- Right Column: Current Live Updates & Current News ---------------- */
function renderNewsList() {
  const list = document.getElementById('newsFeedList');
  if (!list) return;
  const items = newsFilter === 'ALL' ? latestNews : latestNews.filter((n) => n.category.includes(newsFilter));
  list.innerHTML = items.length
    ? items.map((item) => `
      <div class="feed-card">
        <div class="feed-meta">
          <span class="tag tag-${esc(item.tag_color)}">${esc(item.category)}</span>
          <span class="text-muted">${esc(item.time)}</span>
        </div>
        <div class="feed-title">${esc(item.title)}</div>
        <div class="feed-body">${esc(item.summary)}</div>
        <div class="feed-foot">Source: ${esc(item.source)}</div>
      </div>
    `).join('')
    : '<div class="text-muted" style="font-size:12.5px;">No bulletins in this category.</div>';
}

function setNewsFilter(cat, el) {
  newsFilter = cat;
  document.querySelectorAll('#pane-feed .filter-pill').forEach((p) => p.classList.remove('active'));
  el.classList.add('active');
  renderNewsList();
}

async function refreshPortalFeed() {
  const res = await fetch('/api/portal-feed?' + qs());
  const d = await res.json();
  feedUpdatedAt.textContent = d.generated_at;
  liveUpdatesList.innerHTML = d.live_updates.map((u) => `
    <div class="feed-card tone-${esc(u.tone)}">
      <div class="feed-meta">
        <span class="tag tag-${u.tone === 'critical' ? 'red' : u.tone === 'high' ? 'amber' : u.tone === 'teal' ? 'teal' : 'sky'}">${esc(u.badge)}</span>
        <span class="text-muted">${esc(u.time)}</span>
      </div>
      <div class="feed-title">${esc(u.title)}</div>
      <div class="feed-body">${esc(u.detail)}</div>
    </div>
  `).join('');
  latestNews = d.news || [];
  renderNewsList();
}

/* ---------------- Core Refresh Loop ---------------- */
async function refresh() {
  const res = await fetch('/api/network?' + qs());
  const d = await res.json();
  allNodes = d.nodes;
  byId = {};
  d.nodes.forEach((n) => { byId[n.id] = n; });

  populateLocationSelects(d.nodes);
  renderKpis(d.summary);
  renderDashboardOverview(d);
  renderTimeline(d.timeline);
  renderTicker(d);
  renderNetworkLayers(d.edges);
  renderEocCriticalList();
  if (activeView === 'streetrisk') renderStreetTable();
  if (activeView === 'rainfall') renderRainfallPanel();

  if (d.latest_broadcast) {
    if (lastBroadcastId !== null && d.latest_broadcast.id !== lastBroadcastId) {
      showCellBroadcastBanner(d.latest_broadcast, true);
    }
    lastBroadcastId = d.latest_broadcast.id;
  }

  if (d.new_alerts && d.new_alerts.length) {
    const hasCrit = d.new_alerts.some((a) => a.severity === 'Critical');
    playSoundAlarm(hasCrit ? 'siren' : 'chime');
    d.new_alerts.forEach((a) => showToast(`Flood Alert: ${a.location_name}`, a.message));
    await loadUserAlerts();
  } else if (typeof d.unread_count === 'number') {
    unreadCount = d.unread_count;
    updateAlertBadges();
  }

  if (startNode && endNode && startNode !== endNode) fetchRoute();
  refreshPortalFeed();
}

/* ---------------- Role Consoles: Drainage, EOC, Ward Engineer, System Admin ---------------- */
async function loadDrainageTasks() {
  const res = await fetch('/api/drainage');
  const d = await res.json();
  const list = document.getElementById('drainTasksList');
  if (!list) return;
  list.innerHTML = (d.tasks || []).map((t) => `
    <div class="feed-card tone-${t.status === 'Pending' ? 'critical' : t.status === 'Crew Dispatched' ? 'high' : 'info'}">
      <div class="feed-meta">
        <span class="tag tag-${t.status === 'Cleared' ? 'emerald' : t.status === 'Crew Dispatched' ? 'amber' : 'red'}">${esc(t.status.toUpperCase())}</span>
        <span>Updated ${esc(t.updated_at)} by ${esc(t.updated_by)}</span>
      </div>
      <div class="feed-title">${esc(t.location_name)} &mdash; ${esc(t.assigned_crew)}</div>
      <div class="feed-body" style="margin-bottom:6px;">${esc(t.issue)}</div>
      <div class="row">
        <button class="btn btn-sm" onclick="updateDrainStatus(${t.id}, '${t.location_id}', 'Crew Dispatched')">Dispatch Crew</button>
        <button class="btn btn-sm btn-primary" onclick="updateDrainStatus(${t.id}, '${t.location_id}', 'Cleared')">Mark Cleared</button>
      </div>
    </div>
  `).join('');
}

async function createDrainTask() {
  const locId = drainLocSel.value;
  const crew = drainCrewInput.value.trim() || 'Rapid Desilting Squad';
  const issue = drainIssueInput.value.trim() || 'Storm drain inspection & silt removal';
  await fetch('/api/drainage', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ location_id: locId, assigned_crew: crew, issue, status: 'Crew Dispatched' }),
  });
  drainIssueInput.value = '';
  showToast('Drainage Crew Dispatched', `${crew} assigned to ${byId[locId]?.name || locId}.`, true);
  loadDrainageTasks();
}

async function updateDrainStatus(taskId, locId, status) {
  await fetch('/api/drainage', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ task_id: taskId, location_id: locId, status }),
  });
  loadDrainageTasks();
  if (activeView === 'ward_engineer') loadEngineerConsole();
}

async function loadEocBroadcasts() {
  const res = await fetch('/api/broadcasts');
  const d = await res.json();
  const html = (d.broadcasts || []).map((b) => `
    <div class="feed-card tone-${b.severity === 'Critical' ? 'critical' : 'high'}">
      <div class="feed-meta">
        <span class="tag tag-${b.severity === 'Critical' ? 'red' : 'amber'}">${esc(b.severity.toUpperCase())} · ${esc(b.target_zone)}</span>
        <span>${esc(b.created_at)}</span>
      </div>
      <div class="feed-title">${esc(b.title)}</div>
      <div class="feed-body">${esc(b.message)}</div>
      <div class="feed-foot">Issued by ${esc(b.sender_name)} (${esc(b.sender_role)})</div>
    </div>
  `).join('');
  if (eocBroadcastHistory) eocBroadcastHistory.innerHTML = html;
  if (cmdBroadcastList) cmdBroadcastList.innerHTML = html;
}

async function submitMassBroadcast(e) {
  e.preventDefault();
  const res = await fetch('/api/broadcasts', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      target_zone: bcastZone.value,
      severity: bcastSeverity.value,
      sound_alarm: bcastSound.value === '1',
      title: bcastTitle.value,
      message: bcastMessage.value,
    }),
  });
  const d = await res.json();
  if (!res.ok) { showToast('Broadcast Error', d.error || 'Could not transmit broadcast.'); return; }
  bcastTitle.value = '';
  bcastMessage.value = '';
  showCellBroadcastBanner(d.broadcast, true);
  showToast('Mass Cell Broadcast Transmitted', `Delivered to all portal subscribers (${d.broadcast.target_zone}).`);
  loadEocBroadcasts();
  loadUserAlerts();
  refreshPortalFeed();
}

async function loadEngineerConsole() {
  const [repRes, drainRes] = await Promise.all([fetch('/api/reports'), fetch('/api/drainage')]);
  const repData = await repRes.json();
  const drainData = await drainRes.json();

  engReportsList.innerHTML = (repData.reports || []).map((r) => `
    <div class="feed-card tone-${r.severity === 'Critical' ? 'critical' : r.severity === 'High' ? 'high' : 'info'}">
      <div class="feed-meta">
        <span class="tag tag-${r.status === 'Resolved' ? 'emerald' : r.status === 'In Progress' ? 'amber' : 'red'}">${esc(r.status.toUpperCase())}</span>
        <span>${esc(r.created_at)} · Assigned: ${esc(r.assigned_engineer)}</span>
      </div>
      <div class="feed-title">${esc(r.location_name)} (${esc(r.category)})</div>
      <div class="feed-body" style="margin-bottom:6px;">${esc(r.note)}</div>
      <div class="row">
        <button class="btn btn-sm" onclick="setReportStatus(${r.id}, 'In Progress')">Assign &amp; Dispatch</button>
        <button class="btn btn-sm btn-primary" onclick="setReportStatus(${r.id}, 'Resolved')">Mark Resolved</button>
      </div>
    </div>
  `).join('');

  engDrainList.innerHTML = (drainData.tasks || []).map((t) => `
    <div class="feed-card">
      <div class="feed-meta">
        <span class="tag tag-${t.status === 'Cleared' ? 'emerald' : 'amber'}">${esc(t.status.toUpperCase())}</span>
        <span>${esc(t.updated_at)}</span>
      </div>
      <div class="feed-title">${esc(t.location_name)}</div>
      <div class="feed-body" style="margin-bottom:6px;">${esc(t.issue)} (${esc(t.assigned_crew)})</div>
      <button class="btn btn-sm btn-primary" onclick="updateDrainStatus(${t.id}, '${t.location_id}', 'Cleared')">Mark Cleared</button>
    </div>
  `).join('');
}

async function setReportStatus(id, status) {
  await fetch('/api/reports/status', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ report_id: id, status }),
  });
  loadEngineerConsole();
  refreshPortalFeed();
}

async function loadAdminConsole() {
  const res = await fetch('/api/admin/overview');
  const d = await res.json();
  const m = d.metrics || {};
  adminMetricsBox.innerHTML = `
    <div class="telemetry-list">
      <div class="telemetry-row"><span>ML Model</span><strong>${esc(m.model_name || 'Random Forest')}</strong></div>
      <div class="telemetry-row"><span>ML Test Accuracy</span><strong class="text-accent">${((m.ml_accuracy || 0) * 100).toFixed(2)}%</strong></div>
      <div class="telemetry-row"><span>Rule Baseline Accuracy</span><strong style="color:#d97706;">${((m.formula_accuracy || 0) * 100).toFixed(2)}%</strong></div>
      <div class="telemetry-row"><span>Total Reports / Drain Tasks</span><strong>${d.reports_count} / ${d.drain_tasks_count}</strong></div>
    </div>
  `;
  adminUsersCount.textContent = `${(d.users || []).length} Registered Users · ${(d.broadcasts || []).length} Broadcasts Logged`;
  adminUsersBody.innerHTML = (d.users || []).map((u) => `
    <tr>
      <td><b>${esc(u.full_name)}</b><div class="text-muted" style="font-size:11.5px;">@${esc(u.username)}</div></td>
      <td><div>${esc(u.mobile || 'N/A')}</div><div class="text-accent" style="font-size:11.5px;">${esc(u.email || '')}</div></td>
      <td style="max-width:190px; font-size:11px;">${esc(u.address || 'Bengaluru')}</td>
      <td>
        <select onchange="changeUserRole(${u.id}, this.value)" style="width:175px;">
          ${(d.valid_roles || []).map((r) => `<option value="${esc(r)}" ${r === u.role ? 'selected' : ''}>${esc(r)}</option>`).join('')}
        </select>
      </td>
      <td>${(u.watchlist || []).length} zones</td>
    </tr>
  `).join('');
}

async function changeUserRole(userId, newRole) {
  const res = await fetch('/api/admin/user-role', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ user_id: userId, role: newRole }),
  });
  if (res.ok) showToast('Role Updated', `User role changed to ${newRole}.`, true);
}

/* ---------------- Auth, Password Modal, Watchlist & User Alerts ---------------- */
function updateAlertBadges() {
  const bell = document.getElementById('bellBadge');
  const tabBadge = document.getElementById('tabAlertBadge');
  if (unreadCount > 0) {
    bell.style.display = 'inline-block';
    bell.textContent = unreadCount;
    tabBadge.style.display = 'inline-block';
    tabBadge.textContent = unreadCount;
  } else {
    bell.style.display = 'none';
    tabBadge.style.display = 'none';
  }
}

function renderAuthUI() {
  const area = document.getElementById('authHeaderArea');
  const guestBox = document.getElementById('alertsGuestBox');
  const userBox = document.getElementById('alertsUserBox');
  const repGuest = document.getElementById('reportGuestHint');
  const repForm = document.getElementById('reportForm');

  if (currentUser) {
    const initials = currentUser.full_name.split(' ').map((x) => x[0]).join('').slice(0, 2).toUpperCase();
    const homeName = byId[currentUser.home_location_id]?.name || currentUser.home_location_id;
    area.innerHTML = `
      <div class="user-chip">
        <div class="user-avatar">${esc(initials)}</div>
        <div>
          <div style="font-weight:700; line-height:1.1;">${esc(currentUser.full_name)}</div>
          <div style="font-size:11.5px; color:#99f6e4;">${esc(currentUser.role)} · ${esc(homeName.split(' (')[0])}</div>
        </div>
      </div>
      <button class="btn btn-sm btn-danger" onclick="logoutUser()">Sign Out</button>
    `;
    guestBox.style.display = 'none';
    userBox.style.display = 'flex';
    repGuest.style.display = 'none';
    repForm.style.display = 'block';
    userProfileSummary.innerHTML = `Mobile: <b>${esc(currentUser.mobile || 'N/A')}</b> · Gmail: <b>${esc(currentUser.email || 'N/A')}</b><br>${esc(currentUser.address || '')}`;
    prefHomeLoc.value = currentUser.home_location_id;
    prefMinLevel.value = currentUser.min_alert_level;

    watchChips.innerHTML = (currentUser.watchlist || []).map((id) => {
      const nm = byId[id]?.name || id;
      return `<span class="watch-chip">${esc(nm.split(' (')[0])} <button title="Remove" onclick="toggleWatchlist('${id}')">&times;</button></span>`;
    }).join('');
  } else {
    area.innerHTML = `<a href="/login" class="btn btn-primary" style="text-decoration:none;">Sign In / Register</a>`;
    guestBox.style.display = 'block';
    userBox.style.display = 'none';
    repGuest.style.display = 'block';
    repForm.style.display = 'none';
  }
  updateAlertBadges();
  renderUserAlerts();
  if (allNodes.length) renderNetworkLayers();
}

function renderUserAlerts() {
  const list = document.getElementById('userAlertsList');
  if (!list) return;
  if (!currentUser) { list.innerHTML = ''; return; }
  list.innerHTML = userAlerts.length
    ? userAlerts.map((a) => `
      <div class="alert-item ${a.is_read ? '' : 'unread'}">
        <div class="feed-meta">
          <span class="tag tag-${a.severity === 'Critical' ? 'red' : a.severity === 'High' ? 'amber' : a.severity === 'Medium' ? 'sky' : 'emerald'}">${esc(a.severity.toUpperCase())}</span>
          <span class="text-muted">${esc(a.created_at)}</span>
        </div>
        <div class="feed-title">${esc(a.location_name)}</div>
        <div class="feed-body">${esc(a.message)}</div>
      </div>
    `).join('')
    : '<div class="text-muted" style="font-size:12.5px;">No alerts triggered yet for your watched junctions.</div>';
}

async function loadSession() {
  const res = await fetch('/api/me');
  const d = await res.json();
  if (d.authenticated) {
    currentUser = d.user;
    userAlerts = d.alerts || [];
    unreadCount = d.unread_count || 0;
  } else {
    currentUser = null;
    userAlerts = [];
    unreadCount = 0;
  }
  renderAuthUI();
}

async function loadUserAlerts() {
  const res = await fetch('/api/alerts');
  const d = await res.json();
  userAlerts = d.alerts || [];
  unreadCount = d.unread_count || 0;
  updateAlertBadges();
  renderUserAlerts();
}

async function markAllAlertsRead() {
  const res = await fetch('/api/alerts/read', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({}),
  });
  if (res.ok) {
    const d = await res.json();
    userAlerts = d.alerts || [];
    unreadCount = d.unread_count || 0;
    updateAlertBadges();
    renderUserAlerts();
  }
}

async function toggleWatchlist(locationId) {
  if (!currentUser) { openAuthModal('login'); return; }
  const res = await fetch('/api/watchlist', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ location_id: locationId, action: 'toggle' }),
  });
  if (res.ok) {
    const d = await res.json();
    currentUser = d.user;
    renderAuthUI();
    if (activeView === 'streetrisk') renderStreetTable();
    const nm = byId[locationId]?.name || locationId;
    const isNowWatched = currentUser.watchlist.includes(locationId);
    showToast('Watchlist Updated', `${nm} ${isNowWatched ? 'added to' : 'removed from'} your alerts.`, true);
  }
}

async function saveAlertPrefs() {
  if (!currentUser) return;
  const res = await fetch('/api/watchlist', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      home_location_id: prefHomeLoc.value,
      min_alert_level: prefMinLevel.value,
      sound_enabled: soundAlertsEnabled,
    }),
  });
  if (res.ok) {
    const d = await res.json();
    currentUser = d.user;
    renderAuthUI();
    showToast('Preferences Saved', 'Alert home zone and threshold updated.', true);
    refresh();
  }
}

function openAuthModal(tab = 'login') {
  authErr.textContent = '';
  switchAuthTab(tab);
  authModal.classList.add('open');
}

function closeAuthModal() { authModal.classList.remove('open'); }

function switchAuthTab(tab) {
  tabLoginBtn.classList.toggle('active', tab === 'login');
  tabRegBtn.classList.toggle('active', tab === 'register');
  loginFormBox.style.display = tab === 'login' ? 'block' : 'none';
  registerFormBox.style.display = tab === 'register' ? 'block' : 'none';
}

async function modalSubmitLogin(e) {
  e.preventDefault();
  authErr.textContent = '';
  const res = await fetch('/api/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ identifier: modalLoginId.value, password: modalLoginPass.value }),
  });
  const d = await res.json();
  if (!res.ok) { authErr.textContent = d.error || 'Invalid credentials.'; return; }
  currentUser = d.user;
  userAlerts = d.alerts || [];
  unreadCount = d.unread_count || 0;
  closeAuthModal();
  renderAuthUI();
  playSoundAlarm('chime');
  showToast('Signed In', `Welcome ${currentUser.full_name}!`, true);
  refresh();
}

async function modalSubmitRegister(e) {
  e.preventDefault();
  authErr.textContent = '';
  const res = await fetch('/api/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      full_name: regFullName.value,
      mobile: regMobileNum.value,
      email: regGmail.value,
      address: regAddr.value,
      home_location_id: regHomeLoc.value,
      min_alert_level: regMinLevel.value,
      password: regPwd.value,
    }),
  });
  const d = await res.json();
  if (!res.ok) { authErr.textContent = d.error || 'Registration failed.'; return; }
  currentUser = d.user;
  userAlerts = d.alerts || [];
  unreadCount = d.unread_count || 0;
  closeAuthModal();
  renderAuthUI();
  playSoundAlarm('chime');
  showToast('Account Created', `Welcome ${currentUser.full_name}! Sound alerts active.`, true);
  refresh();
}

async function demoLogin(username) {
  const res = await fetch('/api/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ identifier: username, password: 'demo1234' }),
  });
  const d = await res.json();
  if (res.ok) {
    currentUser = d.user;
    userAlerts = d.alerts || [];
    unreadCount = d.unread_count || 0;
    closeAuthModal();
    renderAuthUI();
    playSoundAlarm('chime');
    showToast('Signed In', `${currentUser.full_name} (${currentUser.role}) active.`, true);
    refresh();
  }
}

async function logoutUser() {
  await fetch('/api/logout', { method: 'POST' });
  currentUser = null;
  userAlerts = [];
  unreadCount = 0;
  renderAuthUI();
  showToast('Signed Out', 'Viewing public portal.', true);
}

async function submitCitizenReport(e) {
  e.preventDefault();
  reportMsg.textContent = '';
  const res = await fetch('/api/report', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      location_id: reportLocSel.value,
      category: reportCatSel.value,
      severity: reportSevSel.value,
      note: reportNote.value,
    }),
  });
  const d = await res.json();
  if (!res.ok) {
    reportMsg.style.color = '#dc2626';
    reportMsg.textContent = d.error || 'Could not submit report.';
    return;
  }
  reportNote.value = '';
  reportMsg.style.color = '#0f766e';
  reportMsg.textContent = 'Report published to Current Live Updates!';
  showToast('Incident Reported', 'Your field update is now live in Current Live Updates.', true);
  await refreshPortalFeed();
  switchRightTab('feed');
}

// Initialize portal
attachMapToView('overview');
loadSession().then(refresh);
setInterval(refresh, 25000);
