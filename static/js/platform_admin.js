let adminData = { tenants: [], users: [], releases: [] };

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function adminFetch(url, options = {}) {
  const headers = Object.assign(
    {
      "Content-Type": "application/json",
      "X-CSRFToken": window.FRESHSTOCK_CSRF,
      "X-Requested-With": "XMLHttpRequest",
    },
    options.headers || {}
  );
  const res = await fetch(url, Object.assign({}, options, { headers }));
  if (res.status === 401 || (res.redirected && res.url.includes("/login"))) {
    window.location.href = "/login/";
    throw new Error("Session expired. Redirecting to login...");
  }
  const ct = res.headers.get("content-type") || "";
  if (!ct.includes("application/json")) {
    throw new Error(`Unexpected response (HTTP ${res.status}).`);
  }
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}

function subBadgeHtml(sub) {
  if (!sub) return `<span class="text-xs text-slate-400">-</span>`;
  const cls =
    sub.status === "ACTIVE"
      ? "bg-emerald-50 text-emerald-700"
      : sub.status === "GRACE"
      ? "bg-amber-50 text-amber-800"
      : "bg-rose-50 text-rose-700";
  const endsDate = sub.subscriptionEndsAt ? sub.subscriptionEndsAt.slice(0, 10) : "-";
  const note =
    sub.status === "ACTIVE"
      ? `${sub.daysRemaining}d left`
      : sub.status === "GRACE"
      ? `Grace: ${sub.graceDaysRemaining}d`
      : "Read-Only";
  return `
    <div class="space-y-0.5">
      <span class="inline-block rounded-full px-2 py-0.5 text-[11px] font-bold ${cls}">${esc(sub.status)} • ${esc(note)}</span>
      <p class="text-[11px] text-slate-500 font-mono">Ends: ${esc(endsDate)}</p>
    </div>`;
}

function renderTenants() {
  const body = document.getElementById("adminTenantsBody");
  body.innerHTML = adminData.tenants.length
    ? adminData.tenants
        .map(
          (t) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3 font-semibold text-slate-900">${esc(t.name)} <span class="text-xs text-slate-400 font-normal">(${esc(t.currencyCode)})</span></td>
        <td class="px-4 py-3 font-mono text-xs text-slate-700">${esc(t.schemaName)}</td>
        <td class="px-4 py-3 text-xs text-slate-600">${esc(t.domain)}${esc(window.FRESHSTOCK_PORT_SUFFIX)}</td>
        <td class="px-4 py-3">${subBadgeHtml(t.subscription)}</td>
        <td class="px-4 py-3 text-xs text-slate-700">${t.branchCount} branches / ${t.memberCount} users</td>
        <td class="px-4 py-3">
          <span class="rounded-full px-2.5 py-0.5 text-xs font-semibold ${t.isActive ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"}">
            ${t.isActive ? "Active" : "Disabled"}
          </span>
        </td>
        <td class="px-4 py-3 space-x-2 whitespace-nowrap">
          <button onclick="openSubscriptionModal('${esc(t.schemaName)}')" class="text-rose-700 hover:underline text-xs font-semibold">+ Token/Days</button>
          <a href="/workspaces/select/${encodeURIComponent(t.schemaName)}/" class="text-blue-600 hover:underline text-xs font-semibold">View</a>
          <button onclick="toggleTenant('${esc(t.schemaName)}')" class="text-slate-700 hover:underline text-xs font-semibold">${t.isActive ? "Disable" : "Enable"}</button>
          <button onclick="deleteTenant('${esc(t.schemaName)}')" class="text-red-600 hover:underline text-xs font-bold">Delete</button>
        </td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="7" class="px-4 py-6 text-center text-slate-400">No tenants provisioned yet.</td></tr>`;

  const sel = document.getElementById("adminTenantSelect");
  const prev = sel.value;
  sel.innerHTML = adminData.tenants
    .map((t) => `<option value="${esc(t.schemaName)}">${esc(t.name)} (${esc(t.schemaName)})</option>`)
    .join("");
  if (prev && adminData.tenants.some((t) => t.schemaName === prev)) {
    sel.value = prev;
  }
  renderBranches();
}

function renderReleases() {
  const body = document.getElementById("adminReleasesBody");
  if (!body) return;
  const rels = adminData.releases || [];
  body.innerHTML = rels.length
    ? rels
        .map(
          (r) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3 font-mono font-bold text-slate-900">v${esc(r.versionName)}</td>
        <td class="px-4 py-3 font-mono text-xs">${r.versionCode}</td>
        <td class="px-4 py-3 text-xs text-slate-700 whitespace-pre-line">${esc(r.whatsNew || "-")}</td>
        <td class="px-4 py-3 text-xs text-slate-500">${new Date(r.publishedAt).toLocaleDateString()}</td>
        <td class="px-4 py-3">${r.isLatest ? '<span class="rounded-full bg-emerald-50 text-emerald-700 px-2 py-0.5 text-xs font-bold">Latest</span>' : '<span class="text-xs text-slate-400">Archived</span>'}</td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="5" class="px-4 py-6 text-center text-slate-400">No releases published yet.</td></tr>`;
}

function renderBranches() {
  const schema = document.getElementById("adminTenantSelect").value;
  const tenant = adminData.tenants.find((t) => t.schemaName === schema);
  const bBody = document.getElementById("adminBranchesBody");
  const tBody = document.getElementById("adminTerminalsBody");
  if (!tenant) {
    bBody.innerHTML = `<tr><td colspan="6" class="px-4 py-6 text-center text-slate-400">Select a tenant.</td></tr>`;
    tBody.innerHTML = `<tr><td colspan="4" class="px-4 py-6 text-center text-slate-400">Select a tenant.</td></tr>`;
    return;
  }
  bBody.innerHTML = tenant.branches.length
    ? tenant.branches
        .map(
          (b) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3 font-mono font-semibold">${esc(b.code)}</td>
        <td class="px-4 py-3 font-medium">${esc(b.name)}</td>
        <td class="px-4 py-3 text-slate-600">${esc(b.address || "-")}</td>
        <td class="px-4 py-3 text-slate-600">${esc(b.phone || "-")}</td>
        <td class="px-4 py-3">
          <span class="rounded-full px-2.5 py-0.5 text-xs font-semibold ${b.isActive ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"}">
            ${b.isActive ? "Active" : "Disabled"}
          </span>
        </td>
        <td class="px-4 py-3">
          <button onclick="toggleBranch('${esc(tenant.schemaName)}', '${esc(b.id)}')" class="text-slate-700 hover:underline text-xs font-semibold">
            ${b.isActive ? "Disable" : "Enable"}
          </button>
        </td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="6" class="px-4 py-6 text-center text-slate-400">No branches yet.</td></tr>`;

  tBody.innerHTML = tenant.terminals.length
    ? tenant.terminals
        .map(
          (t) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3">${esc(t.branchCode)} - ${esc(t.branchName)}</td>
        <td class="px-4 py-3 font-mono">${esc(t.code)}</td>
        <td class="px-4 py-3">${esc(t.deviceName)}</td>
        <td class="px-4 py-3 text-slate-600">${t.lastSeenAt ? new Date(t.lastSeenAt).toLocaleString() : "Never"}</td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="4" class="px-4 py-6 text-center text-slate-400">No paired tablets yet.</td></tr>`;
}

function renderStaffOtpTable() {
  const sel = document.getElementById("otpTenantSelect");
  const body = document.getElementById("adminStaffOtpBody");
  if (!sel || !body) return;
  const schema = sel.value || adminData.tenants[0]?.schemaName || "";
  const t = adminData.tenants.find((x) => x.schemaName === schema);
  if (!t) {
    body.innerHTML = `<tr><td colspan="5" class="px-4 py-6 text-center text-slate-400">Select a tenant to view POS users.</td></tr>`;
    return;
  }
  const staffList = t.tabletStaff || [];
  body.innerHTML = staffList.length
    ? staffList
        .map((s) => {
          const otpBadge = s.otpPending
            ? `<span class="rounded-full bg-amber-100 text-amber-800 px-2 py-0.5 text-[11px] font-bold">OTP Pending</span>`
            : `<span class="rounded-full bg-slate-100 text-slate-600 px-2 py-0.5 text-[11px]">Normal Login</span>`;
          const syncBadge = s.portalSyncEnabled
            ? `<span class="rounded-full bg-blue-50 text-blue-700 px-2 py-0.5 text-[11px] font-semibold">Synced</span>`
            : `<span class="rounded-full bg-slate-100 text-slate-600 px-2 py-0.5 text-[11px]">Local Only</span>`;
          return `
        <tr class="hover:bg-slate-50">
          <td class="px-4 py-3 font-mono text-xs font-semibold text-slate-900">@${esc(s.username || "-")}</td>
          <td class="px-4 py-3 text-sm font-medium text-slate-800">${esc(s.fullName)}</td>
          <td class="px-4 py-3 text-xs text-slate-600">${esc(s.role)}${s.branchCode ? ` • ${esc(s.branchCode)}` : ""}</td>
          <td class="px-4 py-3 space-x-1 whitespace-nowrap">${syncBadge} ${otpBadge}</td>
          <td class="px-4 py-3 whitespace-nowrap">
            <button onclick="restorePosUserOtp('${esc(t.schemaName)}', '${esc(s.id)}', '${esc(s.username)}', '${esc(s.fullName)}')"
              class="rounded-lg bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 px-3 py-1.5 text-xs font-semibold">
              Restore Password (OTP)
            </button>
          </td>
        </tr>`;
        })
        .join("")
    : `<tr><td colspan="5" class="px-4 py-6 text-center text-slate-400">No synced POS staff found for this tenant yet. Use "+ Issue OTP by Username" for any local account.</td></tr>`;
}

function renderUsers() {
  const body = document.getElementById("adminUsersBody");
  body.innerHTML = adminData.users.length
    ? adminData.users
        .map((u) => {
          const badges = [];
          if (u.isSuperuser) {
            badges.push(`<span class="rounded-full bg-rose-100 text-rose-800 px-2 py-0.5 text-[11px] font-bold">SUPERUSER</span>`);
          }
          badges.push(
            `<span class="rounded-full px-2 py-0.5 text-[11px] font-semibold ${u.isActive ? "bg-emerald-50 text-emerald-700" : "bg-slate-200 text-slate-600"}">${u.isActive ? "Active" : "Disabled"}</span>`
          );
          const memberships = u.memberships.length
            ? u.memberships
                .map(
                  (m) => `
                <span class="inline-flex items-center gap-1 rounded-lg bg-slate-100 px-2 py-1 text-xs text-slate-800 mr-1 mb-1">
                  <b>${esc(m.schemaName)}</b>: ${esc(m.role)}${m.branchCode ? ` (${esc(m.branchCode)})` : ""}
                  <button onclick="removeMembership(${u.id}, '${esc(m.schemaName)}')" class="ml-1 rounded px-1 text-rose-600 hover:bg-rose-100 font-bold" title="Deassign ${esc(m.companyName || m.schemaName)}">&times;</button>
                </span>`
                )
                .join("")
            : `<span class="text-xs text-slate-400">No tenant memberships</span>`;
          const deassignBtn = u.memberships.length
            ? `<button onclick="openDeassignModal(${u.id})" class="text-orange-700 hover:underline">Deassign Tenant</button>`
            : "";
          return `
        <tr class="hover:bg-slate-50 align-top">
          <td class="px-4 py-3 font-mono text-xs font-semibold text-slate-900">${esc(u.email)}</td>
          <td class="px-4 py-3 text-sm text-slate-700">${esc(u.fullName || "-")}</td>
          <td class="px-4 py-3 space-x-1 whitespace-nowrap">${badges.join(" ")}</td>
          <td class="px-4 py-3">${memberships}</td>
          <td class="px-4 py-3 space-x-2 whitespace-nowrap text-xs font-semibold">
            <button onclick="openAssignModal(${u.id})" class="text-blue-600 hover:underline">Assign Tenant</button>
            ${deassignBtn}
            <button onclick="openResetPwdModal(${u.id}, '${esc(u.email)}')" class="text-slate-700 hover:underline">Password</button>
            <button onclick="toggleUserActive(${u.id}, ${!u.isActive})" class="text-amber-700 hover:underline">${u.isActive ? "Disable" : "Enable"}</button>
            <button onclick="toggleUserSuperuser(${u.id}, ${!u.isSuperuser})" class="text-rose-700 hover:underline">${u.isSuperuser ? "Revoke Super" : "Make Super"}</button>
          </td>
        </tr>`;
        })
        .join("")
    : `<tr><td colspan="5" class="px-4 py-6 text-center text-slate-400">No users found.</td></tr>`;
}

async function loadAdminOverview() {
  adminData = await adminFetch("/api/public/admin/overview/");
  const otpSel = document.getElementById("otpTenantSelect");
  if (otpSel) {
    const prev = otpSel.value;
    otpSel.innerHTML = adminData.tenants
      .map((t) => `<option value="${esc(t.schemaName)}">${esc(t.name)} (${esc(t.schemaName)})</option>`)
      .join("");
    if (prev && adminData.tenants.some((t) => t.schemaName === prev)) {
      otpSel.value = prev;
    }
  }
  renderTenants();
  renderUsers();
  renderStaffOtpTable();
  renderReleases();
}

window.openSubscriptionModal = async (schemaName) => {
  const tenant = adminData.tenants.find((t) => t.schemaName === schemaName);
  const sub = tenant?.subscription;
  const recentKeysHtml = (tenant?.subscriptionKeys || []).length
    ? `<div class="mt-2 pt-2 border-t border-slate-200 max-h-28 overflow-y-auto text-[11px] space-y-1">
        <p class="font-bold text-slate-600 uppercase">Recent Tokens</p>
        ${tenant.subscriptionKeys
          .slice(0, 5)
          .map(
            (k) =>
              `<div class="flex justify-between font-mono"><span>${esc(k.keyCode)} (+${k.durationDays}d)</span><span class="${k.isRedeemed ? "text-emerald-700" : "text-amber-700"}">${k.isRedeemed ? "Applied" : "Pending"}</span></div>`
          )
          .join("")}
      </div>`
    : "";

  const { value: form } = await Swal.fire({
    title: `Subscription Token (${schemaName})`,
    html: `
      <div class="space-y-3 text-left text-sm">
        <div class="rounded-lg bg-slate-50 border border-slate-200 p-2.5 text-xs">
          <p>Current Status: <b>${esc(sub?.status || "ACTIVE")}</b> • Expires: <b>${esc((sub?.subscriptionEndsAt || "").slice(0, 10))}</b></p>
        </div>
        <div class="grid grid-cols-2 gap-2">
          <div>
            <label class="block text-xs font-semibold text-slate-600 mb-1">Preset Plan</label>
            <select id="subPlanPreset" class="w-full rounded-lg border border-slate-300 px-3 py-2 bg-white"
              onchange="document.getElementById('subDays').value = this.value === 'Annual' ? 365 : this.value === 'Monthly' ? 30 : document.getElementById('subDays').value;">
              <option value="Monthly">Monthly (30 days)</option>
              <option value="Annual">Annual (365 days)</option>
              <option value="Custom">Custom Days</option>
            </select>
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-600 mb-1">Number of Days</label>
            <input id="subDays" type="number" min="1" max="3650" value="30" class="w-full rounded-lg border border-slate-300 px-3 py-2" />
          </div>
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Notes (optional)</label>
          <input id="subNotes" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="e.g. EcoCash receipt #..." />
        </div>
        <div class="flex items-center gap-2">
          <input id="subApplyNow" type="checkbox" checked class="rounded border-slate-300" />
          <label for="subApplyNow" class="text-xs font-semibold text-slate-700">Apply days immediately (otherwise tablet grabs &amp; applies automatically on next sync)</label>
        </div>
        ${recentKeysHtml}
      </div>`,
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    confirmButtonText: "Issue Token",
    preConfirm: () => ({
      planLabel: document.getElementById("subPlanPreset").value,
      durationDays: Number(document.getElementById("subDays").value || 30),
      notes: document.getElementById("subNotes").value,
      applyNow: document.getElementById("subApplyNow").checked,
    }),
  });
  if (!form) return;
  try {
    const res = await adminFetch(`/api/public/admin/tenants/${encodeURIComponent(schemaName)}/subscription-keys/`, {
      method: "POST",
      body: JSON.stringify(form),
    });
    await Swal.fire({
      icon: "success",
      title: `Token: ${res.keyCode}`,
      html: `<p class="text-sm">+${res.durationDays} days ${res.isRedeemed ? "applied immediately" : "queued for automatic tablet pickup on next Portal sync"}.<br/>New expiry: <b>${esc((res.subscription?.subscriptionEndsAt || "").slice(0, 10))}</b></p>`,
    });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
};

window.toggleTenant = async (schema) => {
  try {
    await adminFetch(`/api/public/admin/tenants/${encodeURIComponent(schema)}/toggle/`, { method: "POST", body: "{}" });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
};

window.deleteTenant = async (schemaName) => {
  const tenant = adminData.tenants.find((t) => t.schemaName === schemaName);
  const displayName = tenant ? tenant.name : schemaName;
  const domainText = tenant ? tenant.domain : "";
  const { value: typed } = await Swal.fire({
    icon: "warning",
    title: `Delete Tenant: ${displayName}?`,
    html: `
      <div class="space-y-3 text-left text-sm">
        <div class="rounded-lg bg-red-50 border border-red-200 p-3 text-xs text-red-800 space-y-1">
          <p class="font-bold">This action is permanent and cannot be undone.</p>
          <p>Deleting <b>${esc(displayName)}</b>${domainText ? ` (<code>${esc(domainText)}</code>)` : ""} will permanently drop its PostgreSQL schema (<code>${esc(schemaName)}</code>), domain, branches, terminals, sales/stock data, subscription keys, and user memberships.</p>
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-700 mb-1">Type <code>${esc(schemaName)}</code> to confirm deletion:</label>
          <input id="confirmDeleteSchema" class="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm" placeholder="${esc(schemaName)}" autocomplete="off" />
        </div>
      </div>`,
    showCancelButton: true,
    confirmButtonColor: "#dc2626",
    confirmButtonText: "Permanently Delete Tenant",
    preConfirm: () => {
      const val = (document.getElementById("confirmDeleteSchema").value || "").trim();
      if (val !== schemaName) {
        Swal.showValidationMessage(`Please type "${schemaName}" exactly to confirm.`);
        return false;
      }
      return val;
    },
  });
  if (!typed) return;
  try {
    await adminFetch(`/api/public/admin/tenants/${encodeURIComponent(schemaName)}/delete/`, {
      method: "POST",
      body: "{}",
    });
    await Swal.fire({
      icon: "success",
      title: "Tenant Deleted",
      text: `${displayName} (${schemaName}) and its schema have been permanently deleted.`,
      timer: 2000,
      showConfirmButton: false,
    });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Delete Failed", text: err.message });
  }
};

window.toggleBranch = async (schema, branchId) => {
  try {
    await adminFetch(`/api/public/admin/tenants/${encodeURIComponent(schema)}/branches/${encodeURIComponent(branchId)}/toggle/`, {
      method: "POST",
      body: "{}",
    });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
};

window.toggleUserActive = async (userId, isActive) => {
  try {
    await adminFetch(`/api/public/admin/users/${userId}/update/`, {
      method: "POST",
      body: JSON.stringify({ isActive }),
    });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
};

window.toggleUserSuperuser = async (userId, isSuperuser) => {
  try {
    await adminFetch(`/api/public/admin/users/${userId}/update/`, {
      method: "POST",
      body: JSON.stringify({ isSuperuser }),
    });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
};

window.removeMembership = async (userId, schemaName) => {
  const user = adminData.users.find((u) => u.id === userId);
  const mem = user?.memberships?.find((m) => m.schemaName === schemaName);
  const confirm = await Swal.fire({
    icon: "question",
    title: "Deassign Tenant?",
    html: `<p class="text-sm text-slate-600">Remove <b>${esc(user?.email || `User #${userId}`)}</b> from tenant <b>${esc(mem?.companyName || schemaName)}</b> (<code>${esc(schemaName)}</code>)?</p>`,
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    confirmButtonText: "Deassign Tenant",
  });
  if (!confirm.isConfirmed) return;
  try {
    await adminFetch(`/api/public/admin/users/${userId}/memberships/${encodeURIComponent(schemaName)}/delete/`, {
      method: "POST",
      body: "{}",
    });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
};

window.openDeassignModal = async (userId) => {
  const user = adminData.users.find((u) => u.id === userId);
  const memberships = user?.memberships || [];
  if (!memberships.length) {
    Swal.fire({ icon: "info", title: "No Tenants Assigned", text: "This user currently has no tenant memberships." });
    return;
  }
  const options = memberships
    .map(
      (m) =>
        `<option value="${esc(m.schemaName)}">${esc(m.companyName || m.schemaName)} (${esc(m.schemaName)} — ${esc(m.role)}${m.branchCode ? ` / ${esc(m.branchCode)}` : ""})</option>`
    )
    .join("");
  const allOption =
    memberships.length > 1
      ? `<option value="__ALL__">All Assigned Tenants (${memberships.length})</option>`
      : "";

  const { value: selectedSchema } = await Swal.fire({
    title: `Deassign Tenant (${user.email})`,
    html: `
      <div class="space-y-3 text-left text-sm">
        <p class="text-xs text-slate-600">Choose which tenant assignment to remove from <b>${esc(user.email)}</b>:</p>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Assigned Tenant</label>
          <select id="deassignSchema" class="w-full rounded-lg border border-slate-300 px-3 py-2 bg-white">
            ${options}
            ${allOption}
          </select>
        </div>
      </div>`,
    showCancelButton: true,
    confirmButtonColor: "#dc2626",
    confirmButtonText: "Deassign",
    preConfirm: () => document.getElementById("deassignSchema").value,
  });
  if (!selectedSchema) return;
  try {
    if (selectedSchema === "__ALL__") {
      await adminFetch(`/api/public/admin/users/${userId}/memberships/`, {
        method: "POST",
        body: JSON.stringify({ action: "remove_all" }),
      });
    } else {
      await adminFetch(`/api/public/admin/users/${userId}/memberships/${encodeURIComponent(selectedSchema)}/delete/`, {
        method: "POST",
        body: "{}",
      });
    }
    await Swal.fire({
      icon: "success",
      title: "Tenant Deassigned",
      timer: 1400,
      showConfirmButton: false,
    });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
};

window.restorePosUserOtp = async (schemaName, staffId, username, fullName) => {
  const confirm = await Swal.fire({
    title: "Restore POS Password with OTP?",
    html: `<p class="text-sm text-slate-600">Generate a temporary 6-digit OTP for <b>${esc(fullName || username)}</b> (<code>@${esc(username)}</code>) in <b>${esc(schemaName)}</b>. They will be forced to create a new password after logging in with this OTP.</p>`,
    icon: "question",
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    confirmButtonText: "Generate 6-Digit OTP",
  });
  if (!confirm.isConfirmed) return;
  try {
    const res = await adminFetch(`/api/public/admin/tenants/${encodeURIComponent(schemaName)}/staff-otp/`, {
      method: "POST",
      body: JSON.stringify({ staffId, username }),
    });
    await Swal.fire({
      icon: "success",
      title: `OTP Issued for @${esc(res.username)}`,
      html: `
        <div class="space-y-3 text-center">
          <p class="text-xs text-slate-600">Tell <b>${esc(res.fullName)}</b> to enter their username <code>${esc(res.username)}</code> and this temporary OTP in the FreshStock POS app:</p>
          <div class="rounded-xl bg-slate-900 text-white py-3 px-4 font-mono text-2xl font-bold tracking-widest select-all">${esc(res.otpCode)}</div>
          <p class="text-[11px] text-slate-500">Valid for 24 hours. Immediately after signing in, the app will prompt them to create a new password.</p>
        </div>`,
    });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "OTP Error", text: err.message });
  }
};

window.openResetPwdModal = async (userId, email) => {
  const { value: form } = await Swal.fire({
    title: `Reset Password (${email})`,
    html: `<input id="admNewPwd" type="password" class="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" placeholder="New password (min 6 chars)" />`,
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    preConfirm: () => ({ newPassword: document.getElementById("admNewPwd").value }),
  });
  if (!form) return;
  try {
    await adminFetch(`/api/public/admin/users/${userId}/update/`, { method: "POST", body: JSON.stringify(form) });
    await Swal.fire({ icon: "success", title: "Password Updated", timer: 1400, showConfirmButton: false });
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
};

window.openAssignModal = async (userId) => {
  const options = adminData.tenants
    .map((t) => `<option value="${esc(t.schemaName)}">${esc(t.name)} (${esc(t.schemaName)})</option>`)
    .join("");
  if (!options) {
    Swal.fire({ icon: "warning", title: "No Tenants", text: "Create a tenant first." });
    return;
  }
  const { value: form } = await Swal.fire({
    title: "Assign Tenant Access",
    html: `
      <div class="space-y-3 text-left text-sm">
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Tenant</label>
          <select id="memSchema" class="w-full rounded-lg border border-slate-300 px-3 py-2 bg-white">${options}</select>
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Role</label>
          <select id="memRole" class="w-full rounded-lg border border-slate-300 px-3 py-2 bg-white">
            <option value="OWNER">OWNER (All Branches)</option>
            <option value="MANAGER">MANAGER (Optional Branch Lock)</option>
            <option value="CASHIER">CASHIER</option>
          </select>
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Branch Code (optional for MANAGER)</label>
          <input id="memBranch" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="e.g. BR01" />
        </div>
      </div>`,
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    preConfirm: () => ({
      schemaName: document.getElementById("memSchema").value,
      role: document.getElementById("memRole").value,
      branchCode: document.getElementById("memBranch").value,
      action: "upsert",
    }),
  });
  if (!form) return;
  try {
    await adminFetch(`/api/public/admin/users/${userId}/memberships/`, { method: "POST", body: JSON.stringify(form) });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
};

document.getElementById("addTenantBtn").addEventListener("click", async () => {
  const { value: form } = await Swal.fire({
    title: "Add New Tenant",
    html: `
      <div class="space-y-3 text-left text-sm">
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Company Name</label>
          <input id="tName" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="e.g. Highland Butcheries" />
        </div>
        <div class="grid grid-cols-2 gap-2">
          <div>
            <label class="block text-xs font-semibold text-slate-600 mb-1">Schema / Subdomain</label>
            <input id="tSlug" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="highland" />
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-600 mb-1">Currency</label>
            <input id="tCur" class="w-full rounded-lg border border-slate-300 px-3 py-2" value="USD" />
          </div>
        </div>
        <div class="grid grid-cols-2 gap-2">
          <div>
            <label class="block text-xs font-semibold text-slate-600 mb-1">Initial Branch Code</label>
            <input id="tBrCode" class="w-full rounded-lg border border-slate-300 px-3 py-2" value="BR01" />
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-600 mb-1">Initial Branch Name</label>
            <input id="tBrName" class="w-full rounded-lg border border-slate-300 px-3 py-2" value="Main Branch" />
          </div>
        </div>
      </div>`,
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    preConfirm: () => ({
      name: document.getElementById("tName").value,
      schemaName: document.getElementById("tSlug").value,
      currencyCode: document.getElementById("tCur").value,
      branchCode: document.getElementById("tBrCode").value,
      branchName: document.getElementById("tBrName").value,
    }),
  });
  if (!form) return;
  try {
    await adminFetch("/api/public/companies/", { method: "POST", body: JSON.stringify(form) });
    await Swal.fire({ icon: "success", title: "Tenant Added", timer: 1500, showConfirmButton: false });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
});

document.getElementById("adminAddBranchBtn").addEventListener("click", async () => {
  const schema = document.getElementById("adminTenantSelect").value;
  if (!schema) return;
  const { value: form } = await Swal.fire({
    title: `Add Branch (${schema})`,
    html: `
      <div class="space-y-3 text-left text-sm">
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Branch Code</label>
          <input id="abCode" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="BR02" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Branch Name</label>
          <input id="abName" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="Westgate Branch" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Address</label>
          <input id="abAddr" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="Optional address" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Phone</label>
          <input id="abPhone" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="Optional phone" />
        </div>
      </div>`,
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    preConfirm: () => ({
      code: document.getElementById("abCode").value,
      name: document.getElementById("abName").value,
      address: document.getElementById("abAddr").value,
      phone: document.getElementById("abPhone").value,
    }),
  });
  if (!form) return;
  try {
    await adminFetch(`/api/public/admin/tenants/${encodeURIComponent(schema)}/branches/`, {
      method: "POST",
      body: JSON.stringify(form),
    });
    await Swal.fire({ icon: "success", title: "Branch Added", timer: 1400, showConfirmButton: false });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
});

document.getElementById("adminPairBtn").addEventListener("click", async () => {
  const schema = document.getElementById("adminTenantSelect").value;
  const tenant = adminData.tenants.find((t) => t.schemaName === schema);
  if (!tenant || !tenant.branches.length) {
    Swal.fire({ icon: "warning", title: "No Branches", text: "Add a branch for this tenant first." });
    return;
  }
  const branchOpts = tenant.branches
    .map((b) => `<option value="${esc(b.id)}">${esc(b.code)} - ${esc(b.name)}</option>`)
    .join("");
  const { value: form } = await Swal.fire({
    title: `Pair Tablet (${schema})`,
    html: `
      <div class="space-y-3 text-left text-sm">
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Branch</label>
          <select id="apBranch" class="w-full rounded-lg border border-slate-300 px-3 py-2 bg-white">${branchOpts}</select>
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Terminal Code</label>
          <input id="apTerm" class="w-full rounded-lg border border-slate-300 px-3 py-2" value="T01" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Device Name</label>
          <input id="apDevice" class="w-full rounded-lg border border-slate-300 px-3 py-2" value="Counter Tablet" />
        </div>
      </div>`,
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    preConfirm: () => ({
      branchId: document.getElementById("apBranch").value,
      terminalCode: document.getElementById("apTerm").value,
      deviceName: document.getElementById("apDevice").value,
    }),
  });
  if (!form) return;
  try {
    const res = await adminFetch(`/api/public/admin/tenants/${encodeURIComponent(schema)}/pairing-codes/`, {
      method: "POST",
      body: JSON.stringify(form),
    });
    await Swal.fire({
      icon: "info",
      title: `Pairing Code: ${res.code}`,
      html: `<p class="text-sm">Enter this code on the Android tablet for <b>${esc(res.branchCode)}-${esc(res.terminalCode)}</b>.</p>`,
    });
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
});

document.getElementById("addUserBtn").addEventListener("click", async () => {
  const tenantOpts = [
    `<option value="">No tenant assignment yet</option>`,
    ...adminData.tenants.map((t) => `<option value="${esc(t.schemaName)}">${esc(t.name)} (${esc(t.schemaName)})</option>`),
  ].join("");
  const { value: form } = await Swal.fire({
    title: "Add User Account",
    html: `
      <div class="space-y-3 text-left text-sm">
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Email</label>
          <input id="uEmail" type="email" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="user@butchery.co.zw" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Full Name</label>
          <input id="uName" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="Tendai Moyo" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Initial Password</label>
          <input id="uPwd" type="password" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="Min 6 characters" />
        </div>
        <div class="flex items-center gap-2">
          <input id="uSuper" type="checkbox" class="rounded border-slate-300" />
          <label for="uSuper" class="text-xs font-semibold text-slate-700">Platform Superuser (Admin Access)</label>
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Assign to Tenant (optional)</label>
          <select id="uSchema" class="w-full rounded-lg border border-slate-300 px-3 py-2 bg-white">${tenantOpts}</select>
        </div>
        <div class="grid grid-cols-2 gap-2">
          <div>
            <label class="block text-xs font-semibold text-slate-600 mb-1">Tenant Role</label>
            <select id="uRole" class="w-full rounded-lg border border-slate-300 px-3 py-2 bg-white">
              <option value="OWNER">OWNER</option>
              <option value="MANAGER">MANAGER</option>
              <option value="CASHIER">CASHIER</option>
            </select>
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-600 mb-1">Branch Code</label>
            <input id="uBrCode" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="Optional for Manager" />
          </div>
        </div>
      </div>`,
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    preConfirm: () => ({
      email: document.getElementById("uEmail").value,
      fullName: document.getElementById("uName").value,
      password: document.getElementById("uPwd").value,
      isSuperuser: document.getElementById("uSuper").checked,
      schemaName: document.getElementById("uSchema").value,
      role: document.getElementById("uRole").value,
      branchCode: document.getElementById("uBrCode").value,
    }),
  });
  if (!form) return;
  try {
    await adminFetch("/api/public/admin/users/", { method: "POST", body: JSON.stringify(form) });
    await Swal.fire({ icon: "success", title: "User Created", timer: 1400, showConfirmButton: false });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
});

document.querySelectorAll(".admin-tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".admin-tab-btn").forEach((b) => {
      b.classList.remove("bg-rose-700", "text-white");
      b.classList.add("bg-white", "border", "border-slate-200", "text-slate-700");
    });
    btn.classList.add("bg-rose-700", "text-white");
    btn.classList.remove("bg-white", "border", "border-slate-200", "text-slate-700");
    document.querySelectorAll(".admin-panel").forEach((p) => p.classList.add("hidden"));
    document.getElementById(`admin-tab-${btn.dataset.tab}`).classList.remove("hidden");
  });
});

document.getElementById("publishReleaseBtn")?.addEventListener("click", async () => {
  const { value: form } = await Swal.fire({
    title: "Publish Android APK Release",
    html: `
      <div class="space-y-3 text-left text-sm">
        <div class="grid grid-cols-2 gap-2">
          <div>
            <label class="block text-xs font-semibold text-slate-600 mb-1">Version Name</label>
            <input id="relVerName" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="1.0.23" />
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-600 mb-1">Version Code</label>
            <input id="relVerCode" type="number" min="1" value="23" class="w-full rounded-lg border border-slate-300 px-3 py-2" />
          </div>
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">What's New</label>
          <textarea id="relNotes" rows="3" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="• New features and bug fixes"></textarea>
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Upload APK File (optional)</label>
          <input id="relFile" type="file" accept=".apk" class="w-full text-xs text-slate-600" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Or External APK URL (optional)</label>
          <input id="relUrl" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="https://..." />
        </div>
      </div>`,
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    preConfirm: () => {
      const fd = new FormData();
      fd.append("versionName", document.getElementById("relVerName").value);
      fd.append("versionCode", document.getElementById("relVerCode").value);
      fd.append("whatsNew", document.getElementById("relNotes").value);
      fd.append("downloadUrl", document.getElementById("relUrl").value);
      fd.append("isLatest", "true");
      const f = document.getElementById("relFile").files?.[0];
      if (f) fd.append("apkFile", f);
      return fd;
    },
  });
  if (!form) return;
  try {
    const res = await fetch("/api/public/admin/releases/", {
      method: "POST",
      headers: { "X-CSRFToken": window.FRESHSTOCK_CSRF, "X-Requested-With": "XMLHttpRequest" },
      body: form,
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to publish release");
    await Swal.fire({ icon: "success", title: `Published v${data.versionName}`, timer: 1500, showConfirmButton: false });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
});

document.getElementById("adminTenantSelect").addEventListener("change", renderBranches);
document.getElementById("otpTenantSelect")?.addEventListener("change", renderStaffOtpTable);
document.getElementById("issueUsernameOtpBtn")?.addEventListener("click", async () => {
  const schema = document.getElementById("otpTenantSelect")?.value || "";
  if (!schema) {
    Swal.fire({ icon: "warning", title: "No Tenant", text: "Create or select a tenant first." });
    return;
  }
  const { value: form } = await Swal.fire({
    title: `Issue POS OTP (${schema})`,
    html: `
      <div class="space-y-3 text-left text-sm">
        <p class="text-xs text-slate-500">Enter the exact POS username the caller uses on their tablet.</p>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">POS Username</label>
          <input id="otpTargetUser" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="e.g. cashier or owner@shop.co.zw" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Full Name (optional)</label>
          <input id="otpTargetName" class="w-full rounded-lg border border-slate-300 px-3 py-2" placeholder="e.g. Tendai Moyo" />
        </div>
      </div>`,
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    confirmButtonText: "Generate 6-Digit OTP",
    preConfirm: () => ({
      username: document.getElementById("otpTargetUser").value.trim().toLowerCase(),
      fullName: document.getElementById("otpTargetName").value.trim(),
      createIfMissing: true,
    }),
  });
  if (!form || !form.username) return;
  try {
    const res = await adminFetch(`/api/public/admin/tenants/${encodeURIComponent(schema)}/staff-otp/`, {
      method: "POST",
      body: JSON.stringify(form),
    });
    await Swal.fire({
      icon: "success",
      title: `OTP Issued for @${esc(res.username)}`,
      html: `
        <div class="space-y-3 text-center">
          <p class="text-xs text-slate-600">Tell <b>${esc(res.fullName)}</b> to log in on the FreshStock POS app with username <code>${esc(res.username)}</code> and OTP:</p>
          <div class="rounded-xl bg-slate-900 text-white py-3 px-4 font-mono text-2xl font-bold tracking-widest select-all">${esc(res.otpCode)}</div>
          <p class="text-[11px] text-slate-500">Valid for 24 hours. They will immediately be prompted to create a new password.</p>
        </div>`,
    });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "OTP Error", text: err.message });
  }
});

loadAdminOverview().catch((err) => {
  Swal.fire({ icon: "error", title: "Admin Load Error", text: err.message });
});
