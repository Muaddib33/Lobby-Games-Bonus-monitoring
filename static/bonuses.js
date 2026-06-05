const el = (id) => document.getElementById(id);

const BAND_META = {
  low: { label: "Low", className: "band-low" },
  medium: { label: "Medium", className: "band-medium" },
  high: { label: "High", className: "band-high" },
  unknown: { label: "Unknown", className: "band-unknown" },
};

function bandChip(band, source) {
  if (!band) return "";
  const meta = BAND_META[band] || { label: band, className: "" };
  const est = source === "estimated";
  return `<span class="vchip ${meta.className}${est ? " vchip-est" : ""}" title="${source || ""}">${est ? "~" : ""}${meta.label}</span>`;
}

const KIND_META = {
  deposit: { label: "Deposit ladder", icon: "💰" },
  reload: { label: "Weekly reloads", icon: "🔁" },
  tournament: { label: "Tournaments", icon: "🏆" },
  wheel: { label: "Wheels of Fortune", icon: "🎡" },
};
const KIND_ORDER = ["deposit", "reload", "tournament", "wheel"];

function offerCard(o) {
  const badges = [];
  if (o.percent) badges.push(`${o.percent}%`);
  if (o.wager) badges.push(`x${o.wager}`);
  const badgeHtml = badges.length ? `<span class="bonus-badges">${badges.join(" · ")}</span>` : "";

  const terms = [];
  if (o.minDeposit) terms.push(`min $${o.minDeposit}`);
  if (o.maxBonus) terms.push(`up to $${o.maxBonus}`);
  if (o.depositMatch) terms.push("wagers on all slots");
  const termsHtml = terms.length ? `<div class="bonus-terms">${terms.join(" · ")}</div>` : "";

  let fsHtml = "";
  if (o.fsTiers && o.fsTiers.length) {
    const tiers = o.fsTiers.join("/") + " FS";
    const times = o.fsBonuses > 1 ? ` · ${o.fsBonuses} drops` : "";
    const slots = (o.slots || [])
      .map((s) => `<span class="fs-game">${s.title}${s.provider ? ` · ${s.provider}` : ""} ${bandChip(s.band, s.source)}</span>`)
      .join("");
    fsHtml = `
      <div class="bonus-fs-head">🎰 ${tiers}${times} on:</div>
      <div class="bonus-slots">${slots || '<span class="muted">game assigned on claim</span>'}</div>`;
  } else if (o.slots && o.slots.length) {
    const slots = o.slots.map((s) => `<span class="fs-game">${s.title}${s.provider ? ` · ${s.provider}` : ""} ${bandChip(s.band, s.source)}</span>`).join("");
    fsHtml = `<div class="bonus-slots">${slots}</div>`;
  }

  return `
    <div class="bonus-card">
      <div class="bonus-card-head"><strong>${o.title}</strong>${badgeHtml}</div>
      ${termsHtml}
      ${fsHtml}
    </div>`;
}

function renderBrand(brand, info) {
  const offers = info.offers || [];
  const sections = KIND_ORDER.map((kind) => {
    const items = offers.filter((o) => o.kind === kind);
    if (!items.length) return "";
    const meta = KIND_META[kind];
    return `
      <div class="bonus-cat">
        <div class="bonus-cat-head">${meta.icon} ${meta.label} <span>${items.length}</span></div>
        ${items.map(offerCard).join("")}
      </div>`;
  }).join("");
  return `
    <article class="compare-col">
      <div class="compare-col-head">${brand} <span class="muted">${offers.length} offers</span></div>
      ${sections}
    </article>`;
}

async function boot() {
  const data = await fetch("/api/bonuses").then((r) => r.json());
  if (data.error) {
    el("bonusSource").textContent = data.error;
    return;
  }
  el("bonusSource").innerHTML = `${data.note || ""} <span class="muted">Captured ${data.captured || "?"} · deposit/reload bonuses wager on all slots; free spins run on the games listed.</span>`;
  const brands = Object.keys(data.brands || {});
  el("bonusCompare").innerHTML = brands.map((b) => renderBrand(b, data.brands[b])).join("");
}

boot();
