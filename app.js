(function () {
  const ROLL_STORAGE_KEY = 'kanagasri_roll_number';
  const DEFAULT_ROLL_NUMBER = 'RA25315050002';
  const API_BASE =
    window.location.protocol === 'file:' ||
    (window.location.port && window.location.port !== '5000')
      ? 'http://127.0.0.1:5000'
      : '';

  const state = {
    rollNumber: sessionStorage.getItem(ROLL_STORAGE_KEY) || '',
    route: parseHashRoute(),
    section: 'stock',
    subtab: 'stock',
    searchQuery: '',
    statusFilter: 'all',
    payload: null,
    editingCode: null,
    deleteTarget: null,
    selectedSourceFile: 'kanagasri_pharmacy.py',
    sourceData: null,
    highlightLines: new Set(),
    announcedInitialAlerts: false,
    previousLowSet: new Set(),
    lastSeenCodeId: null,
  };

  function escapeHtml(value) {
    return String(value ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#39;');
  }

  function formatRs(amount) {
    const num = Number(amount);
    const safe = Number.isFinite(num) ? num : 0;
    return `Rs. ${safe.toLocaleString('en-IN', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })}`;
  }

  function normalizeText(text) {
    return String(text || '').trim().replace(/\s+/g, ' ').toLowerCase();
  }

  function parseHashRoute() {
    const hash = window.location.hash;
    const savedRoll = sessionStorage.getItem('kanagasri_roll_number') || '';
    if (hash.startsWith('#/workspace') && savedRoll) return 'workspace';
    return 'opening';
  }

  function navigate(route, section) {
    state.route = route;
    if (section) {
      state.section = section;
    }
    const target = route === 'workspace' ? `#/workspace` : '#/';
    if (window.location.hash !== target) {
      window.location.hash = target;
    }
    renderAll();
    if (section === 'source' && !state.sourceData) {
      void loadSourceFile(state.selectedSourceFile);
    }
  }

  function pushToast(title, message, tone) {
    const stack = document.getElementById('toast-stack');
    const toast = document.createElement('div');
    toast.className = `toast toast-${tone || 'info'}`;
    toast.setAttribute('role', 'alert');
    toast.innerHTML = `
      <div>
        <strong>${escapeHtml(title)}</strong>
        <p>${escapeHtml(message)}</p>
      </div>
      <button type="button" class="close-btn" aria-label="Dismiss">&times;</button>
    `;
    toast.querySelector('.close-btn').addEventListener('click', () => toast.remove());
    stack.appendChild(toast);
    while (stack.children.length > 4) {
      stack.firstElementChild.remove();
    }
    window.setTimeout(() => toast.remove(), 5500);
  }

  async function apiJson(url, options) {
    const res = await fetch(`${API_BASE}${url}`, {
      headers: { 'Content-Type': 'application/json' },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  function applyStatePayload(payload) {
    state.payload = payload;
    handleLiveNotifications(payload);
    renderAll();
    if (state.route === 'workspace' && state.section === 'source') {
      void loadSourceFile(state.selectedSourceFile, true);
    }
  }

  function handleLiveNotifications(payload) {
    const alerts = payload.low_stock_alerts || [];
    const nextSet = new Set(alerts.map((a) => normalizeText(a.name)));

    if (state.route === 'workspace' && !state.announcedInitialAlerts && alerts.length > 0) {
      state.announcedInitialAlerts = true;
      pushToast(
        `Low-Stock Alert (${alerts.length})`,
        alerts.slice(0, 3).map((a) => `${a.name} (${a.total_quantity} left)`).join(', '),
        'warning'
      );
    } else if (state.announcedInitialAlerts) {
      for (const item of alerts) {
        if (!state.previousLowSet.has(normalizeText(item.name))) {
          pushToast(
            item.total_quantity === 0 ? 'Out of Stock Alert' : 'Low-Stock Alert Triggered',
            `${item.name} now has ${item.total_quantity} unit(s) remaining.`,
            item.total_quantity === 0 ? 'danger' : 'warning'
          );
        }
      }
    }
    state.previousLowSet = nextSet;

    const latestCode = (payload.code_events || [])[0];
    if (latestCode && latestCode.id !== state.lastSeenCodeId) {
      const firstInit = state.lastSeenCodeId === null;
      state.lastSeenCodeId = latestCode.id;
      if (!firstInit) {
        pushToast(
          latestCode.syntax_ok ? 'Backend Code Reloaded' : 'Python Syntax Error',
          latestCode.syntax_ok
            ? `${latestCode.file} saved (+${latestCode.added}/-${latestCode.removed} lines)`
            : `${latestCode.file}: ${latestCode.error}`,
          latestCode.syntax_ok ? 'success' : 'danger'
        );
      }
    }
  }

  function connectEventStream() {
    const sseChip = document.getElementById('sse-status-chip');
    const sseLabel = document.getElementById('sse-status-label');
    const es = new EventSource(`${API_BASE}/api/stream`);

    es.addEventListener('state_update', (event) => {
      try {
        const parsed = JSON.parse(event.data);
        sseChip.classList.remove('disconnected');
        sseLabel.textContent = 'Live';
        applyStatePayload(parsed);
      } catch {
        // ignore malformed keepalive
      }
    });

    es.onopen = () => {
      sseChip.classList.remove('disconnected');
      sseLabel.textContent = 'Live';
    };

    es.onerror = () => {
      sseChip.classList.add('disconnected');
      sseLabel.textContent = 'Reconnecting';
    };
  }

  function buildMarqueeHtml(alerts) {
    if (!alerts || alerts.length === 0) {
      return `
        <div class="marquee-bar healthy" role="status">
          <span>All stocked medicines at Kanagasri Medical are above low-stock thresholds.</span>
        </div>
      `;
    }

    const repeatCount = Math.max(4, Math.ceil(10 / alerts.length));
    const repeated = [];
    for (let i = 0; i < repeatCount; i += 1) {
      repeated.push(...alerts);
    }

    const groupHtml = repeated
      .map((item) => {
        const isOut = item.total_quantity === 0;
        return `
          <span class="marquee-item">
            <span class="ticker-pill ${isOut ? 'out' : 'low'}">${isOut ? 'Out of Stock' : 'Low Stock'}</span>
            <strong>${escapeHtml(item.name)}</strong>
            <span class="tabular">(${item.total_quantity} left)</span>
            <span class="ticker-sep" aria-hidden="true">&bull;</span>
          </span>
        `;
      })
      .join('');

    return `
      <div class="marquee-bar" role="region" aria-label="Low-stock medicine ticker">
        <button type="button" class="marquee-label" data-jump-low="1">
          Low Stock (${alerts.length})
        </button>
        <div class="marquee-viewport">
          <div class="marquee-track">
            <div class="marquee-group">${groupHtml}</div>
            <div class="marquee-group" aria-hidden="true">${groupHtml}</div>
          </div>
        </div>
      </div>
    `;
  }

  function renderStatusBadge(status) {
    if (status === 'OUT OF STOCK' || status === 'EXPIRED') {
      return `<span class="badge badge-danger">${escapeHtml(status)}</span>`;
    }
    if (status === 'LOW STOCK' || status === 'EXPIRING SOON') {
      return `<span class="badge badge-warn">${escapeHtml(status)}</span>`;
    }
    return `<span class="badge badge-ok">${escapeHtml(status)}</span>`;
  }

  function renderAll() {
    const effectiveRoute = state.rollNumber && state.route === 'workspace' ? 'workspace' : 'opening';
    document.getElementById('opening-view').classList.toggle('hidden', effectiveRoute !== 'opening');
    document.getElementById('workspace-view').classList.toggle('hidden', effectiveRoute !== 'workspace');

    const rollBadge = document.getElementById('header-roll-badge');
    if (rollBadge) {
      rollBadge.textContent = state.rollNumber ? `Roll: ${state.rollNumber}` : '';
      rollBadge.classList.toggle('hidden', !state.rollNumber);
    }

    if (!state.payload) return;

    const data = state.payload;
    const alerts = data.low_stock_alerts || [];
    const mod = data.module_status || {};

    // Workspace Marquee & Header
    document.getElementById('workspace-marquee').innerHTML = buildMarqueeHtml(alerts);
    document.getElementById('backend-health-text').textContent = mod.syntax_ok
      ? `Python ${data.python_version || '3'} · kanagasri_pharmacy.py (${mod.reload_count} reload${mod.reload_count === 1 ? '' : 's'})`
      : `Syntax check issue in kanagasri_pharmacy.py`;

    document.getElementById('nav-activity-count').textContent = String(
      (data.activity_events || []).length
    );

    const syntaxBanner = document.getElementById('syntax-error-banner');
    syntaxBanner.classList.toggle('hidden', Boolean(mod.syntax_ok));
    if (!mod.syntax_ok) {
      document.getElementById('syntax-error-text').textContent = mod.error || 'Syntax error detected.';
    }

    // Navigation Sections
    document.querySelectorAll('.nav-tab').forEach((tab) => {
      tab.classList.toggle('active', tab.dataset.section === state.section);
    });
    document.getElementById('section-stock').classList.toggle('hidden', state.section !== 'stock');
    document.getElementById('section-activity').classList.toggle('hidden', state.section !== 'activity');
    document.getElementById('section-structures').classList.toggle('hidden', state.section !== 'structures');
    document.getElementById('section-source').classList.toggle('hidden', state.section !== 'source');

    renderNotifications(alerts);
    renderStockSection(data);
    renderActivitySection(data);
    renderStructuresSection(data);
  }

  function renderNotifications(alerts) {
    const btn = document.getElementById('notif-btn');
    const badge = document.getElementById('notif-count');
    const list = document.getElementById('notif-list');
    const footer = document.getElementById('notif-footer');
    const count = alerts.length;

    btn.classList.toggle('has-alerts', count > 0);
    badge.classList.toggle('hidden', count === 0);
    badge.textContent = String(count);
    footer.classList.toggle('hidden', count === 0);

    if (count === 0) {
      list.innerHTML = `
        <div class="empty-state" style="padding: 24px 14px;">
          <strong>No low-stock alerts</strong>
          <p>All medicines are above reorder threshold.</p>
        </div>
      `;
      return;
    }

    list.innerHTML = alerts
      .map(
        (item) => `
          <div class="notif-item">
            <div>
              <strong style="font-size: 13px;">${escapeHtml(item.name)}</strong>
              <p class="tabular" style="margin: 2px 0 0; font-size: 11px; color: var(--ink-muted);">
                Threshold: ${item.threshold} units
              </p>
            </div>
            <span class="badge ${item.total_quantity === 0 ? 'badge-danger' : 'badge-warn'} tabular">
              ${item.total_quantity === 0 ? 'Out of Stock' : `${item.total_quantity} left`}
            </span>
          </div>
        `
      )
      .join('');
  }

  function renderStockSection(data) {
    const summary = data.summary || {};
    const alerts = data.low_stock_alerts || [];
    const medicines = data.medicines || [];
    const uniqueItems = data.unique_medicines || [];
    const expiryItems = data.expiry_flagged || [];
    const sales = data.sales_ledger || [];

    // KPI Cards
    document.getElementById('kpi-unique').textContent = String(summary.unique_medicines || 0);
    document.getElementById('kpi-batches').textContent = `${summary.total_batches || 0} batches · ${summary.total_units || 0} units`;
    document.getElementById('kpi-stock-value').textContent = formatRs(summary.total_stock_value);
    document.getElementById('kpi-avg-price').textContent = `Avg unit: ${formatRs(summary.average_unit_price)}`;
    document.getElementById('kpi-sales-value').textContent = formatRs(summary.total_sales_revenue);
    document.getElementById('kpi-sales-meta').textContent = `${summary.total_units_sold || 0} units across ${summary.total_sales_count || 0} sales`;
    document.getElementById('kpi-low-count').textContent = String(alerts.length);
    document.getElementById('kpi-low-btn').classList.toggle('has-alerts', alerts.length > 0);
    document.getElementById('kpi-low-meta').textContent =
      alerts.length > 0 ? 'Click to filter low stock' : 'All healthy';

    const inlineLow = document.getElementById('inline-low-banner');
    const showLow = alerts.length > 0 && state.statusFilter !== 'low';
    inlineLow.classList.toggle('hidden', !showLow);
    if (showLow) {
      const names = alerts.slice(0, 3).map((a) => `${a.name} (${a.total_quantity} left)`).join(', ');
      const more = alerts.length > 3 ? ` and ${alerts.length - 3} more` : '';
      document.getElementById('inline-low-text').innerHTML =
        `<strong>Low-stock notification:</strong> ${escapeHtml(names)}${escapeHtml(more)}.`;
    }

    // Subtab Counts & Pills
    document.getElementById('subcount-stock').textContent = String(medicines.length);
    document.getElementById('subcount-unique').textContent = String(uniqueItems.length);
    document.getElementById('subcount-expiry').textContent = String(expiryItems.length);
    document.getElementById('subcount-sales').textContent = String(sales.length);

    document.querySelectorAll('.subtab-btn').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.subtab === state.subtab);
    });
    document.querySelectorAll('.filter-pill').forEach((pill) => {
      pill.classList.toggle('active', pill.dataset.filter === state.statusFilter);
    });
    document.getElementById('stock-filter-bar').classList.toggle('hidden', state.subtab === 'sales' || state.subtab === 'expiry');
    document.getElementById('clear-search-btn').classList.toggle('hidden', !state.searchQuery);
    document.getElementById('open-sell-btn').disabled = medicines.every((m) => m.quantity === 0);

    const contextBar = document.getElementById('subtab-context-bar');
    const content = document.getElementById('stock-content');
    const q = normalizeText(state.searchQuery);

    if (state.subtab === 'stock') {
      contextBar.classList.add('hidden');
      const filtered = medicines.filter((m) => {
        if (q && !m.normalized_name.includes(q) && !m.code.toLowerCase().includes(q)) return false;
        if (state.statusFilter === 'low') return m.is_low_stock;
        if (state.statusFilter === 'out') return m.is_out_of_stock;
        if (state.statusFilter === 'expiring') {
          return m.expiry_state === 'EXPIRED' || m.expiry_state === 'EXPIRING SOON';
        }
        return true;
      });

      if (filtered.length === 0) {
        content.innerHTML = `
          <div class="empty-state">
            <strong>No matching medicines</strong>
            <p>Adjust your search query or status filter, or add a new medicine batch.</p>
          </div>
        `;
      } else {
        const rows = filtered
          .map(
            (m) => `
              <tr>
                <td class="mono">${escapeHtml(m.code)}</td>
                <td class="cell-strong">${escapeHtml(m.name)}</td>
                <td class="text-right tabular">${escapeHtml(formatRs(m.price))}</td>
                <td class="text-right tabular cell-strong">${m.quantity}</td>
                <td class="tabular">${escapeHtml(m.expiry)}</td>
                <td>${renderStatusBadge(m.status)}</td>
                <td class="text-right">
                  <div class="row-actions">
                    <button type="button" class="btn btn-soft btn-xs" data-sell-code="${escapeHtml(m.code)}" ${m.quantity === 0 ? 'disabled' : ''}>Sell</button>
                    <button type="button" class="btn btn-outline btn-xs" data-edit-code="${escapeHtml(m.code)}">Edit</button>
                    <button type="button" class="btn btn-danger-outline btn-xs" data-del-code="${escapeHtml(m.code)}">Delete</button>
                  </div>
                </td>
              </tr>
            `
          )
          .join('');

        const mobileCards = filtered
          .map(
            (m) => `
              <div class="mobile-item">
                <div class="mobile-item-head">
                  <div>
                    <div class="cell-strong">${escapeHtml(m.name)}</div>
                    <div class="mono" style="font-size: 11px; color: var(--ink-muted);">${escapeHtml(m.code)} &middot; Exp ${escapeHtml(m.expiry)}</div>
                  </div>
                  ${renderStatusBadge(m.status)}
                </div>
                <div class="mobile-metrics">
                  <div><span>Price</span><strong class="tabular">${escapeHtml(formatRs(m.price))}</strong></div>
                  <div><span>Stock</span><strong class="tabular">${m.quantity} units</strong></div>
                </div>
                <div class="mobile-actions">
                  <button type="button" class="btn btn-soft btn-sm flex-1" data-sell-code="${escapeHtml(m.code)}" ${m.quantity === 0 ? 'disabled' : ''}>Sell</button>
                  <button type="button" class="btn btn-outline btn-sm" data-edit-code="${escapeHtml(m.code)}">Edit</button>
                  <button type="button" class="btn btn-danger-outline btn-sm" data-del-code="${escapeHtml(m.code)}">Delete</button>
                </div>
              </div>
            `
          )
          .join('');

        content.innerHTML = `
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Medicine Name</th>
                  <th class="text-right">Price</th>
                  <th class="text-right">Qty</th>
                  <th>Expiry Date</th>
                  <th>Status</th>
                  <th class="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>${rows}</tbody>
            </table>
          </div>
          <div class="mobile-list">${mobileCards}</div>
        `;
      }
    } else if (state.subtab === 'unique') {
      const filtered = uniqueItems.filter((u) => {
        if (q && !u.normalized_name.includes(q)) return false;
        if (state.statusFilter === 'low') return u.is_low_stock;
        if (state.statusFilter === 'out') return u.is_out_of_stock;
        return true;
      });
      contextBar.classList.remove('hidden');
      contextBar.innerHTML = `
        <span>Computed directly by <code>build_unique_medicines_set()</code> (Python <code>set</code> — zero duplicate names).</span>
        <strong class="tabular">${filtered.length} unique</strong>
      `;

      if (filtered.length === 0) {
        content.innerHTML = `<div class="empty-state"><strong>No matching unique medicines</strong></div>`;
      } else {
        const rows = filtered
          .map((u) => {
            const priceRange =
              u.min_price === u.max_price
                ? formatRs(u.min_price)
                : `${formatRs(u.min_price)} - ${formatRs(u.max_price)}`;
            const status = u.is_out_of_stock ? 'OUT OF STOCK' : u.is_low_stock ? 'LOW STOCK' : 'IN STOCK';
            return `
              <tr>
                <td class="cell-strong">${escapeHtml(u.display_name)}</td>
                <td class="text-right tabular cell-strong">${u.total_quantity}</td>
                <td class="text-right tabular">${u.batch_count}</td>
                <td class="text-right tabular">${escapeHtml(priceRange)}</td>
                <td class="tabular">${escapeHtml(u.earliest_expiry)}</td>
                <td>${renderStatusBadge(status)}</td>
              </tr>
            `;
          })
          .join('');
        content.innerHTML = `
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Unique Medicine Name</th>
                  <th class="text-right">Total Qty</th>
                  <th class="text-right">Batches</th>
                  <th class="text-right">Price</th>
                  <th>Earliest Expiry</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>${rows}</tbody>
            </table>
          </div>
          <div class="mobile-list">
            ${filtered
              .map(
                (u) => `
                  <div class="mobile-item">
                    <div class="mobile-item-head">
                      <div>
                        <div class="cell-strong">${escapeHtml(u.display_name)}</div>
                        <div style="font-size: 12px; color: var(--ink-muted);">${u.batch_count} batch(es) &middot; Earliest exp ${escapeHtml(u.earliest_expiry)}</div>
                      </div>
                      ${renderStatusBadge(u.is_out_of_stock ? 'OUT OF STOCK' : u.is_low_stock ? 'LOW STOCK' : 'IN STOCK')}
                    </div>
                    <div class="mobile-metrics">
                      <div><span>Combined Stock</span><strong class="tabular">${u.total_quantity} units</strong></div>
                      <div><span>Price</span><strong class="tabular">${escapeHtml(formatRs(u.min_price))}</strong></div>
                    </div>
                  </div>
                `
              )
              .join('')}
          </div>
        `;
      }
    } else if (state.subtab === 'expiry') {
      contextBar.classList.remove('hidden');
      contextBar.innerHTML = `
        <span><strong>Extra Feature 1:</strong> Computed via <code>get_expiry_state()</code> — flags expired batches and batches expiring within 30 days.</span>
        <strong class="tabular">${expiryItems.length} flagged</strong>
      `;

      if (expiryItems.length === 0) {
        content.innerHTML = `<div class="empty-state"><strong>No expired or expiring-soon batches</strong><p>All inventory batches are valid beyond 30 days.</p></div>`;
      } else {
        content.innerHTML = `
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Medicine Name</th>
                  <th>Expiry Date</th>
                  <th class="text-right">Qty</th>
                  <th>Timeline</th>
                  <th>Expiry Status</th>
                </tr>
              </thead>
              <tbody>
                ${expiryItems
                  .map((m) => {
                    const msg =
                      m.days_left < 0
                        ? `Expired ${Math.abs(m.days_left)} day(s) ago`
                        : `Expires in ${m.days_left} day(s)`;
                    return `
                      <tr>
                        <td class="mono">${escapeHtml(m.code)}</td>
                        <td class="cell-strong">${escapeHtml(m.name)}</td>
                        <td class="tabular">${escapeHtml(m.expiry)}</td>
                        <td class="text-right tabular">${m.quantity}</td>
                        <td class="tabular">${escapeHtml(msg)}</td>
                        <td>${renderStatusBadge(m.expiry_state)}</td>
                      </tr>
                    `;
                  })
                  .join('')}
              </tbody>
            </table>
          </div>
          <div class="mobile-list">
            ${expiryItems
              .map(
                (m) => `
                  <div class="mobile-item">
                    <div class="mobile-item-head">
                      <div>
                        <div class="cell-strong">${escapeHtml(m.name)}</div>
                        <div class="mono" style="font-size: 11px; color: var(--ink-muted);">${escapeHtml(m.code)} &middot; ${escapeHtml(m.expiry)}</div>
                      </div>
                      ${renderStatusBadge(m.expiry_state)}
                    </div>
                  </div>
                `
              )
              .join('')}
          </div>
        `;
      }
    } else {
      contextBar.classList.remove('hidden');
      contextBar.innerHTML = `
        <span><strong>Extra Feature 2:</strong> Computed via <code>compute_dashboard_summary()</code> and immutable sale receipt <code>tuple</code> ledger.</span>
        <strong class="tabular">${sales.length} receipt(s)</strong>
      `;
      if (sales.length === 0) {
        content.innerHTML = `<div class="empty-state"><strong>No sales recorded yet</strong><p>Sell a medicine batch to generate an immutable receipt tuple in Python.</p></div>`;
      } else {
        content.innerHTML = `
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Receipt</th>
                  <th>Batch</th>
                  <th>Medicine</th>
                  <th class="text-right">Qty Sold</th>
                  <th class="text-right">Unit Price</th>
                  <th class="text-right">Total</th>
                  <th>Time</th>
                </tr>
              </thead>
              <tbody>
                ${sales
                  .map(
                    (s) => `
                      <tr>
                        <td class="mono">${escapeHtml(s.receipt_no)}</td>
                        <td class="mono">${escapeHtml(s.batch_code)}</td>
                        <td class="cell-strong">${escapeHtml(s.medicine_name)}</td>
                        <td class="text-right tabular">${s.quantity_sold}</td>
                        <td class="text-right tabular">${escapeHtml(formatRs(s.unit_price))}</td>
                        <td class="text-right tabular cell-strong">${escapeHtml(formatRs(s.total_amount))}</td>
                        <td class="tabular">${escapeHtml(s.sold_at)}</td>
                      </tr>
                    `
                  )
                  .join('')}
              </tbody>
            </table>
          </div>
          <div class="mobile-list">
            ${sales
              .map(
                (s) => `
                  <div class="mobile-item">
                    <div class="mobile-item-head">
                      <div>
                        <div class="cell-strong">${escapeHtml(s.medicine_name)}</div>
                        <div class="mono" style="font-size: 11px; color: var(--ink-muted);">${escapeHtml(s.receipt_no)} &middot; ${s.quantity_sold} x ${escapeHtml(formatRs(s.unit_price))}</div>
                      </div>
                      <strong class="tabular">${escapeHtml(formatRs(s.total_amount))}</strong>
                    </div>
                  </div>
                `
              )
              .join('')}
          </div>
        `;
      }
    }

    // Update Docked Last Execution Bar
    const latestEvent = (data.activity_events || [])[0];
    if (latestEvent) {
      document.getElementById('dock-last-fn').textContent = `${latestEvent.function}()`;
      document.getElementById('dock-last-summary').textContent =
        `${latestEvent.summary} (${latestEvent.duration_ms || 0} ms)`;
    }
  }

  function renderActivitySection(data) {
    const events = data.activity_events || [];
    const watched = data.watched_files || [];
    const codeEvents = data.code_events || [];
    const testResult = data.last_test_result;

    document.getElementById('stream-count-badge').textContent = `${events.length} events`;

    document.getElementById('watched-files-strip').innerHTML = watched
      .map(
        (f) => `
          <span class="file-chip ${f.syntax_ok ? '' : 'err'}">
            <strong class="mono">${escapeHtml(f.name)}</strong>
            <span class="tabular">${f.lines}L</span>
            <span class="tabular">&middot; ${escapeHtml(f.updated_at)}</span>
            ${f.syntax_ok ? '' : '<strong>(Syntax Error)</strong>'}
          </span>
        `
      )
      .join('');

    const feed = document.getElementById('activity-feed');
    if (events.length === 0) {
      feed.innerHTML = `<div class="empty-state"><strong>No events recorded yet</strong></div>`;
    } else {
      feed.innerHTML = events
        .map(
          (ev) => `
            <div class="activity-row">
              <div class="activity-top">
                <div class="activity-badges">
                  <span class="source-tag source-${escapeHtml(ev.source)}">${escapeHtml(ev.source)}</span>
                  <code style="font-size: 12px;">${escapeHtml(ev.function)}</code>
                </div>
                <span class="mono tabular" style="font-size: 11px; color: var(--ink-muted);">
                  ${escapeHtml(ev.timestamp)}${ev.duration_ms ? ` &middot; ${ev.duration_ms} ms` : ''}
                </span>
              </div>
              <p class="activity-summary">${escapeHtml(ev.summary)}</p>
              <div class="concept-list">
                ${(ev.concepts || [])
                  .map((c) => `<span class="concept-pill">${escapeHtml(c)}</span>`)
                  .join('')}
              </div>
            </div>
          `
        )
        .join('');
    }

    if (codeEvents.length > 0) {
      const latest = codeEvents[0];
      document.getElementById('diff-meta-badge').textContent =
        `${latest.file} (+${latest.added}/-${latest.removed}) at ${latest.timestamp}`;
      document.getElementById('live-diff-view').textContent =
        latest.diff_preview || `${latest.file} saved with no diff lines.`;
    }

    if (testResult) {
      document.getElementById('test-status-badge').textContent = testResult.passed
        ? `PASSED (${testResult.duration_ms} ms at ${testResult.ran_at})`
        : `FAILED (${testResult.ran_at})`;
      document.getElementById('test-output-view').textContent = testResult.output;
    }
  }

  function renderStructuresSection(data) {
    const ds = data.data_structures || {};
    const inv = ds.dict_inventory || { length: 0, value: {} };
    const uniq = ds.set_unique_medicines || { length: 0, items: [], repr_text: 'set()' };
    const ledger = ds.list_sales_ledger || { length: 0, items: [] };
    const tuples = ds.tuples_constants || {};

    document.getElementById('struct-dict-count').textContent = `${inv.length} keys`;
    document.getElementById('struct-dict-view').textContent = JSON.stringify(inv.value, null, 2);

    document.getElementById('struct-set-count').textContent = `${uniq.length} unique`;
    document.getElementById('struct-set-pills').innerHTML = (uniq.items || [])
      .map((name) => `<span class="badge badge-ok">${escapeHtml(name)}</span>`)
      .join('');
    document.getElementById('struct-set-repr').textContent = `unique_medicines = ${uniq.repr_text}`;

    document.getElementById('struct-list-count').textContent = `${ledger.length} tuples`;
    const ledgerItems = ledger.items || [];
    document.getElementById('struct-list-view').textContent =
      ledgerItems.length > 0
        ? JSON.stringify(ledgerItems, null, 2)
        : '[]  # No sale tuples recorded yet';

    document.getElementById('struct-tuple-view').textContent =
      `STOCK_HEADERS = (${(tuples.STOCK_HEADERS || []).map((x) => `'${x}'`).join(', ')})\n` +
      `STATUS_RULES = (${(tuples.STATUS_RULES || []).join(', ')})\n` +
      `latest_receipt = ${tuples.latest_receipt_tuple ? `(${tuples.latest_receipt_tuple.map((x) => JSON.stringify(x)).join(', ')})` : 'None'}`;
  }

  async function loadSourceFile(filename, preserveHighlight) {
    state.selectedSourceFile = filename;
    if (!preserveHighlight) {
      state.highlightLines = new Set();
    }
    try {
      const data = await apiJson(`/api/source?file=${encodeURIComponent(filename)}`);
      state.sourceData = data;
      renderSourceExplorer();
    } catch (err) {
      pushToast('Source View Error', err.message, 'danger');
    }
  }

  function renderSourceExplorer() {
    const data = state.sourceData;
    if (!data) return;

    document.getElementById('source-current-name').textContent = data.file;
    document.getElementById('source-current-meta').textContent = `${data.lines} lines${
      data.py_info ? ` · ${data.py_info.functions.length} functions` : ''
    }`;

    document.getElementById('source-file-list').innerHTML = (data.available_files || [])
      .map(
        (fname) => `
          <button type="button" class="source-item-btn ${fname === data.file ? 'active' : ''}" data-source-file="${escapeHtml(fname)}">
            <span>${escapeHtml(fname)}</span>
          </button>
        `
      )
      .join('');

    const fns = (data.py_info && data.py_info.functions) || [];
    document.getElementById('source-ast-list').innerHTML =
      fns.length === 0
        ? '<span style="padding: 8px 10px; font-size: 12px; color: var(--ink-muted);">No Python functions</span>'
        : fns
            .map(
              (fn) => `
                <button type="button" class="source-item-btn" data-jump-line="${fn.line}" data-end-line="${fn.end_line}">
                  <span>${escapeHtml(fn.name)}()</span>
                  <span class="tabular" style="color: var(--ink-muted);">L${fn.line}</span>
                </button>
              `
            )
            .join('');

    if (data.rubric_map && data.rubric_map.length > 0) {
      document.getElementById('rubric-table-body').innerHTML = data.rubric_map
        .map(
          (row) => `
            <tr class="rubric-row" data-rubric-lines="${escapeHtml(row.lines)}">
              <td class="cell-strong">${escapeHtml(row.requirement)}</td>
              <td class="mono">${escapeHtml(row.symbol)}</td>
              <td class="mono"><span class="badge badge-ok">${escapeHtml(row.lines)}</span></td>
              <td>${escapeHtml(row.detail)}</td>
            </tr>
          `
        )
        .join('');
    }

    const lines = String(data.content || '').split('\n');
    document.getElementById('source-code-lines').innerHTML = lines
      .map((lineText, idx) => {
        const lineNo = idx + 1;
        const hl = state.highlightLines.has(lineNo) ? ' highlight' : '';
        return `
          <div class="code-line${hl}" id="src-line-${lineNo}">
            <span class="line-num tabular">${lineNo}</span>
            <span class="line-text">${escapeHtml(lineText || ' ')}</span>
          </div>
        `;
      })
      .join('');
  }

  function jumpToCodeSpan(startLine, endLine) {
    const set = new Set();
    for (let ln = startLine; ln <= Math.min(endLine || startLine, startLine + 45); ln += 1) {
      set.add(ln);
    }
    state.highlightLines = set;
    renderSourceExplorer();
    const targetEl = document.getElementById(`src-line-${startLine}`);
    if (targetEl) {
      targetEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }

  async function runStringLab(text) {
    try {
      const res = await apiJson('/api/string-lab', {
        method: 'POST',
        body: JSON.stringify({ text }),
      });
      document.getElementById('string-lab-results').innerHTML = `
        <div class="string-result-box"><span>clean_text() (strip/replace/split/join)</span><code>${escapeHtml(res.clean_text)}</code></div>
        <div class="string-result-box"><span>normalize_key() (.lower())</span><code>${escapeHtml(res.normalize_key)}</code></div>
        <div class="string-result-box"><span>format_code() (.upper() + [:10])</span><code>${escapeHtml(res.format_code)}</code></div>
        <div class="string-result-box"><span>truncate_label(..., 18) (slicing)</span><code>${escapeHtml(res.truncate_label)}</code></div>
        <div class="string-result-box"><span>split(" ") words list</span><code>${escapeHtml(JSON.stringify(res.split_words))}</code></div>
        <div class="string-result-box"><span>"-".join(words)</span><code>${escapeHtml(res.joined_dashes)}</code></div>
      `;
    } catch (err) {
      pushToast('String Lab Error', err.message, 'danger');
    }
  }

  // --- Modals ---

  function defaultExpiryDate() {
    const d = new Date();
    d.setDate(d.getDate() + 180);
    return d.toISOString().slice(0, 10);
  }

  function openMedicineModal(editingMed) {
    state.editingCode = editingMed ? editingMed.code : null;
    document.getElementById('medicine-modal-title').textContent = editingMed
      ? `Edit Batch ${editingMed.code}`
      : 'Add Medicine to Stock';
    document.getElementById('med-submit-btn').textContent = editingMed
      ? 'Save Changes'
      : 'Add Medicine';
    document.getElementById('med-form-error').classList.add('hidden');
    document.getElementById('med-name').value = editingMed ? editingMed.name : '';
    document.getElementById('med-price').value = editingMed ? String(editingMed.price) : '';
    document.getElementById('med-quantity').value = editingMed ? String(editingMed.quantity) : '';
    document.getElementById('med-expiry').value = editingMed ? editingMed.expiry : defaultExpiryDate();
    document.getElementById('med-threshold').value = editingMed ? String(editingMed.threshold) : '10';
    updateDuplicateHint();
    document.getElementById('medicine-modal').classList.remove('hidden');
    document.getElementById('med-name').focus();
  }

  function updateDuplicateHint() {
    const hint = document.getElementById('med-duplicate-hint');
    if (state.editingCode || !state.payload) {
      hint.classList.add('hidden');
      return;
    }
    const key = normalizeText(document.getElementById('med-name').value);
    const match = (state.payload.unique_medicines || []).find((u) => u.normalized_name === key);
    if (!match) {
      hint.classList.add('hidden');
      return;
    }
    hint.textContent = `Already exists in Unique Medicines (${match.total_quantity} units across ${match.batch_count} batch(es)). Saving adds a new batch and keeps Unique Medicines deduplicated.`;
    hint.classList.remove('hidden');
  }

  function populateSellSelect(filterText, selectedCode) {
    const select = document.getElementById('sell-med-select');
    const meds = (state.payload && state.payload.medicines) || [];
    const q = normalizeText(filterText);
    const inStock = meds.filter(
      (m) => m.quantity > 0 && (!q || m.normalized_name.includes(q) || m.code.toLowerCase().includes(q))
    );

    if (inStock.length === 0) {
      select.innerHTML = '<option value="">No in-stock batches match</option>';
    } else {
      select.innerHTML = inStock
        .map(
          (m) =>
            `<option value="${escapeHtml(m.code)}">${escapeHtml(m.code)} · ${escapeHtml(m.name)} (${m.quantity} left, ${escapeHtml(formatRs(m.price))})</option>`
        )
        .join('');
    }
    if (selectedCode && inStock.some((m) => m.code === selectedCode)) {
      select.value = selectedCode;
    } else if (inStock.length > 0) {
      select.value = inStock[0].code;
    }
  }

  function updateSellPreview() {
    const code = document.getElementById('sell-med-select').value;
    const meds = (state.payload && state.payload.medicines) || [];
    const med = meds.find((m) => m.code === code);
    const qtyInput = document.getElementById('sell-qty');
    const qty = Number(qtyInput.value);
    const warning = document.getElementById('sell-low-warning');

    if (!med) {
      document.getElementById('sell-med-name').textContent = 'No medicine selected';
      document.getElementById('sell-med-meta').textContent = '';
      document.getElementById('sell-med-avail').textContent = '0 in stock';
      document.getElementById('sell-total-preview').textContent = formatRs(0);
      document.getElementById('sell-remaining-preview').textContent = '—';
      document.getElementById('sell-submit-btn').disabled = true;
      warning.classList.add('hidden');
      return;
    }

    document.getElementById('sell-med-name').textContent = `${med.name} (${med.code})`;
    document.getElementById('sell-med-meta').textContent = `Unit Price: ${formatRs(med.price)} · Exp: ${med.expiry}`;
    document.getElementById('sell-med-avail').textContent = `${med.quantity} in stock`;
    qtyInput.max = String(med.quantity);
    document.getElementById('sell-submit-btn').disabled = med.quantity <= 0;

    const validQty = Number.isInteger(qty) && qty > 0;
    document.getElementById('sell-total-preview').textContent = validQty ? formatRs(med.price * qty) : formatRs(0);
    const remaining = validQty ? med.quantity - qty : null;
    document.getElementById('sell-remaining-preview').textContent =
      remaining !== null && remaining >= 0 ? `${remaining} units` : '—';

    if (remaining !== null && remaining >= 0 && remaining <= med.threshold) {
      warning.textContent = `After this sale, stock drops to ${remaining} units and will trigger a Low-Stock Alert automatically.`;
      warning.classList.remove('hidden');
    } else {
      warning.classList.add('hidden');
    }
  }

  function openSellModal(targetMed) {
    document.getElementById('sell-form-error').classList.add('hidden');
    document.getElementById('sell-med-filter').value = '';
    document.getElementById('sell-qty').value = '1';
    document.getElementById('sell-select-wrap').classList.toggle('hidden', Boolean(targetMed));
    populateSellSelect('', targetMed ? targetMed.code : null);
    updateSellPreview();
    document.getElementById('sell-modal').classList.remove('hidden');
    document.getElementById('sell-qty').focus();
  }

  function openDeleteModal(med) {
    state.deleteTarget = med;
    document.getElementById('delete-error').classList.add('hidden');
    document.getElementById('delete-confirm-text').textContent =
      `Delete batch ${med.code} (${med.name}, ${med.quantity} units, exp ${med.expiry})?`;
    document.getElementById('delete-modal').classList.remove('hidden');
  }

  // --- Wire Events ---

  window.addEventListener('hashchange', () => {
    state.route = parseHashRoute();
    renderAll();
  });

  document.getElementById('roll-login-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const rollInput = document.getElementById('login-roll');
    const errBox = document.getElementById('roll-login-error');
    const rollVal = (rollInput.value.trim() || DEFAULT_ROLL_NUMBER).toUpperCase();
    errBox.classList.add('hidden');
    state.rollNumber = rollVal;
    sessionStorage.setItem(ROLL_STORAGE_KEY, rollVal);
    navigate('workspace', 'stock');
    if (state.payload) {
      handleLiveNotifications(state.payload);
    }
  });

  document.getElementById('back-cover-btn').addEventListener('click', () => navigate('opening'));

  document.getElementById('logout-btn').addEventListener('click', () => {
    state.rollNumber = '';
    sessionStorage.removeItem(ROLL_STORAGE_KEY);
    document.getElementById('login-roll').value = DEFAULT_ROLL_NUMBER;
    navigate('opening');
  });

  document.querySelectorAll('.nav-tab').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.section = btn.dataset.section;
      renderAll();
      if (state.section === 'source') {
        void loadSourceFile(state.selectedSourceFile);
      } else if (state.section === 'structures') {
        void runStringLab(document.getElementById('string-lab-input').value);
      }
    });
  });

  document.addEventListener('click', (e) => {
    const jumpSec = e.target.closest('[data-jump-section]');
    if (jumpSec) {
      state.section = jumpSec.getAttribute('data-jump-section');
      renderAll();
      if (state.section === 'source') void loadSourceFile(state.selectedSourceFile);
      return;
    }

    if (e.target.closest('[data-jump-low="1"]')) {
      state.route = 'workspace';
      state.section = 'stock';
      state.subtab = 'stock';
      state.statusFilter = 'low';
      window.location.hash = '#/workspace';
      renderAll();
    }
  });

  // Notifications dropdown
  document.getElementById('notif-btn').addEventListener('click', () => {
    const dd = document.getElementById('notif-dropdown');
    const isHidden = dd.classList.toggle('hidden');
    document.getElementById('notif-btn').setAttribute('aria-expanded', String(!isHidden));
  });
  document.getElementById('notif-close-btn').addEventListener('click', () => {
    document.getElementById('notif-dropdown').classList.add('hidden');
  });
  document.addEventListener('click', (e) => {
    const wrap = document.getElementById('notif-wrap');
    if (!wrap.contains(e.target)) {
      document.getElementById('notif-dropdown').classList.add('hidden');
    }
  });

  function filterLowInStockManager() {
    state.section = 'stock';
    state.subtab = 'stock';
    state.statusFilter = 'low';
    document.getElementById('notif-dropdown').classList.add('hidden');
    renderAll();
  }
  document.getElementById('notif-filter-btn').addEventListener('click', filterLowInStockManager);
  document.getElementById('inline-low-filter-btn').addEventListener('click', filterLowInStockManager);
  document.getElementById('kpi-low-btn').addEventListener('click', filterLowInStockManager);

  document.querySelectorAll('.subtab-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.subtab = btn.dataset.subtab;
      if (state.payload) renderStockSection(state.payload);
    });
  });

  document.querySelectorAll('.filter-pill').forEach((pill) => {
    pill.addEventListener('click', () => {
      state.statusFilter = pill.dataset.filter;
      if (state.payload) renderStockSection(state.payload);
    });
  });

  document.getElementById('search-input').addEventListener('input', (e) => {
    state.searchQuery = e.target.value;
    if (state.payload) renderStockSection(state.payload);
  });

  document.getElementById('clear-search-btn').addEventListener('click', () => {
    state.searchQuery = '';
    document.getElementById('search-input').value = '';
    if (state.payload) renderStockSection(state.payload);
  });

  document.getElementById('open-add-btn').addEventListener('click', () => openMedicineModal(null));
  document.getElementById('open-sell-btn').addEventListener('click', () => openSellModal(null));

  document.getElementById('clear-stock-btn').addEventListener('click', async () => {
    try {
      const res = await apiJson('/api/clear', { method: 'POST' });
      applyStatePayload(res.state);
      pushToast('Stock Cleared', 'All stock batches and sales were cleared.', 'info');
    } catch (err) {
      pushToast('Clear Error', err.message, 'danger');
    }
  });

  document.getElementById('reset-demo-btn').addEventListener('click', async () => {
    try {
      const res = await apiJson('/api/reset', { method: 'POST' });
      applyStatePayload(res.state);
      pushToast('Sample Data Restored', 'Initial Kanagasri Medical dataset restored.', 'success');
    } catch (err) {
      pushToast('Reset Error', err.message, 'danger');
    }
  });

  document.getElementById('stock-content').addEventListener('click', (e) => {
    const meds = (state.payload && state.payload.medicines) || [];
    const sellBtn = e.target.closest('[data-sell-code]');
    if (sellBtn) {
      const med = meds.find((m) => m.code === sellBtn.getAttribute('data-sell-code'));
      if (med) openSellModal(med);
      return;
    }
    const editBtn = e.target.closest('[data-edit-code]');
    if (editBtn) {
      const med = meds.find((m) => m.code === editBtn.getAttribute('data-edit-code'));
      if (med) openMedicineModal(med);
      return;
    }
    const delBtn = e.target.closest('[data-del-code]');
    if (delBtn) {
      const med = meds.find((m) => m.code === delBtn.getAttribute('data-del-code'));
      if (med) openDeleteModal(med);
    }
  });

  document.querySelectorAll('[data-close-modal]').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.getElementById(btn.getAttribute('data-close-modal')).classList.add('hidden');
    });
  });

  document.getElementById('med-name').addEventListener('input', updateDuplicateHint);

  document.getElementById('medicine-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const errEl = document.getElementById('med-form-error');
    const submitBtn = document.getElementById('med-submit-btn');
    errEl.classList.add('hidden');
    submitBtn.disabled = true;

    const payload = {
      name: document.getElementById('med-name').value,
      price: document.getElementById('med-price').value,
      quantity: document.getElementById('med-quantity').value,
      expiry: document.getElementById('med-expiry').value,
      threshold: document.getElementById('med-threshold').value,
    };

    try {
      if (state.editingCode) {
        const res = await apiJson(`/api/medicines/${encodeURIComponent(state.editingCode)}`, {
          method: 'PUT',
          body: JSON.stringify(payload),
        });
        applyStatePayload(res.state);
        pushToast('Batch Updated', `Updated ${res.code} in Python backend.`, 'success');
      } else {
        const res = await apiJson('/api/medicines', {
          method: 'POST',
          body: JSON.stringify(payload),
        });
        applyStatePayload(res.state);
        pushToast('Medicine Added', `Added batch ${res.code}: ${res.record.name}.`, 'success');
      }
      document.getElementById('medicine-modal').classList.add('hidden');
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove('hidden');
    } finally {
      submitBtn.disabled = false;
    }
  });

  document.getElementById('sell-med-filter').addEventListener('input', (e) => {
    populateSellSelect(e.target.value, document.getElementById('sell-med-select').value);
    updateSellPreview();
  });
  document.getElementById('sell-med-select').addEventListener('change', updateSellPreview);
  document.getElementById('sell-qty').addEventListener('input', updateSellPreview);

  document.querySelectorAll('.bump-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const code = document.getElementById('sell-med-select').value;
      const meds = (state.payload && state.payload.medicines) || [];
      const med = meds.find((m) => m.code === code);
      if (!med) return;
      const cur = Number(document.getElementById('sell-qty').value);
      const base = Number.isInteger(cur) && cur > 0 ? cur : 0;
      document.getElementById('sell-qty').value = String(
        Math.max(1, Math.min(med.quantity, base + Number(btn.dataset.bump)))
      );
      updateSellPreview();
    });
  });

  document.getElementById('sell-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const errEl = document.getElementById('sell-form-error');
    const btn = document.getElementById('sell-submit-btn');
    errEl.classList.add('hidden');
    btn.disabled = true;

    try {
      const res = await apiJson('/api/sell', {
        method: 'POST',
        body: JSON.stringify({
          code: document.getElementById('sell-med-select').value,
          quantity: document.getElementById('sell-qty').value,
        }),
      });
      document.getElementById('sell-modal').classList.add('hidden');
      applyStatePayload(res.state);
      pushToast('Sale Completed', res.message, 'success');
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove('hidden');
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById('delete-confirm-btn').addEventListener('click', async () => {
    if (!state.deleteTarget) return;
    const errEl = document.getElementById('delete-error');
    const btn = document.getElementById('delete-confirm-btn');
    errEl.classList.add('hidden');
    btn.disabled = true;

    try {
      const code = state.deleteTarget.code;
      const res = await apiJson(`/api/medicines/${encodeURIComponent(code)}`, {
        method: 'DELETE',
      });
      document.getElementById('delete-modal').classList.add('hidden');
      state.deleteTarget = null;
      applyStatePayload(res.state);
      pushToast('Batch Deleted', `Removed batch ${code}.`, 'info');
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove('hidden');
    } finally {
      btn.disabled = false;
    }
  });

  // Backend Tests & String Lab
  document.getElementById('run-tests-btn').addEventListener('click', async () => {
    const btn = document.getElementById('run-tests-btn');
    btn.disabled = true;
    btn.textContent = 'Running unittest...';
    try {
      const res = await apiJson('/api/tests/run', { method: 'POST' });
      applyStatePayload(res.state);
      pushToast(
        res.result.passed ? 'Backend Tests Passed' : 'Backend Tests Failed',
        `Executed test_kanagasri_pharmacy.py in ${res.result.duration_ms} ms.`,
        res.result.passed ? 'success' : 'danger'
      );
    } catch (err) {
      pushToast('Test Runner Error', err.message, 'danger');
    } finally {
      btn.disabled = false;
      btn.textContent = 'Run Backend Unit Tests';
    }
  });

  document.getElementById('string-lab-form').addEventListener('submit', (e) => {
    e.preventDefault();
    void runStringLab(document.getElementById('string-lab-input').value);
  });

  // Source Explorer interactions
  document.getElementById('refresh-source-btn').addEventListener('click', () => {
    void loadSourceFile(state.selectedSourceFile, true);
  });

  document.getElementById('source-file-list').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-source-file]');
    if (btn) void loadSourceFile(btn.getAttribute('data-source-file'));
  });

  document.getElementById('source-ast-list').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-jump-line]');
    if (btn) {
      jumpToCodeSpan(
        Number(btn.getAttribute('data-jump-line')),
        Number(btn.getAttribute('data-end-line'))
      );
    }
  });

  document.getElementById('rubric-table-body').addEventListener('click', async (e) => {
    const row = e.target.closest('[data-rubric-lines]');
    if (!row) return;
    const match = String(row.getAttribute('data-rubric-lines')).match(/L(\d+)-L(\d+)/);
    if (!match) return;
    if (state.selectedSourceFile !== 'kanagasri_pharmacy.py') {
      await loadSourceFile('kanagasri_pharmacy.py');
    }
    jumpToCodeSpan(Number(match[1]), Number(match[2]));
  });

  // Boot sequence (read-only on load so static Live Server never enters a reload loop)
  renderAll();
  (async function boot() {
    try {
      const initial = await apiJson('/api/state');
      applyStatePayload(initial);
    } catch (err) {
      pushToast('Connection Error', err.message, 'danger');
    }
    connectEventStream();
  })();
})();
