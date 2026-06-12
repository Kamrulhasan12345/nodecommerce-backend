const API = '/dashboard';

async function fetchJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status}: ${r.statusText}`);
  return r.json();
}

function ago(hours) {
  if (hours === null || hours === undefined) return '—';
  if (hours < 1) return `${Math.round(hours * 60)}m ago`;
  if (hours < 24) return `${Math.round(hours)}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

function statusBadge(s) {
  if (s === 'completed') return '<span class="badge badge-ok">ok</span>';
  if (s === 'running') return '<span class="badge badge-warn">running</span>';
  return '<span class="badge badge-err">' + s + '</span>';
}

function showPage(id) {
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  document.getElementById(id).classList.add('active');
  document.querySelectorAll('.app-header nav a').forEach(a => a.classList.remove('active'));
  const link = document.querySelector(`.app-header nav a[data-page="${id}"]`);
  if (link) link.classList.add('active');
}

// ─── Dashboard ──────────────────────────────────────────────
async function loadDashboard() {
  const el = document.getElementById('page-dashboard');
  el.innerHTML = '<div class="loading">Loading dashboard</div>';
  try {
    const data = await fetchJSON(API + '/summary');
    el.innerHTML = `
      <div class="metrics">
        <div class="metric"><div class="value">${data.node_count}</div><div class="label">Nodes (Upazilas)</div></div>
        <div class="metric"><div class="value">${data.product_count}</div><div class="label">Products</div></div>
        <div class="metric"><div class="value">${data.district_count}</div><div class="label">Districts</div></div>
        <div class="metric"><div class="value">${(data.total_forecasts / 1000).toFixed(1)}k</div><div class="label">Forecasts</div></div>
        <div class="metric"><div class="value">${data.total_inventory_items}</div><div class="label">Inventory Records</div></div>
      </div>
      <div class="card">
        <h2>Model</h2>
        <table>
          <tr><th>Trained</th><td>${data.model_info.trained_date || '—'}</td></tr>
          <tr><th>CV MAE</th><td>${data.model_info.cv_mae ?? '—'}</td></tr>
          <tr><th>Best Iteration</th><td>${data.model_info.best_iteration ?? '—'}</td></tr>
        </table>
      </div>
      <div class="card">
        <h2>Pipeline Status</h2>
        <div class="table-wrap"><table>
          <tr><th>Job</th><th>Status</th><th>Last Run</th><th>Age</th></tr>
          ${data.pipeline_status.map(p => `
            <tr>
              <td>${p.job_name}</td>
              <td>${statusBadge(p.status)}</td>
              <td>${p.last_run || '—'}</td>
              <td>${ago(p.age_hours)}</td>
            </tr>
          `).join('')}
        </table></div>
      </div>
    `;
  } catch (e) {
    el.innerHTML = `<div class="card"><p style="color:#fca5a5">Error: ${e.message}</p></div>`;
  }
}

// ─── Forecast Map ───────────────────────────────────────────
async function loadForecastMap() {
  const el = document.getElementById('page-forecast-map');
  el.innerHTML = '<div class="filters"><select id="map-metric"><option value="demand">Demand</option><option value="inventory">Inventory</option><option value="surplus">Surplus/Deficit</option></select></div><div id="map"></div><div id="map-legend" class="legend" style="margin-top:12px"></div>';
  try {
    const districts = await fetchJSON('/static/data/districts.json');
    const agg = await fetchJSON(API + '/forecast-map-aggregated');
    const detail = await fetchJSON(API + '/forecast-map');

    const map = L.map('map', { zoomControl: true }).setView([23.7, 90.35], 7);
    L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OSM</a>, &copy; CartoDB',
      maxZoom: 10,
    }).addTo(map);

    const metricSelect = document.getElementById('map-metric');

    function getVal(d) {
      const m = metricSelect.value;
      if (m === 'demand') return d.avg_demand || 0;
      if (m === 'inventory') return d.avg_inventory || 0;
      return d.surplus_deficit || 0;
    }

    function getColor(v, allVals) {
      const absVals = allVals.map(x => Math.abs(x));
      const maxAbs = Math.max(...absVals, 1);
      const ratio = v / maxAbs;
      if (metricSelect.value === 'surplus') {
        if (v >= 0) return `rgba(34,197,94,${0.5 + 0.5 * Math.min(ratio, 1)})`;
        return `rgba(239,68,68,${0.5 + 0.5 * Math.min(Math.abs(ratio), 1)})`;
      }
      return `rgba(56,189,248,${0.5 + 0.5 * Math.min(ratio, 1)})`;
    }

    function render() {
      const values = agg.map(getVal);
      const maxAbs = Math.max(...values.map(Math.abs), 1);

      agglookup = {};
      agg.forEach(d => { agglookup[d.district] = d; });
      detaillookup = {};
      detail.forEach(d => { if (!detaillookup[d.district]) detaillookup[d.district] = []; detaillookup[d.district].push(d); });

      map.eachLayer(l => { if (l._isMarker) map.removeLayer(l); });

      districts.forEach(d => {
        const info = agglookup[d.id];
        if (!info) return;
        const val = getVal(info);
        const color = getColor(val, values);
        const pts = detaillookup[d.id] || [];
        const size = Math.max(3, Math.min(8, Math.sqrt(Math.abs(val)) * 0.4));

        const marker = L.circleMarker([d.lat, d.lng], {
          radius: size, color: '#fff', weight: 1, fillColor: color, fillOpacity: 0.85,
        }).addTo(map);
        marker._isMarker = true;

        marker.bindPopup(`
          <b>${d.id}</b> (${d.div})<br>
          Nodes: ${info.node_count}<br>
          Avg Demand: ${(info.avg_demand || 0).toFixed(1)}<br>
          Total Demand: ${(info.total_demand || 0).toFixed(0)}<br>
          Avg Inventory: ${(info.avg_inventory || 0).toFixed(1)}<br>
          Surplus/Deficit: <b>${(info.surplus_deficit || 0).toFixed(1)}</b>
          ${pts.length > 0 ? `<hr style="border-color:#334155;margin:6px 0">Top nodes:<br>${pts.slice(0,5).map(p => `${p.name}: ${p.p90_final?.toFixed(0) || '?'}`).join('<br>')}` : ''}
        `);
      });

      const legend = document.getElementById('map-legend');
      const m = metricSelect.value;
      legend.innerHTML = `
        <div style="margin-bottom:6px;font-weight:600">${m === 'demand' ? 'Avg Demand' : m === 'inventory' ? 'Avg Inventory' : 'Surplus (green) / Deficit (red)'}</div>
        <div class="legend-item"><span class="legend-dot" style="background:rgba(56,189,248,0.9)"></span> High</div>
        <div class="legend-item"><span class="legend-dot" style="background:rgba(56,189,248,0.4)"></span> Medium</div>
        <div class="legend-item"><span class="legend-dot" style="background:rgba(56,189,248,0.2)"></span> Low</div>
        ${m === 'surplus' ? '<div class="legend-item"><span class="legend-dot" style="background:rgba(239,68,68,0.7)"></span> Deficit</div>' : ''}
        <div style="margin-top:6px;color:#64748b;font-size:11px">Circle size ≈ magnitude</div>
      `;
    }

    metricSelect.addEventListener('change', render);
    render();
  } catch (e) {
    el.innerHTML = `<div class="card"><p style="color:#fca5a5">Error: ${e.message}</p></div>`;
  }
}

// ─── Routes ─────────────────────────────────────────────────
async function loadRoutes() {
  const el = document.getElementById('page-routes');
  el.innerHTML = '<div id="route-map" style="height:500px;border-radius:12px;border:1px solid #334155;margin-bottom:16px"></div><div class="card"><h2>Recent ACO Runs</h2><div id="route-table" class="loading">Loading routes</div></div>';
  try {
    const routes = await fetchJSON(API + '/recent-routes');
    const districts = await fetchJSON('/static/data/districts.json');
    const distMap = {};
    districts.forEach(d => { distMap[d.id] = d; });

    const map = L.map('route-map').setView([23.7, 90.35], 7);
    L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OSM</a>, &copy; CartoDB',
      maxZoom: 10,
    }).addTo(map);

    routes.forEach((r, idx) => {
      if (!r.nodes_ordered) return;
      const nodes = typeof r.nodes_ordered === 'string' ? JSON.parse(r.nodes_ordered) : r.nodes_ordered;
      if (!nodes || nodes.length < 2) return;

      const coords = nodes.map(n => {
        const d = distMap[n] || distMap[n.split(':')[0]];
        return d ? [d.lat, d.lng] : null;
      }).filter(c => c);

      if (coords.length < 2) return;

      const color = ['#38bdf8', '#f472b6', '#34d399', '#fbbf24', '#a78bfa'][idx % 5];
      L.polyline(coords, { color, weight: 2, opacity: 0.6, dashArray: '8,6' })
        .addTo(map)
        .bindPopup(`Run: ${r.run_id?.slice(0, 8)}...<br>Cost: ${r.total_cost?.toFixed(2) || '?'}<br>Rank: ${r.rank}`);
    });

    // Add district labels
    districts.forEach(d => {
      L.circleMarker([d.lat, d.lng], { radius: 4, color: '#64748b', fillColor: '#1e293b', fillOpacity: 0.8, weight: 1 })
        .addTo(map)
        .bindPopup(`<b>${d.id}</b>`);
    });

    document.getElementById('route-table').innerHTML = `
      <div class="table-wrap"><table>
        <tr><th>Run ID</th><th>Type</th><th>Cost</th><th>Nodes</th><th>Date</th></tr>
        ${routes.map(r => `
          <tr>
            <td>${(r.run_id || '').slice(0, 10)}...</td>
            <td>${r.trigger_type || '—'}</td>
            <td>${r.total_cost?.toFixed(2) || '—'}</td>
            <td>${r.nodes_ordered ? (typeof r.nodes_ordered === 'string' ? JSON.parse(r.nodes_ordered) : r.nodes_ordered).length : '—'}</td>
            <td>${r.created_at ? new Date(r.created_at).toLocaleDateString() : '—'}</td>
          </tr>
        `).join('')}
      </table></div>
    `;
  } catch (e) {
    el.innerHTML = `<div class="card"><p style="color:#fca5a5">Error: ${e.message}</p></div>`;
  }
}

// ─── Init ───────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.app-header nav a').forEach(a => {
    a.addEventListener('click', e => {
      e.preventDefault();
      showPage(a.dataset.page);
      const loader = { dashboard: loadDashboard, 'forecast-map': loadForecastMap, routes: loadRoutes }[a.dataset.page];
      if (loader) loader();
    });
  });
  showPage('dashboard');
  loadDashboard();
});
