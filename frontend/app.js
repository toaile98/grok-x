/* grok-x Phase 7 dashboard — fetches local APIs only */

const SECTIONS = {
  overview: {
    title: "Overview",
    lede: "Operational state from local APIs. No fabricated live X metrics.",
  },
  agents: {
    title: "Agents / runs",
    lede: "Registry configuration and recent execution history.",
  },
  drafts: {
    title: "Content drafts",
    lede: "Sao chép nội dung và đánh dấu đã đăng thủ công — không cần X API.",
  },
  queue: {
    title: "Publishing queue",
    lede: "Hàng đợi + bài đã đăng (source=manual hoặc x_api).",
  },
  monetization: {
    title: "Monetization",
    lede: "Affiliate + digital product stubs. VN eligibility unverified; no invented revenue.",
  },
  settings: {
    title: "Settings / flags",
    lede: "Feature flags, limits, and credential configuration status.",
  },
};

const els = {
  title: document.getElementById("section-title"),
  lede: document.getElementById("section-lede"),
  error: document.getElementById("error-banner"),
  safety: document.getElementById("safety-chip"),
};

function showError(err) {
  els.error.textContent = String(err?.message || err);
  els.error.classList.remove("hidden");
}

function clearError() {
  els.error.classList.add("hidden");
  els.error.textContent = "";
}

async function api(path, options = {}) {
  const { headers: extraHeaders, ...rest } = options;
  const res = await fetch(path, {
    ...rest,
    headers: {
      Accept: "application/json",
      ...(rest.body ? { "Content-Type": "application/json" } : {}),
      ...(extraHeaders || {}),
    },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${path} → ${res.status}: ${text.slice(0, 200)}`);
  }
  if (res.status === 204) return null;
  return res.json();
}

async function copyText(text) {
  const value = String(text ?? "");
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(value);
    return;
  }
  const area = document.createElement("textarea");
  area.value = value;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.left = "-9999px";
  document.body.appendChild(area);
  area.select();
  document.execCommand("copy");
  document.body.removeChild(area);
}

function fmt(value) {
  if (value == null) return "—";
  if (typeof value === "string") return value;
  return String(value);
}

function short(text, n = 80) {
  const s = fmt(text);
  return s.length > n ? `${s.slice(0, n)}…` : s;
}

function setActiveSection(name) {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.section === name);
  });
  document.querySelectorAll(".panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `section-${name}`);
  });
  const meta = SECTIONS[name];
  els.title.textContent = meta.title;
  els.lede.textContent = meta.lede;
}

function renderSafety(safety) {
  const allowed = safety.publishing_jobs_allowed;
  els.safety.classList.toggle("ok", allowed);
  els.safety.classList.toggle("blocked", !allowed);
  els.safety.innerHTML = [
    `<div><strong>AUTO_PUBLISH</strong>: ${safety.auto_publish_enabled}</div>`,
    `<div><strong>Kill Switch</strong>: ${safety.kill_switch_active}</div>`,
    `<div><strong>Jobs allowed</strong>: ${allowed}</div>`,
    `<div><strong>X credentials</strong>: ${safety.x_credentials_configured ? "configured" : "missing"}</div>`,
  ].join("");
}

function renderOverview(overview, analytics) {
  const c = overview.counts;
  const stats = [
    ["Agents", c.agents],
    ["Runs", c.agent_runs],
    ["Drafts", c.content_drafts],
    ["Queue", c.queue_items],
    ["Published", c.published_posts],
    ["Quality", c.quality_checks],
    ["Affiliate", c.affiliate_products || 0],
    ["Products", c.digital_products || 0],
  ];
  document.getElementById("overview-stats").innerHTML = stats
    .map(
      ([label, value]) =>
        `<div class="stat"><span>${label}</span><strong>${value}</strong></div>`
    )
    .join("");

  const draftList = document.getElementById("drafts-by-status");
  draftList.innerHTML =
    overview.drafts_by_status.length === 0
      ? "<li><span>none</span><span>0</span></li>"
      : overview.drafts_by_status
          .map((row) => `<li><span>${row.status}</span><span>${row.count}</span></li>`)
          .join("");

  const queueList = document.getElementById("queue-by-status");
  queueList.innerHTML =
    overview.queue_by_status.length === 0
      ? "<li><span>none</span><span>0</span></li>"
      : overview.queue_by_status
          .map((row) => `<li><span>${row.status}</span><span>${row.count}</span></li>`)
          .join("");

  const actual = analytics.actual;
  const estimated = analytics.estimated;
  document.getElementById("analytics-box").textContent = JSON.stringify(
    {
      actual: {
        available: actual.available,
        published_posts: actual.published_posts,
        engagement: actual.engagement,
        revenue: actual.revenue,
        note: actual.note,
      },
      estimated: {
        available: estimated.available,
        note: estimated.note,
      },
      disclaimer: analytics.disclaimer,
    },
    null,
    2
  );
}

function renderAgents(agents, runs) {
  document.getElementById("agents-table").innerHTML = agents
    .map(
      (a) => `<tr>
        <td>${a.name}</td>
        <td>${a.agent_type}</td>
        <td><span class="badge ${a.enabled ? "ok" : "bad"}">${a.enabled}</span></td>
        <td>${a.prompt_version}</td>
      </tr>`
    )
    .join("") || `<tr><td colspan="4">No agents yet</td></tr>`;

  document.getElementById("runs-table").innerHTML = runs
    .map(
      (r) => `<tr>
        <td>${r.agent_name || r.agent_id}</td>
        <td>${r.status}</td>
        <td>${r.started_at || r.created_at || "—"}</td>
        <td>${short(r.error_message || "—", 60)}</td>
      </tr>`
    )
    .join("") || `<tr><td colspan="4">No runs yet</td></tr>`;
}

function escapeAttr(value) {
  return fmt(value)
    .replaceAll("&", "&amp;")
    .replaceAll('"', "&quot;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function escapeHtml(value) {
  return fmt(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function draftActionCell(d) {
  if (d.status === "published") {
    return `<span class="badge ok">đã đăng</span>`;
  }
  return `<div class="row-actions">
    <button type="button" class="btn-sm" data-copy-draft="${d.id}">Sao chép</button>
    <button type="button" class="btn-sm primary" data-mark-draft="${d.id}">Đánh dấu đã đăng</button>
  </div>`;
}

function queueActionCell(q) {
  if (q.status === "published") {
    return `<span class="badge ok">đã đăng</span>`;
  }
  return `<button type="button" class="btn-sm primary" data-mark-queue="${q.id}" data-draft-id="${q.content_draft_id}">Đánh dấu đã đăng</button>`;
}

function renderDrafts(drafts) {
  window.__draftById = Object.fromEntries((drafts || []).map((d) => [d.id, d]));
  document.getElementById("drafts-table").innerHTML = drafts
    .map(
      (d) => `<tr>
        <td>${escapeHtml(d.content_key)}</td>
        <td>${d.version}</td>
        <td>${escapeHtml(d.status)}</td>
        <td>${d.is_duplicate}</td>
        <td>
          <pre class="copy-block" id="draft-body-${d.id}">${escapeHtml(d.body)}</pre>
        </td>
        <td>${draftActionCell(d)}</td>
      </tr>`
    )
    .join("") || `<tr><td colspan="6">No drafts yet</td></tr>`;
}

function renderQueue(queue, posts) {
  window.__queueById = Object.fromEntries((queue || []).map((q) => [q.id, q]));
  document.getElementById("queue-table").innerHTML = queue
    .map(
      (q) => `<tr>
        <td>${escapeHtml(q.status)}</td>
        <td>${q.scheduled_at || "—"}</td>
        <td>${q.attempts}</td>
        <td>${escapeHtml(short(q.idempotency_key, 40))}</td>
        <td>${escapeHtml(short(q.last_error || "—", 50))}</td>
        <td>${queueActionCell(q)}</td>
      </tr>`
    )
    .join("") || `<tr><td colspan="6">Queue empty</td></tr>`;

  document.getElementById("posts-table").innerHTML = posts
    .map(
      (p) => `<tr>
        <td>${escapeHtml(p.x_post_id)}</td>
        <td><span class="badge ${p.source === "manual" ? "ok" : ""}">${escapeHtml(p.source || "—")}</span></td>
        <td>${p.published_at || "—"}</td>
        <td>${p.posted_url ? `<a href="${escapeAttr(p.posted_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(short(p.posted_url, 40))}</a>` : "—"}</td>
        <td>${p.content_draft_id || "—"}</td>
      </tr>`
    )
    .join("") || `<tr><td colspan="5">No published posts (actual)</td></tr>`;
}

function openManualDialog({ draftId, queueId }) {
  const dialog = document.getElementById("manual-publish-dialog");
  const draft = window.__draftById?.[draftId];
  const body = draft?.body || "";
  document.getElementById("manual-draft-id").value = draftId || "";
  document.getElementById("manual-queue-id").value = queueId || "";
  document.getElementById("manual-body").value = body;
  document.getElementById("manual-posted-url").value = "";
  document.getElementById("manual-posted-at").value = "";
  document.getElementById("manual-note").value = "";
  document.getElementById("manual-copy-status").textContent = "";
  const err = document.getElementById("manual-form-error");
  err.classList.add("hidden");
  err.textContent = "";
  dialog.showModal();
}

async function submitManualPublish(event) {
  event.preventDefault();
  const err = document.getElementById("manual-form-error");
  err.classList.add("hidden");
  err.textContent = "";
  const draftId = document.getElementById("manual-draft-id").value || null;
  const queueId = document.getElementById("manual-queue-id").value || null;
  const postedUrl = document.getElementById("manual-posted-url").value.trim();
  const postedAtLocal = document.getElementById("manual-posted-at").value;
  const note = document.getElementById("manual-note").value.trim();
  const payload = {
    content_draft_id: draftId,
    queue_item_id: queueId,
    actor: "dashboard",
  };
  if (postedUrl) payload.posted_url = postedUrl;
  if (note) payload.note = note;
  if (postedAtLocal) {
    payload.posted_at = new Date(postedAtLocal).toISOString();
  }
  try {
    await api("/api/publishing/mark-published", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    document.getElementById("manual-publish-dialog").close();
    await loadAll();
  } catch (error) {
    err.textContent = String(error?.message || error);
    err.classList.remove("hidden");
  }
}

function renderMonetization(eligibility, summary, affiliate, digital) {
  document.getElementById("eligibility-box").textContent = JSON.stringify(
    eligibility,
    null,
    2
  );
  document.getElementById("monetization-summary").textContent = JSON.stringify(
    {
      affiliate_products: summary.affiliate_products,
      affiliate_clicks: summary.affiliate_clicks,
      affiliate_conversions: summary.affiliate_conversions,
      digital_products: summary.digital_products,
      actual_revenue_net: summary.actual_revenue_net,
      actual_revenue_records: summary.actual_revenue_records,
      estimated_available: summary.estimated_available,
      estimated_note: summary.estimated_note,
      x_monetization_claim: summary.x_monetization_claim,
    },
    null,
    2
  );
  document.getElementById("affiliate-table").innerHTML =
    affiliate
      .map(
        (p) => `<tr>
        <td>${p.name}</td>
        <td>${p.network || "—"}</td>
        <td>${p.eligibility_status}</td>
        <td>${p.active}</td>
      </tr>`
      )
      .join("") || `<tr><td colspan="4">No affiliate products yet</td></tr>`;
  document.getElementById("digital-table").innerHTML =
    digital
      .map(
        (p) => `<tr>
        <td>${p.name}</td>
        <td>${p.status}</td>
        <td>${p.price_usd} ${p.currency}</td>
        <td>${p.eligibility_status}</td>
      </tr>`
      )
      .join("") || `<tr><td colspan="4">No digital products yet</td></tr>`;
}

function renderSettings(settings, readiness) {
  document.getElementById("flags-box").textContent = JSON.stringify(
    {
      feature_flags: settings.feature_flags,
      safety: settings.safety,
      kill_switch_setting: settings.kill_switch_setting,
    },
    null,
    2
  );
  document.getElementById("settings-box").textContent = JSON.stringify(
    {
      app_name: settings.app_name,
      app_env: settings.app_env,
      daily_post_limit: settings.daily_post_limit,
      daily_ai_budget_usd: settings.daily_ai_budget_usd,
      quality_score_min: settings.quality_score_min,
      xai_live_calls: settings.xai_live_calls,
      xai_key_configured: settings.xai_key_configured,
      x_credentials_configured: settings.safety.x_credentials_configured,
      x_client_id_configured: settings.x_client_id_configured,
      x_account_id_configured: settings.x_account_id_configured,
      affiliate_network_configured: settings.affiliate_network_configured,
      digital_storefront_configured: settings.digital_storefront_configured,
      monetization_eligibility_status: settings.monetization_eligibility_status,
      monetization_eligibility_region: settings.monetization_eligibility_region,
      x_monetization_eligibility: settings.x_monetization_eligibility,
      credentials_note: settings.credentials_note,
    },
    null,
    2
  );
  const box = document.getElementById("readiness-box");
  if (box) {
    box.textContent = JSON.stringify(
      {
        offline_pipeline_complete: readiness?.offline_pipeline_complete,
        auto_publish_enabled: readiness?.auto_publish_enabled,
        autonomous_publish_ready: readiness?.autonomous_publish_ready,
        checklist_summary: readiness?.checklist_summary,
        blockers: (readiness?.blockers || []).map((b) => ({
          id: b.id,
          category: b.category,
          title: b.title,
          env_vars: b.env_vars,
        })),
        notes: readiness?.notes,
      },
      null,
      2
    );
  }
}

async function loadAll() {
  clearError();
  try {
    const [
      overview,
      analytics,
      agents,
      runs,
      drafts,
      queue,
      posts,
      settings,
      eligibility,
      monetizationSummary,
      affiliate,
      digital,
      readiness,
    ] = await Promise.all([
      api("/api/dashboard/overview"),
      api("/api/analytics/summary"),
      api("/api/agents"),
      api("/api/agents/runs?limit=50"),
      api("/api/content/drafts?limit=50"),
      api("/api/publishing/queue?limit=50"),
      api("/api/analytics/posts?limit=50"),
      api("/api/dashboard/settings"),
      api("/api/monetization/eligibility"),
      api("/api/monetization/summary"),
      api("/api/monetization/affiliate/products"),
      api("/api/monetization/digital-products"),
      api("/api/production/readiness"),
    ]);

    renderSafety(overview.safety);
    renderOverview(overview, analytics);
    renderAgents(agents, runs);
    renderDrafts(drafts);
    renderQueue(queue, posts);
    renderMonetization(eligibility, monetizationSummary, affiliate, digital);
    renderSettings(settings, readiness);
  } catch (err) {
    showError(err);
  }
}

document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => setActiveSection(btn.dataset.section));
});
document.getElementById("refresh-btn").addEventListener("click", loadAll);

document.getElementById("manual-publish-form").addEventListener("submit", submitManualPublish);
document.getElementById("manual-cancel-btn").addEventListener("click", () => {
  document.getElementById("manual-publish-dialog").close();
});
document.getElementById("manual-copy-btn").addEventListener("click", async () => {
  const body = document.getElementById("manual-body").value;
  const status = document.getElementById("manual-copy-status");
  try {
    await copyText(body);
    status.textContent = "Đã sao chép";
  } catch (error) {
    status.textContent = "Không sao chép được — chọn và Ctrl/Cmd+C";
  }
});

document.body.addEventListener("click", async (event) => {
  const copyBtn = event.target.closest("[data-copy-draft]");
  if (copyBtn) {
    const id = copyBtn.getAttribute("data-copy-draft");
    const draft = window.__draftById?.[id];
    if (!draft) return;
    try {
      await copyText(draft.body);
      copyBtn.textContent = "Đã sao chép";
      setTimeout(() => {
        copyBtn.textContent = "Sao chép";
      }, 1500);
    } catch (_err) {
      copyBtn.textContent = "Chọn khối bên cạnh";
    }
    return;
  }
  const markDraft = event.target.closest("[data-mark-draft]");
  if (markDraft) {
    openManualDialog({ draftId: markDraft.getAttribute("data-mark-draft") });
    return;
  }
  const markQueue = event.target.closest("[data-mark-queue]");
  if (markQueue) {
    openManualDialog({
      draftId: markQueue.getAttribute("data-draft-id"),
      queueId: markQueue.getAttribute("data-mark-queue"),
    });
  }
});

setActiveSection("overview");
loadAll();
