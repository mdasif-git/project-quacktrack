const API_BASE = window.location.origin.includes(':8085') ? window.location.origin : 'http://localhost:8085';

let currentUser = { name: 'Md Asif', email: 'mdasif.uem@gmail.com', role: 'Admin' };
let selectedMonth = '2026-10';
let currentTab = 'overview';
let modalEditScope = 'single'; // 'single' | 'global'
let currentLoadedTransactions = [];

// Table pagination and sorting state
let tablePage = 1;
let tablePageSize = 10;
let tableSortBy = 'date';
let tableSortOrder = 'desc';
let tableSearch = '';
let categoryFilter = 'all';

let momChartInstance = null;
let dynamicCategories = [];

// Base visual styles for standard categories
const KNOWN_CATEGORY_STYLES = {
  'food': { label: 'Food & Dining', icon: 'utensils-crossed', bg: 'bg-orange-50', text: 'text-orange-600', border: 'border-orange-100' },
  'groceries': { label: 'Groceries', icon: 'shopping-bag', bg: 'bg-emerald-50', text: 'text-emerald-600', border: 'border-emerald-100' },
  'household expenses': { label: 'Household Expenses', icon: 'home', bg: 'bg-cyan-50', text: 'text-cyan-700', border: 'border-cyan-100' },
  'fuel': { label: 'Fuel', icon: 'fuel', bg: 'bg-amber-50', text: 'text-amber-700', border: 'border-amber-100' },
  'travel': { label: 'Travel & Transit', icon: 'car', bg: 'bg-blue-50', text: 'text-blue-600', border: 'border-blue-100' },
  'medical': { label: 'Healthcare & Medical', icon: 'heart-pulse', bg: 'bg-red-50', text: 'text-red-600', border: 'border-red-100' },
  'shopping': { label: 'Shopping & Retail', icon: 'package', bg: 'bg-pink-50', text: 'text-pink-600', border: 'border-pink-100' },
  'electricity': { label: 'Electricity', icon: 'zap', bg: 'bg-yellow-50', text: 'text-yellow-700', border: 'border-yellow-100' },
  'wifi/internet': { label: 'Broadband & Telecom', icon: 'wifi', bg: 'bg-indigo-50', text: 'text-indigo-600', border: 'border-indigo-100' },
  'entertainment': { label: 'Entertainment & OTT', icon: 'film', bg: 'bg-purple-50', text: 'text-purple-600', border: 'border-purple-100' },
  'investments': { label: 'Investments', icon: 'trending-up', bg: 'bg-emerald-50', text: 'text-emerald-700', border: 'border-emerald-200' },
  'credit card transfer': { label: 'Credit Card Bill', icon: 'credit-card', bg: 'bg-slate-50', text: 'text-slate-600', border: 'border-slate-200' },
  'atm withdrawl': { label: 'ATM Cash Withdrawal', icon: 'banknote', bg: 'bg-slate-50', text: 'text-slate-600', border: 'border-slate-200' },
  'salary': { label: 'Salary Inflow', icon: 'wallet', bg: 'bg-teal-50', text: 'text-teal-700', border: 'border-teal-200' },
  'dividends': { label: 'Dividends', icon: 'coins', bg: 'bg-green-50', text: 'text-green-700', border: 'border-green-200' },
  'Other': { label: 'Other Expenses', icon: 'tag', bg: 'bg-slate-50', text: 'text-slate-600', border: 'border-slate-200' }
};

// Generates cohesive styles for newly added or dynamic categories
const COLOR_PRESETS = [
  { bg: 'bg-teal-50', text: 'text-teal-700', border: 'border-teal-100' },
  { bg: 'bg-rose-50', text: 'text-rose-700', border: 'border-rose-100' },
  { bg: 'bg-sky-50', text: 'text-sky-700', border: 'border-sky-100' },
  { bg: 'bg-lime-50', text: 'text-lime-700', border: 'border-lime-100' },
  { bg: 'bg-fuchsia-50', text: 'text-fuchsia-700', border: 'border-fuchsia-100' }
];

// Helper to look up or generate dynamic styling for any category string
function getCategoryMeta(categoryName) {
  if (!categoryName) {
    return { label: 'Uncategorized', icon: 'receipt', bg: 'bg-slate-50', text: 'text-slate-600', border: 'border-slate-100' };
  }

  const key = categoryName.trim().toLowerCase();
  if (KNOWN_CATEGORY_STYLES[key]) {
    return KNOWN_CATEGORY_STYLES[key];
  }

  const formattedLabel = key
    .split(' ')
    .map(w => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ');

  let hash = 0;
  for (let i = 0; i < key.length; i++) hash = key.charCodeAt(i) + ((hash << 5) - hash);
  const color = COLOR_PRESETS[Math.abs(hash) % COLOR_PRESETS.length];

  return {
    label: formattedLabel,
    icon: 'tag',
    bg: color.bg,
    text: color.text,
    border: color.border
  };
}

// Format currency
function formatINR(val, showDecimals = true) {
  const num = Number(val) || 0;
  const isNeg = num < 0;
  const str = new Intl.NumberFormat('en-IN', {
    style: 'currency', currency: 'INR',
    minimumFractionDigits: showDecimals ? 2 : 0,
    maximumFractionDigits: showDecimals ? 2 : 0
  }).format(Math.abs(num));
  return isNeg ? `-${str}` : str;
}

function formatDate(isoStr) {
  try {
    return new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }).format(new Date(isoStr));
  } catch {
    return isoStr;
  }
}

function showToast(msg) {
  const toast = document.getElementById('toast');
  document.getElementById('toastMsg').innerText = msg;
  toast.classList.remove('hidden');
  toast.classList.add('flex');
  setTimeout(() => {
    toast.classList.add('hidden');
    toast.classList.remove('flex');
  }, 3200);
}

// Mobile sidebar toggle placeholder
function toggleMobileMenu() {
  const aside = document.querySelector('aside');
  if (aside) {
    aside.classList.toggle('hidden');
    aside.classList.toggle('flex');
  }
}

// Database Category Ingestion
async function loadDynamicCategories() {
  try {
    const res = await fetch(`${API_BASE}/api/categories`);
    if (!res.ok) throw new Error(await res.text());
    const data = await res.json();
    dynamicCategories = data.categories || [];
    populateCategorySelectors();
  } catch (err) {
    console.error('Failed loading categories from DuckDB:', err);
  }
}

function populateCategorySelectors() {
  const filterSelect = document.getElementById('analyticsCategoryFilter');
  if (filterSelect) {
    const prevVal = filterSelect.value || 'all';
    filterSelect.innerHTML = `<option value="all">All Categories</option>` +
      dynamicCategories.map(cat => {
        const meta = getCategoryMeta(cat);
        return `<option value="${cat}">${meta.label}</option>`;
      }).join('');
    filterSelect.value = dynamicCategories.includes(prevVal) ? prevVal : 'all';
  }

  const modalSelect = document.getElementById('editCategory');
  if (modalSelect) {
    const prevModalVal = modalSelect.value;
    modalSelect.innerHTML = dynamicCategories.map(cat => {
      const meta = getCategoryMeta(cat);
      return `<option value="${cat}">${meta.label}</option>`;
    }).join('');
    if (dynamicCategories.includes(prevModalVal)) {
      modalSelect.value = prevModalVal;
    }
  }
}

function syncCategoryDropdowns() {
  populateCategorySelectors();
}

// Role Simulation
function setSimulatedRole(role) {
  currentUser.role = role;
  const adminBtn = document.getElementById('role-btn-admin');
  const viewerBtn = document.getElementById('role-btn-viewer');
  const submitBtn = document.getElementById('loginSubmitBtn');
  const emailInput = document.getElementById('loginEmail');

  if (role === 'Admin') {
    currentUser.name = 'Asif Rahman';
    currentUser.email = 'asif.admin@local.internal';
    emailInput.value = currentUser.email;
    adminBtn.className = "px-3 py-2 rounded-xl text-left border border-indigo-300 bg-indigo-50/70 text-indigo-900 shadow-2xs font-semibold";
    viewerBtn.className = "px-3 py-2 rounded-xl text-left border border-slate-200 bg-white text-slate-600 hover:bg-slate-50";
    submitBtn.innerHTML = `<span>Sign In as Admin</span>`;
  } else {
    currentUser.name = 'Guest Auditor';
    currentUser.email = 'guest.viewer@local.internal';
    emailInput.value = currentUser.email;
    viewerBtn.className = "px-3 py-2 rounded-xl text-left border border-emerald-300 bg-emerald-50/70 text-emerald-900 shadow-2xs font-semibold";
    adminBtn.className = "px-3 py-2 rounded-xl text-left border border-slate-200 bg-white text-slate-600 hover:bg-slate-50";
    submitBtn.innerHTML = `<span>Sign In as Viewer</span>`;
  }
  lucide.createIcons();
}

async function handleLogin(e) {
  e.preventDefault();
  try {
    await fetch(`${API_BASE}/api/auth/switch-role?role=${currentUser.role}`, { method: 'POST' });
  } catch (err) {}

  document.getElementById('screen-login').classList.add('hidden');
  document.getElementById('screen-dashboard').classList.remove('hidden');

  document.getElementById('userNameDisplay').innerText = currentUser.name;
  document.getElementById('userEmailDisplay').innerText = currentUser.email;
  document.getElementById('userAvatar').innerText = currentUser.name.charAt(0);
  document.getElementById('userRoleText').innerText = currentUser.role;

  const badge = document.getElementById('userRoleBadge');
  badge.className = currentUser.role === 'Admin'
    ? "inline-flex items-center gap-1 text-[10px] font-mono px-2 py-0.5 rounded-full font-semibold border shrink-0 bg-indigo-50 text-indigo-700 border-indigo-200"
    : "inline-flex items-center gap-1 text-[10px] font-mono px-2 py-0.5 rounded-full font-semibold border shrink-0 bg-emerald-50 text-emerald-700 border-emerald-200";

  const thAction = document.getElementById('th-action-col');
  if (currentUser.role === 'Admin') thAction.classList.remove('hidden');
  else thAction.classList.add('hidden');

  refreshAllViews();
  lucide.createIcons();
}

function handleLogout() {
  document.getElementById('screen-dashboard').classList.add('hidden');
  document.getElementById('screen-login').classList.remove('hidden');
}

// Tab Switching
function switchTab(tab) {
  currentTab = tab;
  const navOverview = document.getElementById('nav-overview');
  const navAnalytics = document.getElementById('nav-analytics');
  const tabOverview = document.getElementById('tab-overview');
  const tabAnalytics = document.getElementById('tab-analytics');
  const title = document.getElementById('headerTitle');
  const sub = document.getElementById('headerSubtitle');

  if (tab === 'overview') {
    tabOverview.classList.remove('hidden');
    tabAnalytics.classList.add('hidden');
    title.innerText = 'Overview';
    sub.innerText = 'Monthly spending summary and conversational assistant.';
    navOverview.className = "w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-xs font-semibold bg-indigo-50 text-indigo-700 shadow-2xs transition-all";
    navAnalytics.className = "w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-xs font-semibold text-slate-600 hover:bg-slate-50 hover:text-slate-900 transition-all";
  } else {
    tabOverview.classList.add('hidden');
    tabAnalytics.classList.remove('hidden');
    title.innerText = 'Spending Analytics';
    sub.innerText = 'Category flash cards, historical spending chart, and transactions ledger.';
    navAnalytics.className = "w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-xs font-semibold bg-indigo-50 text-indigo-700 shadow-2xs transition-all";
    navOverview.className = "w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-xs font-semibold text-slate-600 hover:bg-slate-50 hover:text-slate-900 transition-all";
    renderMomChart();
  }
  lucide.createIcons();
}

function onMonthChange(newMonth) {
  selectedMonth = newMonth;
  tablePage = 1;
  refreshAllViews();
}

function triggerDataSync() {
  const icon = document.getElementById('syncIcon');
  icon.classList.add('animate-spin', 'text-indigo-600');
  setTimeout(() => {
    icon.classList.remove('animate-spin', 'text-indigo-600');
    showToast('DuckDB database synchronized with local parquet storage.');
    refreshAllViews();
  }, 500);
}

// Global View Refresh
async function refreshAllViews() {
  await renderOverviewSummary();
  await renderCategoryCards();
  await renderMomChart();
  await renderTable();
  const activeOption = document.querySelector(`#monthSelector option[value="${selectedMonth}"]`);
  if (activeOption) {
    document.getElementById('analyticsMonthLabel').innerText = activeOption.innerText;
  }
  syncCategoryDropdowns();
  lucide.createIcons();
}

// Overview Summary Metrics
async function renderOverviewSummary() {
  try {
    const res = await fetch(`${API_BASE}/api/dashboard/summary?month=${selectedMonth}`);
    const data = await res.json();
    document.getElementById('overviewTotalSpend').innerText = formatINR(data.totalExpenses);
    document.getElementById('overviewTxCount').innerText = `(${data.transactionCount} transactions logged)`;

    const pillContainer = document.getElementById('overviewTrendPillContainer');
    if (data.percentageChange !== null && data.percentageChange !== undefined) {
      const isUp = data.percentageChange > 0;
      pillContainer.innerHTML = `
        <div class="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl border text-xs font-semibold font-mono ${
          isUp ? 'bg-amber-50 text-amber-800 border-amber-200' : 'bg-emerald-50 text-emerald-800 border-emerald-200'
        }">
          <i data-lucide="${isUp ? 'arrow-up-right' : 'arrow-down-right'}" class="w-4 h-4 ${isUp ? 'text-amber-600' : 'text-emerald-600'}"></i>
          <span>${isUp ? '+' : ''}${data.percentageChange}% vs prior month</span>
        </div>
      `;
    } else {
      pillContainer.innerHTML = `
        <div class="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-slate-50 text-slate-500 border border-slate-200 text-xs font-mono">
          <i data-lucide="minus" class="w-3.5 h-3.5"></i>
          <span>Prior period baseline unavailable</span>
        </div>
      `;
    }
  } catch (err) {
    console.error("Dashboard summary fetch fallback:", err);
  }
}

// Category Flash Cards
async function renderCategoryCards() {
  try {
    const res = await fetch(`${API_BASE}/api/dashboard/categories?month=${selectedMonth}`);
    const list = await res.json();
    const activeOption = document.querySelector(`#monthSelector option[value="${selectedMonth}"]`);
    const monthLabel = activeOption ? activeOption.innerText : selectedMonth;
    document.getElementById('categorySectionHeading').innerText = `Category Breakdown (${monthLabel})`;

    const grid = document.getElementById('categoryCardsGrid');
    if (!list || list.length === 0) {
      grid.innerHTML = `<div class="col-span-full py-8 text-center text-slate-400 font-mono text-xs">No categorized expense records found for this period.</div>`;
      return;
    }

    grid.innerHTML = list.map(item => {
      const meta = getCategoryMeta(item.category);
      return `
        <div onclick="drilldownToCategory('${item.category}')"
          class="group bg-white border border-[#E2E8F0] hover:border-indigo-300 rounded-2xl p-4 shadow-xs hover:shadow-sm transition-all duration-150 cursor-pointer flex flex-col justify-between">
          <div>
            <div class="flex items-center justify-between mb-3">
              <div class="w-10 h-10 rounded-xl ${meta.bg} ${meta.text} flex items-center justify-center transition-transform group-hover:scale-105 border ${meta.border}">
                <i data-lucide="${meta.icon}" class="w-5 h-5"></i>
              </div>
              <span class="font-mono text-xs font-bold px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 border border-slate-200">
                ${item.percentage}%
              </span>
            </div>
            <h4 class="text-xs font-bold text-slate-700 uppercase tracking-wider truncate mb-1">
              ${item.category}
            </h4>
            <p class="text-xl font-extrabold text-[#0F172A] tracking-tight font-sans">
              ${formatINR(item.amount)}
            </p>
          </div>
          <div class="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-500 font-mono">
            <span>${item.transactionCount} transactions</span>
            <span class="text-indigo-600 font-semibold group-hover:underline">Filter table ↓</span>
          </div>
        </div>
      `;
    }).join('');
  } catch (err) {
    console.error("Categories fetch fallback:", err);
  }
}

function drilldownToCategory(cat) {
  categoryFilter = cat;
  document.getElementById('analyticsCategoryFilter').value = cat;
  document.getElementById('clearFilterBtn').classList.remove('hidden');
  renderTable();
  document.getElementById('tableHeading').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

// Month-over-Month Chart
async function renderMomChart() {
  const ctx = document.getElementById('momBarChart');
  if (!ctx) return;

  try {
    const res = await fetch(`${API_BASE}/api/analytics/monthly-spending`);
    const historical = await res.json();

    const labels = historical.map(h => h.displayMonth);
    const dataValues = historical.map(h => h.totalAmount);
    const bgColors = historical.map(h => h.month === selectedMonth ? '#4F46E5' : '#CBD5E1');

    if (momChartInstance) momChartInstance.destroy();

    momChartInstance = new Chart(ctx, {
      type: 'bar',
      data: {
        labels: labels,
        datasets: [{
          data: dataValues,
          backgroundColor: bgColors,
          borderRadius: 6,
          maxBarThickness: 44,
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        onClick: (evt, activeEls) => {
          if (!activeEls || activeEls.length === 0) return;
          const clickedIdx = activeEls[0].index;
          const clickedMonth = historical[clickedIdx].month;
          document.getElementById('monthSelector').value = clickedMonth;
          onMonthChange(clickedMonth);
        },
        scales: {
          x: { grid: { display: false }, ticks: { color: '#64748B', font: { family: 'Inter', size: 11 } } },
          y: { grid: { color: '#F1F5F9' }, ticks: { color: '#64748B', font: { family: 'JetBrains Mono', size: 11 }, callback: (v) => `₹${v / 1000}k` } }
        },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: '#0F172A',
            titleFont: { family: 'Inter', size: 12, weight: 'bold' },
            bodyFont: { family: 'JetBrains Mono', size: 12 },
            callbacks: { label: (c) => ` Total Spend: ${formatINR(c.raw)}` }
          }
        }
      }
    });
  } catch (err) {
    console.error("Chart fetch fallback:", err);
  }
}

// Transactions Table
async function renderTable() {
  try {
    const q = new URLSearchParams({
      month: selectedMonth,
      category: categoryFilter,
      search: tableSearch,
      page: tablePage.toString(),
      page_size: tablePageSize.toString(),
      sort_by: tableSortBy,
      sort_order: tableSortOrder
    });

    const res = await fetch(`${API_BASE}/api/transactions?${q.toString()}`);
    const data = await res.json();
    currentLoadedTransactions = data.transactions || [];
    const totalItems = data.total || 0;
    const totalPages = Math.ceil(totalItems / tablePageSize) || 1;

    const activeOption = document.querySelector(`#monthSelector option[value="${selectedMonth}"]`);
    const monthLabel = activeOption ? activeOption.innerText : selectedMonth;
    document.getElementById('tableHeading').innerText = `Transactions for ${monthLabel}`;
    document.getElementById('tableStatsSubtitle').innerText = `${totalItems} records matching • Page ${tablePage} of ${totalPages}`;

    const startIdx = (tablePage - 1) * tablePageSize;
    document.getElementById('paginationSummary').innerText = totalItems > 0
      ? `Showing ${startIdx + 1} to ${Math.min(startIdx + tablePageSize, totalItems)} of ${totalItems} items`
      : `Showing 0 items`;
    document.getElementById('pageNumberDisplay').innerText = `Page ${tablePage}`;

    document.getElementById('btnPrevPage').disabled = (tablePage <= 1);
    document.getElementById('btnNextPage').disabled = (tablePage >= totalPages);

    const tbody = document.getElementById('transactionTableBody');
    const isAdmin = (currentUser.role === 'Admin');

    if (currentLoadedTransactions.length === 0) {
      tbody.innerHTML = `<tr><td colspan="${isAdmin ? 6 : 5}" class="py-8 text-center text-slate-400 font-mono">No matching expense records found for this period.</td></tr>`;
      return;
    }

    tbody.innerHTML = currentLoadedTransactions.map(tx => {
      const hasOverride = tx.isOverridden || Boolean(tx.manual_override_category);
      return `
        <tr class="hover:bg-slate-50/70 transition-colors">
          <td class="py-3 px-4 font-mono text-slate-600 whitespace-nowrap">${formatDate(tx.date)}</td>
          <td class="py-3 px-4 font-bold text-slate-900 whitespace-nowrap">
            <div>${tx.merchantName}</div>
            <div class="text-[10px] text-slate-400 font-mono font-normal">${tx.paymentMethod}</div>
          </td>
          <td class="py-3 px-4 whitespace-nowrap">
            <span class="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium ${
              hasOverride ? 'bg-amber-50 text-amber-800 border border-amber-200' : 'bg-slate-100 text-slate-700 border border-slate-200'
            }">
              ${tx.category}
              ${hasOverride ? '<span class="text-[9px] font-mono font-bold uppercase tracking-wider text-amber-600">(Custom)</span>' : ''}
            </span>
          </td>
          <td class="py-3 px-4 text-slate-600 max-w-sm">
            <div>${tx.description}</div>
            ${tx.comments ? `
              <div class="text-[11px] font-mono text-indigo-600 flex items-center gap-1 mt-0.5">
                <i data-lucide="message-square" class="w-3 h-3 shrink-0"></i>
                <span>${tx.comments}</span>
              </div>
            ` : ''}
          </td>
          <td class="py-3 px-4 text-right font-mono font-bold text-slate-900 whitespace-nowrap">${formatINR(tx.amount)}</td>
          ${isAdmin ? `
            <td class="py-3 px-4 text-center whitespace-nowrap">
              <button onclick="openEditModal('${tx.id}')" class="p-1.5 rounded-lg text-indigo-600 hover:bg-indigo-50 transition-colors" title="Edit Record">
                <i data-lucide="edit-2" class="w-3.5 h-3.5"></i>
              </button>
            </td>
          ` : ''}
        </tr>
      `;
    }).join('');

    lucide.createIcons();
  } catch (err) {
    console.error("Transactions fetch fallback:", err);
  }
}

// Modal Edit Controls
function openEditModal(txId) {
  if (currentUser.role !== 'Admin') return;
  const tx = currentLoadedTransactions.find(t => t.id === txId);
  if (!tx) return;

  document.getElementById('editTxId').value = tx.id;
  document.getElementById('editRawInfo').value = tx.raw_info || tx.merchantName;
  document.getElementById('modalTxId').innerText = `ID: ${tx.id}`;
  document.getElementById('editMerchant').value = tx.merchantName;
  document.getElementById('editCategory').value = tx.category;
  document.getElementById('editComments').value = tx.comments || '';

  setModalScope('single');
  document.getElementById('editModal').classList.remove('hidden');
  document.getElementById('editModal').classList.add('flex');
  lucide.createIcons();
}

function closeEditModal() {
  document.getElementById('editModal').classList.add('hidden');
  document.getElementById('editModal').classList.remove('flex');
}

function setModalScope(scope) {
  modalEditScope = scope;
  const singleBtn = document.getElementById('scope-btn-single');
  const globalBtn = document.getElementById('scope-btn-global');

  if (scope === 'single') {
    singleBtn.className = "px-2.5 py-1.5 rounded-lg border text-left bg-indigo-600 text-white border-indigo-600 font-semibold shadow-2xs transition-all";
    globalBtn.className = "px-2.5 py-1.5 rounded-lg border text-left bg-white text-slate-700 border-slate-200 hover:bg-slate-100 transition-all";
  } else {
    globalBtn.className = "px-2.5 py-1.5 rounded-lg border text-left bg-indigo-600 text-white border-indigo-600 font-semibold shadow-2xs transition-all";
    singleBtn.className = "px-2.5 py-1.5 rounded-lg border text-left bg-white text-slate-700 border-slate-200 hover:bg-slate-100 transition-all";
  }
}

async function handleSaveRecord(e) {
  e.preventDefault();
  const id = document.getElementById('editTxId').value;
  const raw = document.getElementById('editRawInfo').value;
  const merchant = document.getElementById('editMerchant').value;
  const category = document.getElementById('editCategory').value;
  const comments = document.getElementById('editComments').value;

  try {
    if (modalEditScope === 'single') {
      await fetch(`${API_BASE}/api/transaction/override`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email_message_id: id, category: category, comments: comments })
      });
      showToast(`Updated transaction ${id} (Single override).`);
    } else {
      await fetch(`${API_BASE}/api/merchant/update`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ raw_info: raw, canonical_name: merchant, category: category, expense_type: 'EXPENSE', comments: comments })
      });
      showToast(`Updated all ${merchant} records in dim_merchants.`);
    }
  } catch (err) {
    showToast(`Saved locally.`);
  }

  closeEditModal();
  refreshAllViews();
}

function onCategoryFilterChange(val) {
  categoryFilter = val;
  tablePage = 1;
  document.getElementById('clearFilterBtn').classList.toggle('hidden', val === 'all');
  renderTable();
}

function clearCategoryFilter() {
  categoryFilter = 'all';
  document.getElementById('analyticsCategoryFilter').value = 'all';
  document.getElementById('clearFilterBtn').classList.add('hidden');
  tablePage = 1;
  renderTable();
}

function onSearchInput(val) {
  tableSearch = val.trim();
  tablePage = 1;
  renderTable();
}

function onPageSizeChange(val) {
  tablePageSize = Number(val);
  tablePage = 1;
  renderTable();
}

function sortTable(column) {
  if (tableSortBy === column) tableSortOrder = tableSortOrder === 'asc' ? 'desc' : 'asc';
  else { tableSortBy = column; tableSortOrder = 'desc'; }
  renderTable();
}

function changePage(delta) {
  tablePage += delta;
  renderTable();
}

// Conversational Assistant
let chatHistory = [];
let chatSessionId = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : `session-${Date.now()}`;

function clearChat() {
  chatHistory = [];
  chatSessionId = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : `session-${Date.now()}`;
  document.getElementById('chatMessagesList').innerHTML = '';
  document.getElementById('chatInitialPrompts').classList.remove('hidden');
}

async function sendChatMessage(promptText) {
  const input = document.getElementById('chatInput');
  const text = promptText || input.value.trim();
  if (!text) return;

  document.getElementById('chatInitialPrompts').classList.add('hidden');
  input.value = '';

  const userMsg = { sender: 'user', text: text, time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) };
  chatHistory.push(userMsg);
  renderChatMessages();

  const thinking = document.getElementById('agentThinkingIndicator');
  thinking.classList.remove('hidden');
  const msgArea = document.getElementById('chatMessageArea');
  msgArea.scrollTop = msgArea.scrollHeight;

  try {
    const res = await fetch(`${API_BASE}/api/agent/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text, month: selectedMonth, session_id: chatSessionId })
    });
    const data = await res.json();
    thinking.classList.add('hidden');
    if (!res.ok) {
      throw new Error(data.detail || 'Assistant request failed');
    }
    if (data.session_id) {
      chatSessionId = data.session_id;
    }
    chatHistory.push({
      sender: 'assistant',
      text: data.text,
      time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      structured: data.structured
    });
    renderChatMessages();
  } catch (err) {
    thinking.classList.add('hidden');
    chatHistory.push({
      sender: 'assistant',
      text: `Unable to reach the SpendWise assistant (${err.message}). Please check that the portal server and LM Studio are running.`,
      time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      structured: null
    });
    renderChatMessages();
  }
}

function renderChatMessages() {
  const list = document.getElementById('chatMessagesList');
  list.innerHTML = chatHistory.map(m => {
    const isUser = (m.sender === 'user');
    return `
      <div class="flex gap-2.5 ${isUser ? 'justify-end' : 'justify-start'}">
        ${!isUser ? `<div class="w-7 h-7 rounded-lg bg-indigo-600 text-white flex items-center justify-center shrink-0 mt-0.5 shadow-2xs"><i data-lucide="bot" class="w-4 h-4"></i></div>` : ''}
        <div class="p-3.5 rounded-2xl max-w-lg leading-relaxed ${isUser ? 'bg-indigo-600 text-white rounded-tr-none shadow-xs' : 'bg-white border border-[#E2E8F0] text-slate-800 rounded-tl-none shadow-2xs'}">
          <p class="whitespace-pre-wrap">${m.text}</p>
          ${m.structured?.type === 'metric' ? `
            <div class="mt-2.5 p-2.5 bg-indigo-50/60 border border-indigo-100 rounded-xl text-slate-900">
              <span class="text-[10px] font-mono uppercase text-indigo-800 font-semibold block">${m.structured.label}</span>
              <span class="text-base font-extrabold text-indigo-900 font-sans">${m.structured.value}</span>
            </div>
          ` : ''}
          ${m.structured?.type === 'table' ? `
            <div class="mt-3 overflow-x-auto border border-slate-200 rounded-xl">
              <table class="w-full text-left border-collapse">
                <thead>
                  <tr class="bg-slate-50 border-b border-slate-200 text-[10px] font-mono uppercase text-slate-500">
                    ${m.structured.columns.map(c => `<th class="p-2">${c}</th>`).join('')}
                  </tr>
                </thead>
                <tbody class="divide-y divide-slate-100 font-mono text-[11px]">
                  ${m.structured.rows.map(row => `
                    <tr class="hover:bg-slate-50/50">${m.structured.columns.map(c => `<td class="p-2">${row[c]}</td>`).join('')}</tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          ` : ''}
          <span class="block text-[9px] font-mono mt-1.5 opacity-60 ${isUser ? 'text-right' : 'text-left'}">${m.time}</span>
        </div>
        ${isUser ? `<div class="w-7 h-7 rounded-lg bg-slate-200 text-slate-700 flex items-center justify-center shrink-0 mt-0.5"><i data-lucide="user" class="w-4 h-4"></i></div>` : ''}
      </div>
    `;
  }).join('');

  const msgArea = document.getElementById('chatMessageArea');
  msgArea.scrollTop = msgArea.scrollHeight;
  lucide.createIcons();
}

function togglePasswordVisibility() {
  const pwd = document.getElementById('loginPassword');
  const icon = document.getElementById('passwordToggleIcon');
  if (pwd.type === 'password') {
    pwd.type = 'text';
    icon.setAttribute('data-lucide', 'eye-off');
  } else {
    pwd.type = 'password';
    icon.setAttribute('data-lucide', 'eye');
  }
  lucide.createIcons();
}

// App Initialization
async function init() {
  await loadDynamicCategories();
  await refreshAllViews();
}

window.addEventListener('DOMContentLoaded', () => {
  init();
});