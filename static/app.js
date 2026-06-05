const state = { meta: null, overview: null };
const el = (id) => document.getElementById(id);
const DEFAULT_GEO = "CA";

async function getJson(url) {
  const response = await fetch(url);
  return response.json();
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return response.json();
}

function score(value, label) {
  const item = document.createElement("article");
  item.className = "score-card";
  item.innerHTML = `<strong>${value}</strong><span>${label}</span>`;
  return item;
}

function fillFilters() {
  const selectedGeo = el("geoSelect").value || DEFAULT_GEO;
  el("geoSelect").replaceChildren(
    ...state.meta.geos.map((geo) => {
      const option = document.createElement("option");
      option.value = geo.code;
      option.textContent = `${geo.code}${geo.scan_ready ? " live-ready" : " replay-ready"}`;
      option.selected = geo.code === selectedGeo;
      return option;
    }),
  );
  const selectedBrand = el("brandSelect").value || "all";
  const brandOptions = [{ name: "all" }, ...state.meta.brands];
  el("brandSelect").replaceChildren(
    ...brandOptions.map((brand) => {
      const option = document.createElement("option");
      option.value = brand.name;
      option.textContent = brand.name === "all" ? "Both brands" : brand.name;
      option.selected = brand.name === selectedBrand;
      return option;
    }),
  );
}

function renderPills(target, rows) {
  const nodes = rows.map(([name, count]) => {
    const pill = document.createElement("span");
    pill.className = "pill";
    pill.textContent = `${name}: ${count}`;
    return pill;
  });
  target.replaceChildren(...nodes);
}

function renderNewDiff(diff) {
  const entries = Object.entries(diff || {});
  if (!entries.length) {
    el("newDiff").innerHTML = `<div class="empty">No added or removed games in the New section.</div>`;
    return;
  }
  const nodes = entries.map(([brand, change]) => {
    const item = document.createElement("article");
    item.className = "change-card";
    const added = change.added.map((game) => game.title).slice(0, 5).join(", ") || "none";
    const removed = change.removed.map((game) => game.title).slice(0, 5).join(", ") || "none";
    item.innerHTML = `
      <strong>${brand}</strong>
      <p><b>Added:</b> ${added}</p>
      <p><b>Removed:</b> ${removed}</p>
    `;
    return item;
  });
  el("newDiff").replaceChildren(...nodes);
}

const BAND_META = {
  low: { label: "Low", className: "band-low" },
  medium: { label: "Medium", className: "band-medium" },
  high: { label: "High", className: "band-high" },
  unknown: { label: "Unknown", className: "band-unknown" },
};

function bandChip(band, source) {
  const meta = BAND_META[band] || { label: band, className: "" };
  const est = source === "estimated";
  return `<span class="vchip ${meta.className}${est ? " vchip-est" : ""}" title="${source || ""}">${est ? "~" : ""}${meta.label}</span>`;
}

function selectedBrands(volatility) {
  const brandSel = el("brandSelect").value || "all";
  return Object.keys(volatility.by_brand).filter((b) => brandSel === "all" || b === brandSel);
}

function volatilityBoard(brand, summary, bands) {
  const board = document.createElement("article");
  board.className = "volatility-board";
  const total = summary.total || 0;
  const rows = bands
    .map((band) => {
      const meta = BAND_META[band] || { label: band, className: "" };
      const pct = (summary.percentages && summary.percentages[band]) || 0;
      const count = (summary.counts && summary.counts[band]) || 0;
      return `
        <div class="band-row">
          <span class="band-name">${meta.label}</span>
          <span class="band-track"><span class="band-fill ${meta.className}" style="width:${pct}%"></span></span>
          <span class="band-value">${pct}% <small>(${count})</small></span>
        </div>`;
    })
    .join("");

  const allSlots = summary.games || [];
  const slots = allSlots.slice(0, 12);
  const slotRows = slots
    .map(
      (game) => `
        <div class="slot-row">
          <span class="slot-title">${game.title || ""}</span>
          <span class="slot-provider">${game.provider || ""}</span>
          ${bandChip(game.band, game.source)}
        </div>`,
    )
    .join("");
  const more = allSlots.length > slots.length ? `<p class="hint">+${allSlots.length - slots.length} more</p>` : "";
  const slotBlock = allSlots.length
    ? `<div class="slot-list">${slotRows}</div>${more}`
    : `<div class="empty">No slots in this cut.</div>`;

  board.innerHTML = `
    <div class="board-head">
      <strong>${brand}</strong>
      <span>${total} games</span>
    </div>
    ${rows}
    <div class="slot-divider"></div>
    ${slotBlock}`;
  return board;
}

function renderVolatility(volatility) {
  const container = el("volatilityBoards");
  if (!volatility || !volatility.by_brand || !Object.keys(volatility.by_brand).length) {
    container.innerHTML = `<div class="empty">No volatility data for this run. Run a Canada scan to populate it.</div>`;
    return;
  }
  const cut = el("volatilityCutSelect").value || "mix";
  const bands = volatility.bands || ["low", "medium", "high", "unknown"];
  const boards = selectedBrands(volatility).map((brand) =>
    volatilityBoard(brand, volatility.by_brand[brand][cut] || volatility.by_brand[brand].mix, bands),
  );
  container.replaceChildren(...boards);
}

function renderTopSlots(volatility) {
  const container = el("topSlotsCompare");
  if (!volatility || !volatility.by_brand || !Object.keys(volatility.by_brand).length) {
    container.innerHTML = `<div class="empty">No data. Run a Canada scan.</div>`;
    el("topSlotsCount").textContent = "";
    return;
  }
  const search = (el("searchInput").value || "").toLowerCase();
  const brands = selectedBrands(volatility);
  const columns = brands.map((brand) => {
    const cats = volatility.by_brand[brand].categories || [];
    const catHtml = cats
      .map((cat) => {
        const rows = cat.games
          .filter((g) => !search || `${g.title} ${g.provider || ""}`.toLowerCase().includes(search))
          .map(
            (g) => `
              <div class="slot-row">
                <span class="slot-rank">${g.rank}</span>
                <span class="slot-title">${g.title || ""}</span>
                <span class="slot-provider">${g.provider || ""}</span>
                ${bandChip(g.band, g.source)}
              </div>`,
          )
          .join("");
        return `
          <div class="compare-cat">
            <div class="cat-head">${cat.label}</div>
            ${rows || '<div class="empty">—</div>'}
          </div>`;
      })
      .join("");
    return `
      <article class="compare-col">
        <div class="compare-col-head">${brand}</div>
        ${catHtml || '<div class="empty">No shelves.</div>'}
      </article>`;
  });
  container.innerHTML = columns.join("");
  el("topSlotsCount").textContent = `${brands.length} ${brands.length === 1 ? "brand" : "brands"} · first 3 shelves`;
}

function currentParams() {
  const params = new URLSearchParams();
  params.set("geo", el("geoSelect").value || DEFAULT_GEO);
  params.set("brand", "all");
  params.set("search", "");
  return params;
}

async function loadOverview() {
  const data = await getJson(`/api/overview?${currentParams().toString()}`);
  state.overview = data;
  if (data.error) {
    el("runProof").textContent = data.error;
    el("volatilityBoards").innerHTML = `<div class="empty">${data.error}</div>`;
    el("topSlotsCompare").innerHTML = "";
    return;
  }
  el("runProof").textContent = `${data.run.geo_code} | ${data.run.run_at} | ${data.proxy.country || "no geo proof"} / ${data.proxy.city || "unknown city"}`;
  el("scoreGrid").replaceChildren(
    score(data.stats.games, "Game placements"),
    score(data.stats.new_section_games, "New section"),
    score(data.stats.brands, "Brands"),
    score(data.stats.providers, "Providers"),
  );
  el("newCount").textContent = `${data.stats.new_section_games} games`;
  renderVolatility(data.volatility);
  renderTopSlots(data.volatility);
  renderNewDiff(data.new_section_diff);
  renderPills(el("groupsList"), data.groups);
  renderPills(el("providersList"), data.top_providers);
}

function rerenderFromState() {
  if (state.overview && state.overview.volatility) {
    renderVolatility(state.overview.volatility);
    renderTopSlots(state.overview.volatility);
  }
}

async function refreshMeta() {
  state.meta = await getJson("/api/meta");
  fillFilters();
}

async function runScan() {
  el("scanButton").disabled = true;
  el("scanButton").textContent = "Scanning...";
  const result = await postJson("/api/scan", { geo: el("geoSelect").value || DEFAULT_GEO });
  if (result.error) {
    alert(result.error);
  } else {
    alert("Scan started. Refresh in a minute to see the new run.");
  }
  el("scanButton").disabled = false;
  el("scanButton").textContent = "Run live scan";
}

async function boot() {
  await refreshMeta();
  await loadOverview();
  el("geoSelect").addEventListener("change", loadOverview);
  el("brandSelect").addEventListener("change", rerenderFromState);
  el("searchInput").addEventListener("input", rerenderFromState);
  el("volatilityCutSelect").addEventListener("change", rerenderFromState);
  el("scanButton").addEventListener("click", runScan);
}

boot();
