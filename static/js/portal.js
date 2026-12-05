let cachedData = null;

function fmtMoney(cents, currency = "USD") {
  const val = ((Number(cents) || 0) / 100).toFixed(2);
  return `${currency} ${val}`;
}

function fmtQty(milli, uom) {
  const val = ((Number(milli) || 0) / 1000).toFixed(3);
  return uom === "KG" ? `${val} kg` : `${val} pcs`;
}

async function apiFetch(url, options = {}) {
  const headers = Object.assign(
    { "Content-Type": "application/json", "X-CSRFToken": window.FRESHSTOCK_CSRF },
    options.headers || {}
  );
  const res = await fetch(url, Object.assign({}, options, { headers }));
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}

async function loadOverview(populateBranches = false) {
  const branchId = document.getElementById("branchFilter").value;
  const qs = branchId ? `?branchId=${encodeURIComponent(branchId)}` : "";
  const data = await apiFetch(`/api/portal/overview/${qs}`);
  cachedData = data;
  const cur = data.company.currencyCode || "USD";

  if (populateBranches) {
    const sel = document.getElementById("branchFilter");
    sel.innerHTML = window.FRESHSTOCK_USER_BRANCH
      ? ""
      : `<option value="">All Branches (${data.branches.length})</option>`;
    for (const b of data.branches) {
      const opt = document.createElement("option");
      opt.value = b.id;
      opt.textContent = `${b.code} — ${b.name}`;
      sel.appendChild(opt);
    }
  }

  document.getElementById("kpiNetSales").textContent = fmtMoney(data.kpis.netSalesCents, cur);
  document.getElementById("kpiProfit").textContent = fmtMoney(data.kpis.grossProfitCents, cur);
  document.getElementById("kpiStockCost").textContent = fmtMoney(data.kpis.stockCostValueCents, cur);
  document.getElementById("kpiStockRetail").textContent = fmtMoney(data.kpis.stockRetailValueCents, cur);

  document.getElementById("summariesBody").innerHTML = data.summaries.length
    ? data.summaries
        .map(
          (s) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3">${s.businessDate}</td>
        <td class="px-4 py-3 font-medium">${s.branchCode} — ${s.branchName}</td>
        <td class="px-4 py-3">${s.transactionCount} (${s.voidCount} void)</td>
        <td class="px-4 py-3">${fmtMoney(s.netSalesCents, cur)}</td>
        <td class="px-4 py-3">${fmtMoney(s.fifoCogsCents, cur)}</td>
        <td class="px-4 py-3 font-semibold text-emerald-700">${fmtMoney(s.grossProfitCents, cur)}</td>
        <td class="px-4 py-3 text-xs text-slate-600">${Object.entries(s.paymentBreakdown || {})
          .map(([k, v]) => `${k}: ${fmtMoney(v, cur)}`)
          .join(", ") || "-"}</td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="7" class="px-4 py-6 text-center text-slate-400">No synced summaries yet.</td></tr>`;

  document.getElementById("stockBody").innerHTML = data.stockValuations.length
    ? data.stockValuations
        .map(
          (v) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3">${v.branchCode} — ${v.branchName}</td>
        <td class="px-4 py-3 font-semibold">${v.productName} ${
            v.isLowStock
              ? '<span class="ml-1 inline-block rounded bg-amber-100 text-amber-800 px-2 py-0.5 text-xs">Low</span>'
              : ""
          }</td>
        <td class="px-4 py-3 text-slate-600">${v.productDescription || "-"}</td>
        <td class="px-4 py-3 font-mono">${fmtQty(v.qtyOnHandMilli, v.baseUom)}</td>
        <td class="px-4 py-3">${v.activeBatchCount}</td>
        <td class="px-4 py-3 font-semibold">${fmtMoney(v.stockCostValueCents, cur)}</td>
        <td class="px-4 py-3">${fmtMoney(v.stockRetailValueCents, cur)}</td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="7" class="px-4 py-6 text-center text-slate-400">No synced stock valuations yet.</td></tr>`;

  document.getElementById("productsBody").innerHTML = data.products.length
    ? data.products
        .map(
          (p) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3 font-mono text-xs">${p.sku}</td>
        <td class="px-4 py-3 font-semibold">${p.name}</td>
        <td class="px-4 py-3 text-slate-600">${p.description || "-"}</td>
        <td class="px-4 py-3">${p.baseUom}</td>
        <td class="px-4 py-3 font-semibold">${fmtMoney(p.sellPriceCents, cur)}</td>
        <td class="px-4 py-3">
          <button onclick="openProductModal('${p.id}')" class="text-blue-600 hover:underline text-xs font-semibold">Edit</button>
        </td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="6" class="px-4 py-6 text-center text-slate-400">No products yet.</td></tr>`;

  document.getElementById("terminalsBody").innerHTML = data.terminals.length
    ? data.terminals
        .map(
          (t) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3">${t.branchCode} — ${t.branchName}</td>
        <td class="px-4 py-3 font-mono">${t.code}</td>
        <td class="px-4 py-3">${t.deviceName}</td>
        <td class="px-4 py-3 text-slate-600">${t.lastSeenAt ? new Date(t.lastSeenAt).toLocaleString() : "Never synced"}</td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="4" class="px-4 py-6 text-center text-slate-400">No paired tablets yet.</td></tr>`;
}

window.openProductModal = async (productId = null) => {
  const existing = productId && cachedData ? cachedData.products.find((p) => p.id === productId) : null;
  const { value: formValues } = await Swal.fire({
    title: existing ? "Edit Product" : "Add Butchery Product",
    html: `
      <div class="space-y-3 text-left text-sm">
        <div><label class="font-semibold">SKU</label>
          <input id="swSku" class="swal2-input !m-0 !mt-1 !w-full" value="${existing ? existing.sku : ""}" placeholder="BEEF-STEAK" /></div>
        <div><label class="font-semibold">Product Name</label>
          <input id="swName" class="swal2-input !m-0 !mt-1 !w-full" value="${existing ? existing.name : ""}" placeholder="Beef Sirloin Steak" /></div>
        <div><label class="font-semibold">Description</label>
          <input id="swDesc" class="swal2-input !m-0 !mt-1 !w-full" value="${existing ? existing.description : ""}" placeholder="Grade A chilled cut" /></div>
        <div class="grid grid-cols-2 gap-2">
          <div><label class="font-semibold">Default UoM</label>
            <select id="swUom" class="swal2-select !m-0 !mt-1 !w-full">
              <option value="KG" ${!existing || existing.baseUom === "KG" ? "selected" : ""}>KG (Kilogram)</option>
              <option value="PIECE" ${existing && existing.baseUom === "PIECE" ? "selected" : ""}>PIECE</option>
            </select></div>
          <div><label class="font-semibold">Price (in cents)</label>
            <input id="swPrice" type="number" class="swal2-input !m-0 !mt-1 !w-full" value="${existing ? existing.sellPriceCents : 1000}" /></div>
        </div>
      </div>`,
    focusConfirm: false,
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    preConfirm: () => ({
      id: existing ? existing.id : null,
      sku: document.getElementById("swSku").value,
      name: document.getElementById("swName").value,
      description: document.getElementById("swDesc").value,
      baseUom: document.getElementById("swUom").value,
      sellPriceCents: Number(document.getElementById("swPrice").value || 0),
    }),
  });

  if (!formValues) return;
  try {
    await apiFetch("/api/portal/products/", { method: "POST", body: JSON.stringify(formValues) });
    await Swal.fire({ icon: "success", title: "Saved", text: "Product queued for tablet sync.", timer: 1800, showConfirmButton: false });
    await loadOverview(false);
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
};

document.getElementById("addProductBtn").addEventListener("click", () => window.openProductModal(null));

document.getElementById("addBranchBtn").addEventListener("click", async () => {
  const { value: formValues } = await Swal.fire({
    title: "Add New Branch",
    html: `
      <div class="space-y-3 text-left text-sm">
        <input id="brCode" class="swal2-input !m-0 !w-full" placeholder="Branch Code (e.g. BR03)" />
        <input id="brName" class="swal2-input !m-0 !w-full" placeholder="Branch Name" />
        <input id="brAddr" class="swal2-input !m-0 !w-full" placeholder="Address (optional)" />
      </div>`,
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    preConfirm: () => ({
      code: document.getElementById("brCode").value,
      name: document.getElementById("brName").value,
      address: document.getElementById("brAddr").value,
    }),
  });
  if (!formValues) return;
  try {
    await apiFetch("/api/portal/branches/", { method: "POST", body: JSON.stringify(formValues) });
    await Swal.fire({ icon: "success", title: "Branch Added", timer: 1600, showConfirmButton: false });
    await loadOverview(true);
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
});

document.getElementById("pairTabletBtn").addEventListener("click", async () => {
  if (!cachedData || !cachedData.branches.length) return;
  const optionsHtml = cachedData.branches.map((b) => `<option value="${b.id}">${b.code} — ${b.name}</option>`).join("");
  const { value: formValues } = await Swal.fire({
    title: "Pair Android Tablet",
    html: `
      <div class="space-y-3 text-left text-sm">
        <select id="pairBranch" class="swal2-select !m-0 !w-full">${optionsHtml}</select>
        <input id="pairTerm" class="swal2-input !m-0 !w-full" value="T01" placeholder="Terminal Code (T01)" />
        <input id="pairName" class="swal2-input !m-0 !w-full" value="Counter Tablet" placeholder="Device Name" />
      </div>`,
    showCancelButton: true,
    confirmButtonColor: "#be123c",
    preConfirm: () => ({
      branchId: document.getElementById("pairBranch").value,
      terminalCode: document.getElementById("pairTerm").value,
      deviceName: document.getElementById("pairName").value,
    }),
  });
  if (!formValues) return;
  try {
    const res = await apiFetch("/api/portal/pairing-codes/", { method: "POST", body: JSON.stringify(formValues) });
    await Swal.fire({
      icon: "info",
      title: `Pairing Code: ${res.code}`,
      html: `<p class="text-sm">Enter this code in the Android tablet setup screen for <b>${res.branchCode}-${res.terminalCode}</b>. Valid for 30 minutes.</p>`,
    });
  } catch (err) {
    Swal.fire({ icon: "error", title: "Error", text: err.message });
  }
});

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.classList.remove("bg-rose-700", "text-white");
      b.classList.add("bg-white", "border", "border-slate-200", "text-slate-700");
    });
    btn.classList.add("bg-rose-700", "text-white");
    btn.classList.remove("bg-white", "border", "border-slate-200", "text-slate-700");

    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
    document.getElementById(`tab-${btn.dataset.tab}`).classList.remove("hidden");
  });
});

document.getElementById("branchFilter").addEventListener("change", () => loadOverview(false));
document.getElementById("refreshBtn").addEventListener("click", () => loadOverview(false));

loadOverview(true).catch((err) => {
  Swal.fire({ icon: "error", title: "Load Error", text: err.message });
});
