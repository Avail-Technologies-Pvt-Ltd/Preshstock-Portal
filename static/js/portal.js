let cachedData = null;

function fmtMoney(cents, currency = "USD") {
  const num = Number(cents) || 0;
  const sign = num < 0 ? "-" : "";
  const val = (Math.abs(num) / 100).toFixed(2);
  return `${sign}${currency} ${val}`;
}

function fmtQty(milli, uom) {
  const val = ((Number(milli) || 0) / 1000).toFixed(3);
  return uom === "KG" ? `${val} kg` : `${val} pcs`;
}

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderProfitTrendChart(trend, cur) {
  const el = document.getElementById("profitTrendChart");
  if (!trend || !trend.length) {
    el.innerHTML = `<div class="h-36 flex items-center justify-center text-sm text-slate-400 bg-slate-50 rounded-xl">No synced sales data in this period yet.</div>`;
    return;
  }
  const maxVal = Math.max(100, ...trend.map((t) => Math.max(t.netSalesCents || 0, t.netProfitCents || 0)));
  el.innerHTML = `
    <div class="overflow-x-auto pb-1">
      <div class="flex items-end gap-2 sm:gap-3 h-40 min-w-[320px] pt-2 border-b border-slate-200">
        ${trend
          .map((t) => {
            const revPct = Math.max(2, Math.round(((t.netSalesCents || 0) / maxVal) * 100));
            const profCents = Number(t.netProfitCents || 0);
            const profPct = profCents > 0 ? Math.max(2, Math.round((profCents / maxVal) * 100)) : 2;
            const profColor = profCents < 0 ? "bg-rose-500" : "bg-emerald-600";
            return `
              <div class="flex-1 min-w-[36px] h-full flex flex-col items-center justify-end gap-1" title="${esc(t.date)}: Sales ${fmtMoney(t.netSalesCents, cur)} | Net Profit ${fmtMoney(profCents, cur)} | Shrinkage ${fmtMoney(t.shrinkageLossCents || 0, cur)}">
                <div class="w-full flex-1 flex items-end justify-center gap-1">
                  <div class="w-3 sm:w-4 rounded-t bg-slate-800 transition-all" style="height:${revPct}%"></div>
                  <div class="w-3 sm:w-4 rounded-t ${profColor} transition-all" style="height:${profPct}%"></div>
                </div>
                <span class="text-[10px] font-medium text-slate-500 whitespace-nowrap pb-1">${esc(t.label)}</span>
              </div>`;
          })
          .join("")}
      </div>
    </div>`;
}

function renderCategoryProfitChart(categories, cur) {
  const el = document.getElementById("categoryProfitChart");
  if (!categories || !categories.length) {
    el.innerHTML = `<div class="py-8 text-center text-sm text-slate-400">No category breakdown synced in this period yet.</div>`;
    return;
  }
  const topVal = Math.max(100, ...categories.map((c) => Math.max(c.profitCents || 0, c.salesCents || 0)));
  el.innerHTML = categories
    .slice(0, 6)
    .map((c) => {
      const pct = Math.max(4, Math.min(100, Math.round((Math.max(0, c.profitCents || 0) / topVal) * 100)));
      const margin = Number(c.marginPct || 0).toFixed(1);
      return `
        <div class="space-y-1">
          <div class="flex items-center justify-between text-xs sm:text-sm">
            <span class="font-semibold text-slate-800">${esc(c.category)}</span>
            <span class="font-bold text-emerald-700">${fmtMoney(c.profitCents || 0, cur)} <span class="text-slate-400 font-normal">(${margin}%)</span></span>
          </div>
          <div class="w-full h-2.5 bg-slate-100 rounded-full overflow-hidden">
            <div class="h-full bg-emerald-600 rounded-full" style="width:${pct}%"></div>
          </div>
          <p class="text-[11px] text-slate-500">Sales ${fmtMoney(c.salesCents || 0, cur)} • Batch Cost ${fmtMoney(c.costCents || 0, cur)} • ${fmtQty(c.qtyBaseMilli || 0, c.uom || "KG")}</p>
        </div>`;
    })
    .join("");
}

function renderBranchComparison(branches, cur) {
  const el = document.getElementById("branchComparisonList");
  if (!branches || !branches.length) {
    el.innerHTML = `<div class="py-8 text-center text-sm text-slate-400">No branch profit totals for this period yet.</div>`;
    return;
  }
  const topProfit = Math.max(100, ...branches.map((b) => Math.max(0, b.netProfitCents || 0)));
  el.innerHTML = branches
    .map((b) => {
      const ratio = Math.max(4, Math.min(100, Math.round((Math.max(0, b.netProfitCents || 0) / topProfit) * 100)));
      const profColor = (b.netProfitCents || 0) < 0 ? "text-rose-700" : "text-emerald-700";
      const barColor = (b.netProfitCents || 0) < 0 ? "bg-rose-600" : "bg-slate-800";
      return `
        <div class="space-y-1">
          <div class="flex items-center justify-between text-xs sm:text-sm">
            <span class="font-semibold text-slate-800">${esc(b.branchCode)} - ${esc(b.branchName)}</span>
            <span class="font-bold ${profColor}">${fmtMoney(b.netProfitCents || 0, cur)} (${Number(b.marginPct || 0).toFixed(1)}%)</span>
          </div>
          <div class="w-full h-2.5 bg-slate-100 rounded-full overflow-hidden">
            <div class="h-full ${barColor} rounded-full" style="width:${ratio}%"></div>
          </div>
          <p class="text-[11px] text-slate-500">Sales ${fmtMoney(b.netSalesCents || 0, cur)} • Shrinkage ${fmtMoney(b.shrinkageLossCents || 0, cur)} • ${b.txCount || 0} txns</p>
        </div>`;
    })
    .join("");
}

async function apiFetch(url, options = {}) {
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
    throw new Error("Session expired. Redirecting to sign in...");
  }
  const contentType = res.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) {
    throw new Error(`Unexpected server response (HTTP ${res.status}). Please refresh in a few seconds.`);
  }
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}

async function loadOverview(populateBranches = false) {
  const branchId = document.getElementById("branchFilter")?.value || "";
  const days = document.getElementById("daysFilter")?.value || "30";
  const params = new URLSearchParams({ days });
  if (branchId) params.set("branchId", branchId);
  const data = await apiFetch(`/api/portal/overview/?${params.toString()}`);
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
      opt.textContent = `${b.code} - ${b.name}`;
      sel.appendChild(opt);
    }
  }

  document.getElementById("kpiNetSales").textContent = fmtMoney(data.kpis.netSalesCents, cur);
  document.getElementById("kpiBatchCost").textContent = fmtMoney(data.kpis.batchCostCents ?? data.kpis.fifoCogsCents, cur);
  document.getElementById("kpiShrinkage").textContent = fmtMoney(data.kpis.shrinkageLossCents || 0, cur);
  const returnsCents = Number(data.kpis.customerReturnsCents || 0);
  document.getElementById("kpiReturnsSub").textContent =
    returnsCents > 0 ? `Returns: -${fmtMoney(returnsCents, cur)}` : "Spoilage & trim loss";
  const netProfitEl = document.getElementById("kpiNetProfit");
  const netProfitVal = Number(data.kpis.netProfitCents ?? data.kpis.grossProfitCents ?? 0);
  netProfitEl.textContent = fmtMoney(netProfitVal, cur);
  netProfitEl.className = `text-lg sm:text-xl font-bold mt-1 truncate ${netProfitVal < 0 ? "text-rose-700" : "text-emerald-700"}`;
  document.getElementById("kpiNetMargin").textContent = `${Number(data.kpis.netMarginPct || 0).toFixed(1)}% net margin`;
  document.getElementById("kpiStockCost").textContent = fmtMoney(data.kpis.stockCostValueCents, cur);
  document.getElementById("kpiStockRetail").textContent = fmtMoney(data.kpis.stockRetailValueCents, cur);

  const analytics = data.analytics || {};
  renderProfitTrendChart(analytics.profitTrend || [], cur);
  renderCategoryProfitChart(analytics.categoryProfit || [], cur);
  renderBranchComparison(analytics.branchComparison || [], cur);

  document.getElementById("summariesCards").innerHTML = data.summaries.length
    ? data.summaries
        .map((s) => {
          const payText =
            Object.entries(s.paymentBreakdown || {})
              .map(([k, v]) => `${k}: ${fmtMoney(v, cur)}`)
              .join(" • ") || "-";
          const netP = Number(s.netProfitCents ?? s.grossProfitCents ?? 0);
          const badgeClass = netP < 0 ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700";
          const prefix = netP >= 0 ? "+" : "";
          return `
      <div class="p-4 space-y-2">
        <div class="flex items-start justify-between gap-2">
          <div>
            <p class="font-semibold text-slate-900 text-sm">${esc(s.branchCode)} - ${esc(s.branchName)}</p>
            <p class="text-xs text-slate-500">${esc(s.businessDate)} • ${s.transactionCount} txns (${s.voidCount} void)</p>
          </div>
          <span class="rounded-lg ${badgeClass} px-2.5 py-1 text-xs font-bold shrink-0">
            ${prefix}${fmtMoney(netP, cur)}
          </span>
        </div>
        <div class="grid grid-cols-3 gap-2 text-xs bg-slate-50 rounded-xl p-2.5">
          <div><span class="text-slate-500 block">Net Sales</span><span class="font-semibold text-slate-900">${fmtMoney(s.netSalesCents, cur)}</span></div>
          <div><span class="text-slate-500 block">Batch Cost</span><span class="font-semibold text-slate-700">${fmtMoney(s.batchCostCents ?? s.fifoCogsCents, cur)}</span></div>
          <div><span class="text-slate-500 block">Shrinkage</span><span class="font-semibold text-amber-700">${fmtMoney(s.shrinkageLossCents || 0, cur)}</span></div>
        </div>
        <p class="text-xs text-slate-600">${payText}</p>
      </div>`;
        })
        .join("")
    : `<div class="p-6 text-center text-sm text-slate-400">No synced summaries yet.</div>`;

  document.getElementById("summariesBody").innerHTML = data.summaries.length
    ? data.summaries
        .map((s) => {
          const netP = Number(s.netProfitCents ?? s.grossProfitCents ?? 0);
          const profitColor = netP < 0 ? "text-rose-700" : "text-emerald-700";
          return `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3">${esc(s.businessDate)}</td>
        <td class="px-4 py-3 font-medium">${esc(s.branchCode)} - ${esc(s.branchName)}</td>
        <td class="px-4 py-3">${s.transactionCount} (${s.voidCount} void)</td>
        <td class="px-4 py-3">${fmtMoney(s.netSalesCents, cur)}</td>
        <td class="px-4 py-3">${fmtMoney(s.batchCostCents ?? s.fifoCogsCents, cur)}</td>
        <td class="px-4 py-3 text-amber-700">${fmtMoney(s.shrinkageLossCents || 0, cur)}</td>
        <td class="px-4 py-3 font-semibold ${profitColor}">${fmtMoney(netP, cur)}</td>
        <td class="px-4 py-3 text-xs text-slate-600">${Object.entries(s.paymentBreakdown || {})
          .map(([k, v]) => `${esc(k)}: ${fmtMoney(v, cur)}`)
          .join(", ") || "-"}</td>
      </tr>`;
        })
        .join("")
    : `<tr><td colspan="8" class="px-4 py-6 text-center text-slate-400">No synced summaries yet.</td></tr>`;

  document.getElementById("stockCards").innerHTML = data.stockValuations.length
    ? data.stockValuations
        .map(
          (v) => `
      <div class="p-4 space-y-2">
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0">
            <p class="font-semibold text-slate-900 text-sm truncate">${v.productName} ${
              v.isLowStock
                ? '<span class="ml-1 inline-block rounded bg-amber-100 text-amber-800 px-2 py-0.5 text-[11px]">Low</span>'
                : ""
            }</p>
            <p class="text-xs text-slate-500">${v.branchCode} — ${v.branchName}${v.productDescription ? " • " + v.productDescription : ""}</p>
          </div>
          <span class="font-mono text-xs font-bold bg-slate-100 text-slate-800 px-2 py-1 rounded-lg shrink-0">
            ${fmtQty(v.qtyOnHandMilli, v.baseUom)}
          </span>
        </div>
        <div class="grid grid-cols-3 gap-2 text-xs bg-slate-50 rounded-xl p-2.5">
          <div><span class="text-slate-500 block">Batches</span><span class="font-semibold">${v.activeBatchCount}</span></div>
          <div><span class="text-slate-500 block">Cost Val</span><span class="font-semibold">${fmtMoney(v.stockCostValueCents, cur)}</span></div>
          <div><span class="text-slate-500 block">Retail Val</span><span class="font-semibold text-rose-700">${fmtMoney(v.stockRetailValueCents, cur)}</span></div>
        </div>
      </div>`
        )
        .join("")
    : `<div class="p-6 text-center text-sm text-slate-400">No synced stock valuations yet.</div>`;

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

  document.getElementById("productsCards").innerHTML = data.products.length
    ? data.products
        .map(
          (p) => `
      <div class="p-4 flex items-center justify-between gap-3">
        <div class="min-w-0 space-y-0.5">
          <div class="flex items-center gap-2">
            <p class="font-semibold text-slate-900 text-sm truncate">${p.name}</p>
            <span class="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-mono text-slate-600 shrink-0">${p.baseUom}</span>
          </div>
          <p class="text-xs font-mono text-slate-500">${p.sku}</p>
          <p class="text-xs text-slate-500 truncate">${p.description || "-"}</p>
          <p class="text-sm font-bold text-rose-700 pt-0.5">${fmtMoney(p.sellPriceCents, cur)}</p>
        </div>
        <button onclick="openProductModal('${p.id}')"
          class="min-h-[40px] rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100 px-3.5 py-2 text-xs font-semibold text-blue-700 shrink-0">
          Edit
        </button>
      </div>`
        )
        .join("")
    : `<div class="p-6 text-center text-sm text-slate-400">No products yet.</div>`;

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

  document.getElementById("terminalsCards").innerHTML = data.terminals.length
    ? data.terminals
        .map(
          (t) => `
      <div class="p-4 flex items-center justify-between gap-3">
        <div class="min-w-0">
          <p class="font-semibold text-slate-900 text-sm">${t.deviceName}</p>
          <p class="text-xs text-slate-500">${t.branchCode} — ${t.branchName}</p>
          <p class="text-xs text-slate-500 mt-1">Last Sync: ${t.lastSeenAt ? new Date(t.lastSeenAt).toLocaleString() : "Never synced"}</p>
        </div>
        <span class="rounded-lg bg-slate-100 px-2.5 py-1 font-mono text-xs font-bold text-slate-700 shrink-0">${t.code}</span>
      </div>`
        )
        .join("")
    : `<div class="p-6 text-center text-sm text-slate-400">No paired tablets yet.</div>`;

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
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">SKU</label>
          <input id="swSku" class="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base sm:text-sm focus:border-rose-600 focus:outline-none" value="${existing ? existing.sku : ""}" placeholder="BEEF-STEAK" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Product Name</label>
          <input id="swName" class="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base sm:text-sm focus:border-rose-600 focus:outline-none" value="${existing ? existing.name : ""}" placeholder="Beef Sirloin Steak" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Description</label>
          <input id="swDesc" class="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base sm:text-sm focus:border-rose-600 focus:outline-none" value="${existing ? existing.description : ""}" placeholder="Grade A chilled cut" />
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <div>
            <label class="block text-xs font-semibold text-slate-600 mb-1">Default UoM</label>
            <select id="swUom" class="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base sm:text-sm bg-white focus:border-rose-600 focus:outline-none">
              <option value="KG" ${!existing || existing.baseUom === "KG" ? "selected" : ""}>KG (Kilogram)</option>
              <option value="PIECE" ${existing && existing.baseUom === "PIECE" ? "selected" : ""}>PIECE</option>
            </select>
          </div>
          <div>
            <label class="block text-xs font-semibold text-slate-600 mb-1">Price (in cents)</label>
            <input id="swPrice" type="number" inputmode="numeric" class="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base sm:text-sm focus:border-rose-600 focus:outline-none" value="${existing ? existing.sellPriceCents : 1000}" />
          </div>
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
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Branch Code</label>
          <input id="brCode" class="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base sm:text-sm focus:border-rose-600 focus:outline-none" placeholder="e.g. BR03" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Branch Name</label>
          <input id="brName" class="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base sm:text-sm focus:border-rose-600 focus:outline-none" placeholder="Branch Name" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Address (optional)</label>
          <input id="brAddr" class="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base sm:text-sm focus:border-rose-600 focus:outline-none" placeholder="Address (optional)" />
        </div>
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
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Branch</label>
          <select id="pairBranch" class="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base sm:text-sm bg-white focus:border-rose-600 focus:outline-none">${optionsHtml}</select>
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Terminal Code</label>
          <input id="pairTerm" class="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base sm:text-sm focus:border-rose-600 focus:outline-none" value="T01" placeholder="T01" />
        </div>
        <div>
          <label class="block text-xs font-semibold text-slate-600 mb-1">Device Name</label>
          <input id="pairName" class="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-base sm:text-sm focus:border-rose-600 focus:outline-none" value="Counter Tablet" placeholder="Device Name" />
        </div>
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

document.getElementById("branchFilter")?.addEventListener("change", () => loadOverview(false));
document.getElementById("daysFilter")?.addEventListener("change", () => loadOverview(false));
document.getElementById("refreshBtn")?.addEventListener("click", () => loadOverview(false));

loadOverview(true).catch((err) => {
  Swal.fire({ icon: "error", title: "Load Error", text: err.message });
});
