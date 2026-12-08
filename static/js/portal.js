let cachedData = null;
let salesStatusFilter = "ALL";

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
              <div class="flex-1 min-w-[36px] h-full flex flex-col items-center justify-end gap-1" title="${esc(t.date)}: Sales ${fmtMoney(t.netSalesCents, cur)} | Net Profit ${fmtMoney(profCents, cur)} | Shrinkage ${fmtMoney(t.shrinkageLossCents || 0, cur)} | ${t.txCount || 0} txns (${t.voidCount || 0} void)">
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
          <p class="text-[11px] text-slate-500">Sales ${fmtMoney(b.netSalesCents || 0, cur)} • Shrinkage ${fmtMoney(b.shrinkageLossCents || 0, cur)} • ${b.txCount || 0} txns • <span class="${(b.voidCount || 0) > 0 ? "text-rose-700 font-semibold" : ""}">${b.voidCount || 0} void</span></p>
        </div>`;
    })
    .join("");
}

function renderExpenseTrendChart(expenseTrend, cur) {
  const el = document.getElementById("expenseTrendChart");
  if (!el) return;
  if (!expenseTrend || !expenseTrend.length) {
    el.innerHTML = `<div class="h-36 flex items-center justify-center text-sm text-slate-400 bg-slate-50 rounded-xl">No synced expenses in this period yet.</div>`;
    return;
  }
  const maxVal = Math.max(100, ...expenseTrend.map((e) => Math.max(e.incurredCents || 0, e.paidCents || 0)));
  el.innerHTML = `
    <div class="overflow-x-auto pb-1">
      <div class="flex items-end gap-2 sm:gap-3 h-40 min-w-[260px] pt-2 border-b border-slate-200">
        ${expenseTrend
          .map((e) => {
            const incPct = Math.max(3, Math.round(((e.incurredCents || 0) / maxVal) * 100));
            const paidPct = (e.paidCents || 0) > 0 ? Math.max(3, Math.round(((e.paidCents || 0) / maxVal) * 100)) : 2;
            return `
              <div class="flex-1 min-w-[36px] h-full flex flex-col items-center justify-end gap-1" title="${esc(e.date)}: Incurred ${fmtMoney(e.incurredCents || 0, cur)} | Paid ${fmtMoney(e.paidCents || 0, cur)}">
                <div class="w-full flex-1 flex items-end justify-center gap-1">
                  <div class="w-3 sm:w-4 rounded-t bg-amber-600 transition-all" style="height:${incPct}%"></div>
                  <div class="w-3 sm:w-4 rounded-t bg-emerald-600 transition-all" style="height:${paidPct}%"></div>
                </div>
                <span class="text-[10px] font-medium text-slate-500 whitespace-nowrap pb-1">${esc(e.label)}</span>
              </div>`;
          })
          .join("")}
      </div>
    </div>`;
}

function renderExpenseCategoryChart(categories, cur) {
  const el = document.getElementById("expenseCategoryChart");
  if (!el) return;
  if (!categories || !categories.length) {
    el.innerHTML = `<div class="py-8 text-center text-sm text-slate-400">No expense categories synced in this period yet.</div>`;
    return;
  }
  const topVal = Math.max(100, ...categories.map((c) => Math.max(c.incurredCents || 0, c.paidCents || 0)));
  el.innerHTML = categories
    .slice(0, 6)
    .map((c) => {
      const incPct = Math.max(4, Math.min(100, Math.round(((c.incurredCents || 0) / topVal) * 100)));
      const paidRatio = (c.incurredCents || 0) > 0 ? Math.min(100, Math.round(((c.paidCents || 0) / c.incurredCents) * 100)) : 0;
      return `
        <div class="space-y-1">
          <div class="flex items-center justify-between text-xs sm:text-sm">
            <span class="font-semibold text-slate-800">${esc(c.category)}</span>
            <span class="font-bold text-amber-800">${fmtMoney(c.incurredCents || 0, cur)} <span class="text-emerald-700 font-semibold">(Paid: ${fmtMoney(c.paidCents || 0, cur)})</span></span>
          </div>
          <div class="w-full h-2.5 bg-slate-100 rounded-full overflow-hidden flex">
            <div class="h-full bg-amber-500 rounded-full relative overflow-hidden" style="width:${incPct}%">
              <div class="h-full bg-emerald-600" style="width:${paidRatio}%"></div>
            </div>
          </div>
        </div>`;
    })
    .join("");
}

function renderSalesTransactions(txns, cur, voidCount) {
  const salesTabSummaryEl = document.getElementById("salesTabSummary");
  const completedTxns = txns.filter((t) => String(t.status || "").toUpperCase() !== "VOIDED");
  const voidedTxnsList = txns.filter((t) => String(t.status || "").toUpperCase() === "VOIDED");
  const completedSum = completedTxns.reduce((acc, t) => acc + Number(t.totalCents || 0), 0);
  const voidedSum = voidedTxnsList.reduce((acc, t) => acc + Number(t.totalCents || 0), 0);
  const displayVoidCount = Math.max(Number(voidCount || 0), voidedTxnsList.length);

  if (salesTabSummaryEl) {
    const filterBtn = (code, label) => {
      const active = salesStatusFilter === code;
      const cls = active
        ? "bg-slate-900 text-white border-slate-900"
        : "bg-white text-slate-600 border-slate-200 hover:bg-slate-100";
      return `<button type="button" data-sales-status="${code}" class="sales-status-btn rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${cls}">${label}</button>`;
    };
    salesTabSummaryEl.innerHTML = `
      <div class="flex flex-wrap items-center justify-between gap-3 w-full">
        <div class="flex flex-wrap items-center gap-3">
          <span class="font-semibold text-slate-700">Completed: <span class="text-emerald-700">${completedTxns.length} (${fmtMoney(completedSum, cur)})</span></span>
          <span class="text-slate-300">|</span>
          <span class="font-semibold text-slate-700">Voided: <span class="${displayVoidCount > 0 ? "text-rose-700" : "text-slate-500"}">${displayVoidCount} (${fmtMoney(voidedSum, cur)})</span></span>
        </div>
        <div class="flex items-center gap-1.5">
          ${filterBtn("ALL", `All (${txns.length})`)}
          ${filterBtn("COMPLETED", `Completed (${completedTxns.length})`)}
          ${filterBtn("VOIDED", `Voided (${voidedTxnsList.length})`)}
        </div>
      </div>
    `;
    salesTabSummaryEl.querySelectorAll(".sales-status-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        salesStatusFilter = btn.dataset.salesStatus || "ALL";
        renderSalesTransactions(txns, cur, voidCount);
      });
    });
  }

  const filteredTxns =
    salesStatusFilter === "COMPLETED"
      ? completedTxns
      : salesStatusFilter === "VOIDED"
      ? voidedTxnsList
      : txns;
  const emptyText =
    salesStatusFilter === "VOIDED"
      ? "No voided sales receipts in this period."
      : "No synced sales transactions in this period.";

  document.getElementById("transactionsCards").innerHTML = filteredTxns.length
    ? filteredTxns
        .map((tx) => {
          const isVoid = String(tx.status || "").toUpperCase() === "VOIDED";
          const statusCls = isVoid ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700";
          const displayProfit = isVoid ? 0 : Number(tx.profitCents || 0);
          return `
      <div class="p-4 space-y-1.5 ${isVoid ? "bg-rose-50/25" : ""}">
        <div class="flex items-start justify-between gap-2">
          <div>
            <p class="font-mono font-bold text-slate-900 text-xs">${esc(tx.receiptNumber)}</p>
            <p class="text-xs text-slate-500">${new Date(tx.soldAt).toLocaleString()} • ${esc(tx.branchCode)} • ${esc(tx.cashierName || "-")}</p>
          </div>
          <span class="rounded-full ${statusCls} px-2 py-0.5 text-[11px] font-semibold">${esc(tx.status)}</span>
        </div>
        <div class="flex items-center justify-between text-xs pt-1">
          <span class="text-slate-600">${esc(tx.paymentMethod)}</span>
          <span class="font-semibold text-slate-900">
            Total: <span class="${isVoid ? "line-through text-rose-700" : ""}">${fmtMoney(tx.totalCents, cur)}</span> •
            <span class="${isVoid ? "text-rose-700" : "text-emerald-700"}">${isVoid ? "Voided ($0.00)" : `Profit: ${fmtMoney(displayProfit, cur)}`}</span>
          </span>
        </div>
      </div>`;
        })
        .join("")
    : `<div class="p-6 text-center text-sm text-slate-400">${emptyText}</div>`;

  document.getElementById("transactionsBody").innerHTML = filteredTxns.length
    ? filteredTxns
        .map((tx) => {
          const isVoid = String(tx.status || "").toUpperCase() === "VOIDED";
          const statusCls = isVoid ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700";
          const displayProfit = isVoid ? 0 : Number(tx.profitCents || 0);
          return `
      <tr class="hover:bg-slate-50 ${isVoid ? "bg-rose-50/20" : ""}">
        <td class="px-4 py-3 font-mono text-xs font-semibold text-slate-900">${esc(tx.receiptNumber)}</td>
        <td class="px-4 py-3 text-xs text-slate-600">${new Date(tx.soldAt).toLocaleString()}</td>
        <td class="px-4 py-3 text-xs">${esc(tx.branchCode)} - ${esc(tx.branchName)}</td>
        <td class="px-4 py-3 text-xs">${esc(tx.cashierName || "-")}</td>
        <td class="px-4 py-3 text-xs">${esc(tx.paymentMethod)}</td>
        <td class="px-4 py-3 font-semibold ${isVoid ? "line-through text-rose-700" : ""}">${fmtMoney(tx.totalCents, cur)}</td>
        <td class="px-4 py-3 font-semibold ${isVoid || displayProfit < 0 ? "text-rose-700" : "text-emerald-700"}">${isVoid ? "Voided" : fmtMoney(displayProfit, cur)}</td>
        <td class="px-4 py-3"><span class="rounded-full ${statusCls} px-2.5 py-0.5 text-xs font-semibold">${esc(tx.status)}</span></td>
      </tr>`;
        })
        .join("")
    : `<tr><td colspan="8" class="px-4 py-6 text-center text-slate-400">${emptyText}</td></tr>`;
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

  const incExp = Number(kpis.totalExpensesCents || 0);
  const paidExp = Number(kpis.totalExpensesPaidCents || 0);
  const unpaidExp = Number(kpis.totalExpensesUnpaidCents ?? Math.max(0, incExp - paidExp));
  const kpiExpEl = document.getElementById("kpiExpensesIncurred");
  if (kpiExpEl) kpiExpEl.textContent = fmtMoney(incExp, cur);
  const kpiExpSubEl = document.getElementById("kpiExpensesSub");
  if (kpiExpSubEl) kpiExpSubEl.textContent = `Paid: ${fmtMoney(paidExp, cur)} • Unpaid: ${fmtMoney(unpaidExp, cur)}`;

  const voidCount = Number(kpis.voidCount || 0);
  const voidSalesCents = Number(kpis.voidedSalesCents || 0);
  const kpiVoidEl = document.getElementById("kpiVoidedCount");
  if (kpiVoidEl) kpiVoidEl.textContent = String(voidCount);
  const kpiVoidSubEl = document.getElementById("kpiVoidedSub");
  if (kpiVoidSubEl) {
    kpiVoidSubEl.textContent = voidCount > 0 ? `${fmtMoney(voidSalesCents, cur)} voided` : "No voided receipts";
  }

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
  renderExpenseTrendChart(analytics.expenseTrend || [], cur);
  renderExpenseCategoryChart(analytics.expenseCategoryBreakdown || [], cur);

  const alerts = data.alerts || [];
  const alertsSummary = data.alertsSummary || { total: alerts.length, critical: 0, expiry: 0, lowStock: 0 };
  const bannerEl = document.getElementById("portalAlertBanner");
  const tabBadgeEl = document.getElementById("alertsTabBadge");
  if (alertsSummary.total > 0) {
    bannerEl?.classList.remove("hidden");
    document.getElementById("portalAlertPill").textContent = `${alertsSummary.total} ALERT${alertsSummary.total === 1 ? "" : "S"}`;
    document.getElementById("portalAlertText").textContent =
      `${alertsSummary.expiry} expiry alert(s) and ${alertsSummary.lowStock} low/out-of-stock cut(s) need attention (${alertsSummary.critical} critical).`;
    if (tabBadgeEl) {
      tabBadgeEl.textContent = String(alertsSummary.total);
      tabBadgeEl.classList.remove("hidden");
    }
  } else {
    bannerEl?.classList.add("hidden");
    tabBadgeEl?.classList.add("hidden");
  }

  const alertsCardsEl = document.getElementById("alertsCards");
  if (alertsCardsEl) {
    alertsCardsEl.innerHTML = alerts.length
      ? alerts
          .map((a) => {
            const cls =
              a.severity === "CRITICAL"
                ? "bg-rose-100 text-rose-800"
                : a.severity === "WARNING"
                ? "bg-amber-100 text-amber-800"
                : "bg-blue-100 text-blue-800";
            return `
      <div class="p-4 space-y-1.5">
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0">
            <p class="font-semibold text-slate-900 text-sm truncate">${esc(a.title)}</p>
            <p class="text-xs text-slate-500">${esc(a.branchCode)} - ${esc(a.branchName)} • ${esc(a.kind === "EXPIRY" ? "Batch Expiry" : "Stock Level")}</p>
          </div>
          <span class="rounded-full ${cls} px-2 py-0.5 text-[11px] font-bold shrink-0">${esc(a.badgeText)}</span>
        </div>
        <p class="text-xs text-slate-700">Qty: <span class="font-mono font-semibold">${fmtQty(a.qtyMilli, a.baseUom)}</span> • ${esc(a.detail)}</p>
      </div>`;
          })
          .join("")
      : `<div class="p-6 text-center text-sm text-emerald-700 font-medium">All synced cuts and batch expiry dates are healthy.</div>`;
  }

  const alertsBodyEl = document.getElementById("alertsBody");
  if (alertsBodyEl) {
    alertsBodyEl.innerHTML = alerts.length
      ? alerts
          .map((a) => {
            const cls =
              a.severity === "CRITICAL"
                ? "bg-rose-100 text-rose-800"
                : a.severity === "WARNING"
                ? "bg-amber-100 text-amber-800"
                : "bg-blue-100 text-blue-800";
            return `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3"><span class="rounded-full ${cls} px-2.5 py-0.5 text-xs font-bold">${esc(a.badgeText)}</span></td>
        <td class="px-4 py-3 text-xs font-semibold text-slate-700">${esc(a.kind === "EXPIRY" ? "Expiry" : "Stock")}</td>
        <td class="px-4 py-3 font-semibold text-slate-900">${esc(a.title)}</td>
        <td class="px-4 py-3 text-slate-600">${esc(a.branchCode)} - ${esc(a.branchName)}</td>
        <td class="px-4 py-3 font-mono">${fmtQty(a.qtyMilli, a.baseUom)}</td>
        <td class="px-4 py-3 text-xs text-slate-600">${esc(a.detail)}</td>
      </tr>`;
          })
          .join("")
      : `<tr><td colspan="6" class="px-4 py-6 text-center text-emerald-700 font-medium">All synced cuts and batch expiry dates are healthy.</td></tr>`;
  }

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
        .map((e) => {
          const paidVal = Number(e.paidCents ?? e.amountCents ?? 0);
          const status = String(e.status || "PAID").toUpperCase();
          const isReversed = status === "REVERSED" || status === "VOIDED";
          const stCls =
            status === "PAID"
              ? "bg-emerald-50 text-emerald-700"
              : status === "PARTIAL"
              ? "bg-amber-100 text-amber-800"
              : isReversed
              ? "bg-slate-100 text-slate-500"
              : "bg-rose-50 text-rose-700";
          return `
      <div class="p-4 flex items-center justify-between gap-3 ${isReversed ? "opacity-65" : ""}">
        <div class="min-w-0">
          <div class="flex items-center gap-2">
            <p class="font-semibold text-slate-900 text-sm truncate">${esc(e.item)}</p>
            <span class="rounded-full ${stCls} px-2 py-0.5 text-[10px] font-bold shrink-0">${esc(status)}</span>
          </div>
          <p class="text-xs text-slate-500">${esc(e.category)} • ${esc(e.expenseDate)} • ${esc(e.branchCode)}</p>
        </div>
        <div class="text-right shrink-0">
          <p class="font-bold text-amber-800 text-sm ${isReversed ? "line-through text-slate-400" : ""}">${fmtMoney(e.amountCents, cur)}</p>
          <p class="text-[11px] font-semibold text-emerald-700">${isReversed ? "Reversed" : `Paid: ${fmtMoney(paidVal, cur)}`}</p>
        </div>
      </div>`;
        })
        .join("")
    : `<div class="p-6 text-center text-sm text-slate-400">No synced expenses or outgoings in this period.</div>`;

  document.getElementById("expensesBody").innerHTML = expenses.length
    ? expenses
        .map((e) => {
          const paidVal = Number(e.paidCents ?? e.amountCents ?? 0);
          const status = String(e.status || "PAID").toUpperCase();
          const isReversed = status === "REVERSED" || status === "VOIDED";
          const stCls =
            status === "PAID"
              ? "bg-emerald-50 text-emerald-700"
              : status === "PARTIAL"
              ? "bg-amber-100 text-amber-800"
              : isReversed
              ? "bg-slate-100 text-slate-500"
              : "bg-rose-50 text-rose-700";
          return `
      <tr class="hover:bg-slate-50 ${isReversed ? "opacity-65" : ""}">
        <td class="px-4 py-3 font-medium text-slate-900">${esc(e.item)}</td>
        <td class="px-4 py-3"><span class="rounded-full bg-slate-100 text-slate-700 px-2.5 py-0.5 text-xs font-medium">${esc(e.category)}</span></td>
        <td class="px-4 py-3 font-semibold ${isReversed ? "line-through text-slate-400" : "text-amber-800"}">${fmtMoney(e.amountCents, cur)}</td>
        <td class="px-4 py-3 font-semibold ${isReversed ? "text-slate-400" : "text-emerald-700"}">${isReversed ? "Reversed" : fmtMoney(paidVal, cur)}</td>
        <td class="px-4 py-3"><span class="rounded-full ${stCls} px-2.5 py-0.5 text-xs font-bold">${esc(status)}</span></td>
        <td class="px-4 py-3 text-slate-600">${esc(e.expenseDate)}</td>
        <td class="px-4 py-3 text-slate-600">${esc(e.branchCode)} - ${esc(e.branchName)}</td>
      </tr>`;
        })
        .join("")
    : `<tr><td colspan="7" class="px-4 py-6 text-center text-slate-400">No synced expenses or outgoings in this period.</td></tr>`;

  renderSalesTransactions(data.transactions || [], cur, voidCount);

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

  const backups = data.cloudBackups || [];
  const cbCards = document.getElementById("cloudBackupsCards");
  if (cbCards) {
    cbCards.innerHTML = backups.length
      ? backups
          .map(
            (b) => `
      <div class="p-4 flex items-center justify-between gap-3">
        <div class="min-w-0">
          <p class="font-semibold text-slate-900 text-sm truncate">${esc(b.fileName)}</p>
          <p class="text-xs text-slate-500">${esc(b.branchCode)}-${esc(b.terminalCode)} • ${Math.max(1, Math.round((b.sizeBytes || 0) / 1024))} KB • v${b.schemaVersion}</p>
          <p class="text-[11px] text-slate-400">${b.uploadedAt ? new Date(b.uploadedAt).toLocaleString() : ""}</p>
        </div>
        <a href="${esc(b.downloadUrl)}" class="rounded-lg bg-slate-900 hover:bg-slate-800 text-white px-3 py-1.5 text-xs font-semibold shrink-0">Download</a>
      </div>`
          )
          .join("")
      : `<div class="p-6 text-center text-sm text-slate-400">No cloud database backups uploaded yet.</div>`;
  }

  const cbBody = document.getElementById("cloudBackupsBody");
  if (cbBody) {
    cbBody.innerHTML = backups.length
      ? backups
          .map(
            (b) => `
      <tr class="hover:bg-slate-50">
        <td class="px-4 py-3">${esc(b.branchCode)} - ${esc(b.terminalCode)} (${esc(b.deviceName)})</td>
        <td class="px-4 py-3 font-mono text-xs">${esc(b.fileName)}</td>
        <td class="px-4 py-3"><span class="rounded-full bg-emerald-50 text-emerald-700 px-2.5 py-0.5 text-xs font-semibold">${esc(b.triggerType)}</span></td>
        <td class="px-4 py-3 text-slate-700">${Math.max(1, Math.round((b.sizeBytes || 0) / 1024))} KB (v${b.schemaVersion})</td>
        <td class="px-4 py-3 text-slate-600">${b.uploadedAt ? new Date(b.uploadedAt).toLocaleString() : ""}</td>
        <td class="px-4 py-3 text-right">
          <a href="${esc(b.downloadUrl)}" class="inline-flex items-center rounded-lg bg-slate-900 hover:bg-slate-800 text-white px-3 py-1.5 text-xs font-semibold">Download ZIP</a>
        </td>
      </tr>`
          )
          .join("")
      : `<tr><td colspan="6" class="px-4 py-6 text-center text-slate-400">No cloud database backups uploaded yet.</td></tr>`;
  }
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
document.getElementById("viewAlertsJumpBtn")?.addEventListener("click", () => {
  document.querySelector('.op-tab-btn[data-op-tab="alerts"]')?.click();
  document.getElementById("op-tab-alerts")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
});

loadOverview(true).catch((err) => {
  Swal.fire({ icon: "error", title: "Load Error", text: err.message });
});
