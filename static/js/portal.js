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

  const kpis = data.kpis || {};
  const lastNet = kpis.lastNetSalesCents ?? kpis.netSalesCents ?? 0;
  document.getElementById("kpiLastNetSales").textContent = fmtMoney(lastNet, cur);
  const lastDateLabel = kpis.lastSalesDate ? `${kpis.lastSalesDate} • ` : "";
  document.getElementById("kpiLastNetSalesSub").textContent = `${lastDateLabel}Period: ${fmtMoney(kpis.netSalesCents, cur)}`;

  const netProfitEl = document.getElementById("kpiNetProfit");
  const netProfitVal = Number(kpis.netProfitCents ?? kpis.grossProfitCents ?? 0);
  netProfitEl.textContent = fmtMoney(netProfitVal, cur);
  netProfitEl.className = `text-lg sm:text-2xl font-bold mt-1 truncate ${netProfitVal < 0 ? "text-rose-700" : "text-emerald-700"}`;
  const shrinkNote = (kpis.shrinkageLossCents || 0) > 0 ? ` • Shrink: ${fmtMoney(kpis.shrinkageLossCents, cur)}` : "";
  document.getElementById("kpiNetMargin").textContent = `${Number(kpis.netMarginPct || 0).toFixed(1)}% net margin${shrinkNote}`;

  document.getElementById("kpiStockCost").textContent = fmtMoney(kpis.stockCostValueCents, cur);
  const totalBatches = (data.stockValuations || []).reduce((acc, v) => acc + Number(v.activeBatchCount || 0), 0);
  document.getElementById("kpiStockSub").textContent = `${(data.stockValuations || []).length} cuts • ${totalBatches} batches`;

  document.getElementById("kpiStockRetail").textContent = fmtMoney(kpis.stockRetailValueCents, cur);
  const upside = Number(kpis.stockRetailValueCents || 0) - Number(kpis.stockCostValueCents || 0);
  document.getElementById("kpiRetailSub").textContent = `Est. margin: ${fmtMoney(upside, cur)}`;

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
            <p class="font-semibold text-slate-900 text-sm truncate">${esc(v.productName)} ${
              v.isLowStock
                ? '<span class="ml-1 inline-block rounded bg-amber-100 text-amber-800 px-2 py-0.5 text-[11px]">Low</span>'
                : ""
            }</p>
            <p class="text-xs text-slate-500">${esc(v.branchCode)} - ${esc(v.branchName)}</p>
          </div>
          <span class="font-mono text-xs font-bold bg-slate-100 text-slate-800 px-2 py-1 rounded-lg shrink-0">
            ${fmtQty(v.qtyOnHandMilli, v.baseUom)}
          </span>
        </div>
        <div class="grid grid-cols-3 gap-2 text-xs bg-slate-50 rounded-xl p-2.5">
          <div><span class="text-slate-500 block">Sell Price</span><span class="font-semibold">${fmtMoney(v.sellingPriceCents || 0, cur)}/${esc(v.baseUom)}</span></div>
          <div><span class="text-slate-500 block">Avg Buying</span><span class="font-semibold">${fmtMoney(v.avgBuyingCents || 0, cur)}/${esc(v.baseUom)}</span></div>
          <div><span class="text-slate-500 block">Stock Val</span><span class="font-semibold text-slate-900">${fmtMoney(v.stockCostValueCents, cur)}</span></div>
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
        <td class="px-4 py-3 font-semibold">${esc(v.productName)} ${
            v.isLowStock
              ? '<span class="ml-1 inline-block rounded bg-amber-100 text-amber-800 px-2 py-0.5 text-xs">Low</span>'
              : ""
          }</td>
        <td class="px-4 py-3 text-slate-600">${esc(v.branchCode)} - ${esc(v.branchName)}</td>
        <td class="px-4 py-3 font-mono">${fmtQty(v.qtyOnHandMilli, v.baseUom)}</td>
        <td class="px-4 py-3 font-semibold text-rose-700">${fmtMoney(v.sellingPriceCents || 0, cur)} / ${esc(v.baseUom)}</td>
        <td class="px-4 py-3 text-slate-700">${fmtMoney(v.avgBuyingCents || 0, cur)} / ${esc(v.baseUom)}</td>
        <td class="px-4 py-3 font-semibold">${fmtMoney(v.stockCostValueCents, cur)}</td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="6" class="px-4 py-6 text-center text-slate-400">No synced stock valuations yet.</td></tr>`;

  const expenses = data.expenses || [];
  document.getElementById("expensesCards").innerHTML = expenses.length
    ? expenses
        .map(
          (e) => `
      <div class="p-4 flex items-center justify-between gap-3">
        <div class="min-w-0">
          <p class="font-semibold text-slate-900 text-sm truncate">${esc(e.item)}</p>
          <p class="text-xs text-slate-500">${esc(e.category)} • ${esc(e.expenseDate)} • ${esc(e.branchCode)}</p>
        </div>
        <span class="font-bold text-amber-700 text-sm shrink-0">${fmtMoney(e.amountCents, cur)}</span>
      </div>`
        )
        .join("")
    : `<div class="p-6 text-center text-sm text-slate-400">No synced expenses or outgoings in this period.</div>`;

  document.getElementById("expensesBody").innerHTML = expenses.length
    ? expenses
        .map(
          (e) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3 font-medium text-slate-900">${esc(e.item)}</td>
        <td class="px-4 py-3"><span class="rounded-full bg-slate-100 text-slate-700 px-2.5 py-0.5 text-xs font-medium">${esc(e.category)}</span></td>
        <td class="px-4 py-3 font-semibold text-amber-700">${fmtMoney(e.amountCents, cur)}</td>
        <td class="px-4 py-3 text-slate-600">${esc(e.expenseDate)}</td>
        <td class="px-4 py-3 text-slate-600">${esc(e.branchCode)} - ${esc(e.branchName)}</td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="5" class="px-4 py-6 text-center text-slate-400">No synced expenses or outgoings in this period.</td></tr>`;

  const txns = data.transactions || [];
  document.getElementById("transactionsCards").innerHTML = txns.length
    ? txns
        .map((tx) => {
          const isVoid = tx.status === "VOIDED";
          const statusCls = isVoid ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700";
          return `
      <div class="p-4 space-y-1.5">
        <div class="flex items-start justify-between gap-2">
          <div>
            <p class="font-mono font-bold text-slate-900 text-xs">${esc(tx.receiptNumber)}</p>
            <p class="text-xs text-slate-500">${new Date(tx.soldAt).toLocaleString()} • ${esc(tx.branchCode)} • ${esc(tx.cashierName || "-")}</p>
          </div>
          <span class="rounded-full ${statusCls} px-2 py-0.5 text-[11px] font-semibold">${esc(tx.status)}</span>
        </div>
        <div class="flex items-center justify-between text-xs pt-1">
          <span class="text-slate-600">${esc(tx.paymentMethod)}</span>
          <span class="font-semibold text-slate-900">Total: ${fmtMoney(tx.totalCents, cur)} • <span class="text-emerald-700">Profit: ${fmtMoney(tx.profitCents, cur)}</span></span>
        </div>
      </div>`;
        })
        .join("")
    : `<div class="p-6 text-center text-sm text-slate-400">No synced sales transactions in this period.</div>`;

  document.getElementById("transactionsBody").innerHTML = txns.length
    ? txns
        .map((tx) => {
          const isVoid = tx.status === "VOIDED";
          const statusCls = isVoid ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700";
          return `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3 font-mono text-xs font-semibold text-slate-900">${esc(tx.receiptNumber)}</td>
        <td class="px-4 py-3 text-xs text-slate-600">${new Date(tx.soldAt).toLocaleString()}</td>
        <td class="px-4 py-3 text-xs">${esc(tx.branchCode)} - ${esc(tx.branchName)}</td>
        <td class="px-4 py-3 text-xs">${esc(tx.cashierName || "-")}</td>
        <td class="px-4 py-3 text-xs">${esc(tx.paymentMethod)}</td>
        <td class="px-4 py-3 font-semibold">${fmtMoney(tx.totalCents, cur)}</td>
        <td class="px-4 py-3 font-semibold ${tx.profitCents < 0 ? "text-rose-700" : "text-emerald-700"}">${fmtMoney(tx.profitCents, cur)}</td>
        <td class="px-4 py-3"><span class="rounded-full ${statusCls} px-2.5 py-0.5 text-xs font-semibold">${esc(tx.status)}</span></td>
      </tr>`;
        })
        .join("")
    : `<tr><td colspan="8" class="px-4 py-6 text-center text-slate-400">No synced sales transactions in this period.</td></tr>`;

  document.getElementById("productsCards").innerHTML = data.products.length
    ? data.products
        .map(
          (p) => `
      <div class="p-4 flex items-center justify-between gap-3">
        <div class="min-w-0 space-y-0.5">
          <div class="flex items-center gap-2">
            <p class="font-semibold text-slate-900 text-sm truncate">${esc(p.name)}</p>
            <span class="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-mono text-slate-600 shrink-0">${esc(p.baseUom)}</span>
          </div>
          <p class="text-xs font-mono text-slate-500">${esc(p.sku)}</p>
          <p class="text-xs text-slate-500 truncate">${esc(p.description || "-")}</p>
        </div>
        <p class="text-sm font-bold text-rose-700 shrink-0">${fmtMoney(p.sellPriceCents, cur)}</p>
      </div>`
        )
        .join("")
    : `<div class="p-6 text-center text-sm text-slate-400">No products synced yet.</div>`;

  document.getElementById("productsBody").innerHTML = data.products.length
    ? data.products
        .map(
          (p) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3 font-mono text-xs">${esc(p.sku)}</td>
        <td class="px-4 py-3 font-semibold">${esc(p.name)}</td>
        <td class="px-4 py-3 text-slate-600">${esc(p.description || "-")}</td>
        <td class="px-4 py-3">${esc(p.baseUom)}</td>
        <td class="px-4 py-3 font-semibold">${fmtMoney(p.sellPriceCents, cur)}</td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="5" class="px-4 py-6 text-center text-slate-400">No products synced yet.</td></tr>`;

  const branchesCardsEl = document.getElementById("branchesCards");
  if (branchesCardsEl) {
    branchesCardsEl.innerHTML = data.branches.length
      ? data.branches
          .map(
            (b) => `
      <div class="p-4 flex items-center justify-between gap-3">
        <div class="min-w-0">
          <p class="font-semibold text-slate-900 text-sm">${esc(b.code)} - ${esc(b.name)}</p>
          <p class="text-xs text-slate-500 truncate">${esc(b.address || "-")}</p>
        </div>
        <span class="rounded-lg ${b.isActive ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"} px-2.5 py-1 text-xs font-semibold shrink-0">${b.isActive ? "Active" : "Inactive"}</span>
      </div>`
          )
          .join("")
      : `<div class="p-6 text-center text-sm text-slate-400">No branches configured.</div>`;
  }

  const branchesBodyEl = document.getElementById("branchesBody");
  if (branchesBodyEl) {
    branchesBodyEl.innerHTML = data.branches.length
      ? data.branches
          .map(
            (b) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3 font-mono font-semibold">${esc(b.code)}</td>
        <td class="px-4 py-3 font-medium">${esc(b.name)}</td>
        <td class="px-4 py-3 text-slate-600">${esc(b.address || "-")}</td>
        <td class="px-4 py-3"><span class="rounded-full px-2.5 py-0.5 text-xs font-semibold ${b.isActive ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"}">${b.isActive ? "Active" : "Inactive"}</span></td>
      </tr>`
          )
          .join("")
      : `<tr><td colspan="4" class="px-4 py-6 text-center text-slate-400">No branches configured.</td></tr>`;
  }

  document.getElementById("terminalsCards").innerHTML = data.terminals.length
    ? data.terminals
        .map(
          (t) => `
      <div class="p-4 flex items-center justify-between gap-3">
        <div class="min-w-0">
          <p class="font-semibold text-slate-900 text-sm">${esc(t.deviceName)}</p>
          <p class="text-xs text-slate-500">${esc(t.branchCode)} - ${esc(t.branchName)}</p>
          <p class="text-xs text-slate-500 mt-1">Last Sync: ${t.lastSeenAt ? new Date(t.lastSeenAt).toLocaleString() : "Never synced"}</p>
        </div>
        <span class="rounded-lg bg-slate-100 px-2.5 py-1 font-mono text-xs font-bold text-slate-700 shrink-0">${esc(t.code)}</span>
      </div>`
        )
        .join("")
    : `<div class="p-6 text-center text-sm text-slate-400">No paired tablets yet.</div>`;

  document.getElementById("terminalsBody").innerHTML = data.terminals.length
    ? data.terminals
        .map(
          (t) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3">${esc(t.branchCode)} - ${esc(t.branchName)}</td>
        <td class="px-4 py-3 font-mono">${esc(t.code)}</td>
        <td class="px-4 py-3">${esc(t.deviceName)}</td>
        <td class="px-4 py-3 text-slate-600">${t.lastSeenAt ? new Date(t.lastSeenAt).toLocaleString() : "Never synced"}</td>
      </tr>`
        )
        .join("")
    : `<tr><td colspan="4" class="px-4 py-6 text-center text-slate-400">No paired tablets yet.</td></tr>`;
}

document.querySelectorAll(".op-tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".op-tab-btn").forEach((b) => {
      b.classList.remove("bg-rose-700", "text-white");
      b.classList.add("bg-white", "border", "border-slate-200", "text-slate-700");
    });
    btn.classList.add("bg-rose-700", "text-white");
    btn.classList.remove("bg-white", "border", "border-slate-200", "text-slate-700");

    document.querySelectorAll(".op-tab-panel").forEach((p) => p.classList.add("hidden"));
    document.getElementById(`op-tab-${btn.dataset.opTab}`).classList.remove("hidden");
  });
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
