let adminData = { tenants: [], users: [] };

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

function renderTenants() {
  const body = document.getElementById("adminTenantsBody");
  body.innerHTML = adminData.tenants.length
    ? adminData.tenants
        .map(
          (t) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3 font-semibold text-slate-900">${esc(t.name)}</td>
        <td class="px-4 py-3 font-mono text-xs text-slate-700">${esc(t.schemaName)}</td>
        <td class="px-4 py-3 text-xs text-slate-600">${esc(t.domain)}${esc(window.FRESHSTOCK_PORT_SUFFIX)}</td>
        <td class="px-4 py-3 font-mono text-xs">${esc(t.currencyCode)}</td>
        <td class="px-4 py-3 text-xs text-slate-700">${t.branchCount} branches / ${t.memberCount} users</td>
        <td class="px-4 py-3">
          <span class="rounded-full px-2.5 py-0.5 text-xs font-semibold ${t.isActive ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"}">
            ${t.isActive ? "Active" : "Disabled"}
          </span>
        </td>
        <td class="px-4 py-3 space-x-2 whitespace-nowrap">
          <a href="/workspaces/select/${encodeURIComponent(t.schemaName)}/" class="text-blue-600 hover:underline text-xs font-semibold">View</a>
          <button onclick="toggleTenant('${esc(t.schemaName)}')" class="text-slate-700 hover:underline text-xs font-semibold">${t.isActive ? "Disable" : "Enable"}</button>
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
                  <button onclick="removeMembership(${u.id}, '${esc(m.schemaName)}')" class="ml-1 text-rose-600 font-bold" title="Remove access">&times;</button>
                </span>`
                )
                .join("")
            : `<span class="text-xs text-slate-400">No tenant memberships</span>`;
          return `
        <tr class="hover:bg-slate-50 align-top">
          <td class="px-4 py-3 font-mono text-xs font-semibold text-slate-900">${esc(u.email)}</td>
          <td class="px-4 py-3 text-sm text-slate-700">${esc(u.fullName || "-")}</td>
          <td class="px-4 py-3 space-x-1 whitespace-nowrap">${badges.join(" ")}</td>
          <td class="px-4 py-3">${memberships}</td>
          <td class="px-4 py-3 space-x-2 whitespace-nowrap text-xs font-semibold">
            <button onclick="openAssignModal(${u.id})" class="text-blue-600 hover:underline">Assign Tenant</button>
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
  renderTenants();
  renderUsers();
}

window.toggleTenant = async (schema) => {
  try {
    await adminFetch(`/api/public/admin/tenants/${encodeURIComponent(schema)}/toggle/`, { method: "POST", body: "{}" });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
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
  try {
    await adminFetch(`/api/public/admin/users/${userId}/memberships/`, {
      method: "POST",
      body: JSON.stringify({ schemaName, action: "remove" }),
    });
    await loadAdminOverview();
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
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

document.getElementById("adminTenantSelect").addEventListener("change", renderBranches);

loadAdminOverview().catch((err) => {
  Swal.fire({ icon: "error", title: "Admin Load Error", text: err.message });
});
