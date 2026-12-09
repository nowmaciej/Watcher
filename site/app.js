(() => {
  "use strict";

  const DATA_URL = "./data/catalog.json";
  const FACETS_URL = "./data/facets.json";
  const MAX_TABLE_ROWS = 2000;
  const MAX_CARDS = 120;

  const NUMERIC_SORTS = new Set([
    "price_eur",
    "case_size_mm",
    "water_resistance_m",
  ]);

  const TABLE_COLUMNS = [
    ["title", "Watch"],
    ["maker", "Maker"],
    ["price_eur", "Price (EUR)"],
    ["case_size_mm", "Case (mm)"],
    ["movement", "Movement"],
    ["case_material", "Case material"],
    ["crystal", "Crystal"],
    ["water_resistance_m", "Water (m)"],
    ["dial_color", "Dial"],
    ["store", "Store"],
    ["available", "In stock"],
    ["url", "Link"],
  ];

  const numberFmt = new Intl.NumberFormat("en-US");
  const euroFmt = new Intl.NumberFormat("en-IE", {
    style: "currency",
    currency: "EUR",
    maximumFractionDigits: 2,
  });

  const state = {
    catalog: [],
    facets: null,
    shown: [],
    filters: null,
    view: "table",
    ready: false,
  };

  const $ = (id) => document.getElementById(id);

  async function getJson(url) {
    const response = await fetch(url, { cache: "no-cache" });
    if (!response.ok) {
      throw new Error(`${url} returned HTTP ${response.status}`);
    }
    return response.json();
  }

  function isNumber(value) {
    return typeof value === "number" && Number.isFinite(value);
  }

  // ---------------------------------------------------------------------
  // Facet controls
  // ---------------------------------------------------------------------

  function addChecks(container, values, defaultChecked) {
    const checked = new Set(defaultChecked || []);
    const fragment = document.createDocumentFragment();
    values.forEach((value) => {
      const label = document.createElement("label");
      label.className = "check";

      const input = document.createElement("input");
      input.type = "checkbox";
      input.value = value;
      input.checked = checked.has(value);

      const text = document.createElement("span");
      text.textContent = value;

      label.append(input, text);
      fragment.append(label);
    });
    container.replaceChildren(fragment);
  }

  function buildFacetControls(facets) {
    addChecks($("kindGroup"), facets.product_kinds, ["watch"]);
    addChecks($("movementGroup"), facets.movements, []);
    addChecks($("materialGroup"), facets.case_materials, []);
    addChecks($("crystalGroup"), facets.crystals, []);
    addChecks($("dialGroup"), facets.dial_colors, []);
    buildMakerOptions(facets.makers, "");
  }

  function buildMakerOptions(makers, query) {
    const select = $("maker");
    const selected = new Set(
      Array.from(select.selectedOptions).map((option) => option.value)
    );
    const fragment = document.createDocumentFragment();
    makers.forEach((maker) => {
      if (query && !maker.toLowerCase().includes(query) && !selected.has(maker)) {
        return;
      }
      const option = document.createElement("option");
      option.value = maker;
      option.textContent = maker;
      option.selected = selected.has(maker);
      fragment.append(option);
    });
    select.replaceChildren(fragment);
  }

  // ---------------------------------------------------------------------
  // Filtering
  // ---------------------------------------------------------------------

  function checkedValues(groupId) {
    return Array.from(
      document.querySelectorAll(`#${groupId} input[type="checkbox"]:checked`)
    ).map((input) => input.value);
  }

  function numberValue(id) {
    const raw = $(id).value.trim();
    if (raw === "") return null;
    const value = Number(raw);
    return Number.isFinite(value) ? value : null;
  }

  function collectFilters() {
    const limitRaw = $("limit").value;
    return {
      search: $("search").value.trim().toLowerCase(),
      kinds: checkedValues("kindGroup"),
      inStock: $("inStock").checked,
      movements: checkedValues("movementGroup"),
      materials: checkedValues("materialGroup"),
      crystals: checkedValues("crystalGroup"),
      dials: checkedValues("dialGroup"),
      makers: Array.from($("maker").selectedOptions).map((o) => o.value),
      sizeMin: numberValue("sizeMin"),
      sizeMax: numberValue("sizeMax"),
      waterMin: numberValue("waterMin"),
      priceMin: numberValue("priceMin"),
      priceMax: numberValue("priceMax"),
      unknown: $("unknown").checked,
      sort: $("sort").value,
      desc: $("desc").checked,
      limit: limitRaw === "all" ? Infinity : Number(limitRaw),
    };
  }

  function passSpec(value, selected, unknown) {
    if (!selected.length) return true;
    if (value === null || value === undefined || value === "") return unknown;
    return selected.includes(value);
  }

  function passRange(value, min, max, unknown) {
    if (min === null && max === null) return true;
    if (value === null || value === undefined) return unknown;
    if (min !== null && value < min) return false;
    if (max !== null && value > max) return false;
    return true;
  }

  function passPrice(value, min, max) {
    if (min === null && max === null) return true;
    if (value === null || value === undefined) return false;
    if (min !== null && value < min) return false;
    if (max !== null && value > max) return false;
    return true;
  }

  function applyFilters(filters) {
    const filtered = state.catalog.filter((row) => {
      if (filters.kinds.length && !filters.kinds.includes(row.product_kind)) {
        return false;
      }
      if (filters.inStock && row.available !== true) return false;
      if (filters.makers.length && !filters.makers.includes(row.maker)) {
        return false;
      }
      if (!passSpec(row.movement, filters.movements, filters.unknown)) {
        return false;
      }
      if (!passSpec(row.case_material, filters.materials, filters.unknown)) {
        return false;
      }
      if (!passSpec(row.crystal, filters.crystals, filters.unknown)) {
        return false;
      }
      if (!passSpec(row.dial_color, filters.dials, filters.unknown)) {
        return false;
      }
      if (
        !passRange(
          row.case_size_mm,
          filters.sizeMin,
          filters.sizeMax,
          filters.unknown
        )
      ) {
        return false;
      }
      if (
        !passRange(row.water_resistance_m, filters.waterMin, null, filters.unknown)
      ) {
        return false;
      }
      if (!passPrice(row.price_eur, filters.priceMin, filters.priceMax)) {
        return false;
      }
      if (filters.search) {
        const haystack = `${row.title || ""} ${row.maker || ""} ${
          row.store || ""
        }`.toLowerCase();
        if (!haystack.includes(filters.search)) return false;
      }
      return true;
    });

    filtered.sort((a, b) => compareRows(a, b, filters.sort, filters.desc));
    return filtered;
  }

  function compareRows(a, b, column, descending) {
    const direction = descending ? -1 : 1;
    const av = a[column];
    const bv = b[column];

    if (NUMERIC_SORTS.has(column)) {
      const an = isNumber(av) ? av : null;
      const bn = isNumber(bv) ? bv : null;
      if (an === null && bn === null) return 0;
      if (an === null) return 1;
      if (bn === null) return -1;
      return (an - bn) * direction;
    }

    const as = av === null || av === undefined ? "" : String(av).toLowerCase();
    const bs = bv === null || bv === undefined ? "" : String(bv).toLowerCase();
    if (!as && !bs) return 0;
    if (!as) return 1;
    if (!bs) return -1;
    return as.localeCompare(bs) * direction;
  }

  // ---------------------------------------------------------------------
  // Rendering
  // ---------------------------------------------------------------------

  function metric(name, value) {
    const box = document.createElement("div");
    box.className = "metric";
    const valueEl = document.createElement("div");
    valueEl.className = "value";
    valueEl.textContent = value;
    const nameEl = document.createElement("div");
    nameEl.className = "name";
    nameEl.textContent = name;
    box.append(valueEl, nameEl);
    return box;
  }

  function renderMetrics(matchCount) {
    const facets = state.facets || {};
    $("metrics").replaceChildren(
      metric("Matches", numberFmt.format(matchCount)),
      metric("Catalog", numberFmt.format(facets.total || 0)),
      metric("Makers", numberFmt.format((facets.makers || []).length)),
      metric("Stores", numberFmt.format(facets.stores || 0))
    );
  }

  function tableHeader() {
    const thead = document.createElement("thead");
    const row = document.createElement("tr");
    TABLE_COLUMNS.forEach(([, label]) => {
      const th = document.createElement("th");
      th.textContent = label;
      row.append(th);
    });
    thead.append(row);
    return thead;
  }

  function dimCell(text, numeric) {
    const td = document.createElement("td");
    td.textContent = text;
    if (numeric) td.className = "num";
    return td;
  }

  function titleCell(row) {
    const td = document.createElement("td");
    td.className = "title";
    const url = typeof row.url === "string" ? row.url : "";
    if (url) {
      const link = document.createElement("a");
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = row.title || "Untitled";
      td.append(link);
    } else {
      td.textContent = row.title || "Untitled";
    }
    return td;
  }

  function renderTable(rows) {
    $("tableWrap").hidden = false;
    $("cardsWrap").hidden = true;
    $("cardsNote").hidden = true;

    const table = document.createElement("table");
    table.append(tableHeader());
    const tbody = document.createElement("tbody");
    const fragment = document.createDocumentFragment();

    rows.forEach((row) => {
      const tr = document.createElement("tr");
      tr.append(titleCell(row));
      tr.append(dimCell(row.maker || "—", false));
      tr.append(
        dimCell(isNumber(row.price_eur) ? euroFmt.format(row.price_eur) : "—", true)
      );
      tr.append(
        dimCell(
          isNumber(row.case_size_mm) ? row.case_size_mm.toFixed(1) : "—",
          true
        )
      );
      tr.append(dimCell(row.movement || "—", false));
      tr.append(dimCell(row.case_material || "—", false));
      tr.append(dimCell(row.crystal || "—", false));
      tr.append(
        dimCell(
          isNumber(row.water_resistance_m)
            ? String(Math.round(row.water_resistance_m))
            : "—",
          true
        )
      );
      tr.append(dimCell(row.dial_color || "—", false));
      tr.append(dimCell(row.store || "—", false));

      const stock = document.createElement("td");
      if (row.available === true) {
        const pill = document.createElement("span");
        pill.className = "pill";
        pill.textContent = "Yes";
        stock.append(pill);
      } else {
        stock.textContent = "—";
      }
      tr.append(stock);

      const linkCell = document.createElement("td");
      if (typeof row.url === "string" && row.url) {
        const link = document.createElement("a");
        link.href = row.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = "Open";
        linkCell.append(link);
      } else {
        linkCell.textContent = "—";
      }
      tr.append(linkCell);

      fragment.append(tr);
    });

    tbody.append(fragment);
    table.append(tbody);
    $("tableWrap").replaceChildren(table);

    if (rows.length > MAX_TABLE_ROWS) {
      $("tableNote").hidden = false;
      $("tableNote").textContent = `Showing the first ${numberFmt.format(
        MAX_TABLE_ROWS
      )} rows; narrow the filters to see more.`;
    } else {
      $("tableNote").hidden = true;
    }
  }

  function productCard(row) {
    const card = document.createElement("article");
    card.className = "product";

    const imageBox = document.createElement("div");
    imageBox.className = "image";
    const url = typeof row.url === "string" ? row.url : "";
    if (typeof row.image === "string" && row.image) {
      const img = document.createElement("img");
      img.src = row.image;
      img.alt = row.title || "";
      img.loading = "lazy";
      img.referrerPolicy = "no-referrer";
      img.addEventListener("error", () => {
        img.remove();
        const missing = document.createElement("span");
        missing.className = "missing";
        missing.textContent = "No image";
        imageBox.append(missing);
      });
      imageBox.append(img);
    } else {
      const missing = document.createElement("span");
      missing.className = "missing";
      missing.textContent = "No image";
      imageBox.append(missing);
    }

    const body = document.createElement("div");
    body.className = "body";

    const heading = document.createElement("h3");
    if (url) {
      const link = document.createElement("a");
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = row.title || "Untitled";
      heading.append(link);
    } else {
      heading.textContent = row.title || "Untitled";
    }

    const meta = document.createElement("div");
    meta.className = "meta";
    const maker = document.createElement("span");
    maker.textContent = row.maker || "Unknown maker";
    const price = document.createElement("span");
    price.className = "price";
    price.textContent = isNumber(row.price_eur)
      ? euroFmt.format(row.price_eur)
      : "Price n/a";
    meta.append(maker, price);

    const specs = document.createElement("div");
    specs.className = "specs";
    const parts = [
      isNumber(row.case_size_mm) ? `Case ${row.case_size_mm.toFixed(1)}mm` : null,
      row.movement,
      row.case_material,
      row.crystal,
      isNumber(row.water_resistance_m)
        ? `${Math.round(row.water_resistance_m)}m WR`
        : null,
      row.dial_color ? `${row.dial_color} dial` : null,
      row.store,
    ].filter(Boolean);
    specs.textContent = parts.join(" · ");

    body.append(heading, meta, specs);
    card.append(imageBox, body);
    return card;
  }

  function renderCards(rows) {
    $("cardsWrap").hidden = false;
    $("tableWrap").hidden = true;
    $("tableNote").hidden = true;

    const limited = rows.slice(0, MAX_CARDS);
    const fragment = document.createDocumentFragment();
    limited.forEach((row) => fragment.append(productCard(row)));
    $("cardsWrap").replaceChildren(fragment);

    if (rows.length > MAX_CARDS) {
      $("cardsNote").hidden = false;
      $("cardsNote").textContent = `Showing the first ${MAX_CARDS} cards; narrow the filters to see more.`;
    } else {
      $("cardsNote").hidden = true;
    }
  }

  function update() {
    if (!state.ready) return;
    const filters = collectFilters();
    const filtered = applyFilters(filters);
    state.filters = filters;
    state.shown = filtered;

    renderMetrics(filtered.length);

    const empty = $("empty");
    if (!filtered.length) {
      empty.hidden = false;
      $("tableWrap").hidden = true;
      $("cardsWrap").hidden = true;
      $("tableNote").hidden = true;
      $("cardsNote").hidden = true;
      return;
    }
    empty.hidden = true;

    const limit = filters.limit;
    const visible = Number.isFinite(limit) ? filtered.slice(0, limit) : filtered;
    state.shown = visible;

    if (state.view === "cards") {
      renderCards(visible);
    } else {
      renderTable(visible.slice(0, MAX_TABLE_ROWS));
    }
  }

  // ---------------------------------------------------------------------
  // CSV export
  // ---------------------------------------------------------------------

  function csvEscape(value) {
    if (value === null || value === undefined) return "";
    const text = String(value);
    if (/[",\n\r]/.test(text)) {
      return `"${text.replace(/"/g, '""')}"`;
    }
    return text;
  }

  function downloadCsv() {
    const rows = state.shown || [];
    const header = TABLE_COLUMNS.map(([, label]) => csvEscape(label)).join(",");
    const lines = rows.map((row) =>
      TABLE_COLUMNS.map(([key]) => csvEscape(row[key])).join(",")
    );
    const csv = `\ufeff${[header, ...lines].join("\r\n")}`;
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "watch_results.csv";
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  // ---------------------------------------------------------------------
  // Events
  // ---------------------------------------------------------------------

  let pending = null;
  function scheduleUpdate() {
    if (pending) clearTimeout(pending);
    pending = setTimeout(update, 120);
  }

  function resetFilters() {
    $("filters").reset();
    $("search").value = "";
    ["sizeMin", "sizeMax", "waterMin", "priceMin", "priceMax"].forEach((id) => {
      $(id).value = "";
    });
    $("inStock").checked = true;
    $("unknown").checked = false;
    $("desc").checked = false;
    $("sort").value = "price_eur";
    $("limit").value = "100";
    $("makerSearch").value = "";

    document
      .querySelectorAll('#filters .checks input[type="checkbox"]')
      .forEach((input) => {
        input.checked = false;
      });
    const watchToggle = document.querySelector(
      '#kindGroup input[type="checkbox"][value="watch"]'
    );
    if (watchToggle) watchToggle.checked = true;

    Array.from($("maker").options).forEach((option) => {
      option.selected = false;
    });
    if (state.facets) buildMakerOptions(state.facets.makers, "");

    update();
  }

  function bindEvents() {
    $("filters").addEventListener("input", (event) => {
      if (event.target.id === "makerSearch") {
        const query = $("makerSearch").value.trim().toLowerCase();
        buildMakerOptions(state.facets.makers, query);
        return;
      }
      scheduleUpdate();
    });
    $("filters").addEventListener("change", (event) => {
      if (event.target.id === "makerSearch") return;
      scheduleUpdate();
    });

    document.querySelectorAll(".viewtoggle button").forEach((button) => {
      button.addEventListener("click", () => {
        document
          .querySelectorAll(".viewtoggle button")
          .forEach((other) => other.classList.remove("active"));
        button.classList.add("active");
        state.view = button.dataset.view;
        update();
      });
    });

    $("download").addEventListener("click", downloadCsv);
    $("reset").addEventListener("click", resetFilters);
  }

  // ---------------------------------------------------------------------
  // Boot
  // ---------------------------------------------------------------------

  function showError(error) {
    $("status").textContent = "Failed to load";
    const box = $("error");
    box.hidden = false;
    box.textContent =
      `Could not load catalog data (${error.message}). ` +
      "Build it with: python -m catalog.prepare --web-dir site";
  }

  async function init() {
    try {
      const [catalog, facets] = await Promise.all([
        getJson(DATA_URL),
        getJson(FACETS_URL),
      ]);
      state.catalog = catalog;
      state.facets = facets;
      state.ready = true;

      buildFacetControls(facets);
      bindEvents();
      update();

      $("status").textContent =
        `${numberFmt.format(facets.total)} items · ` +
        `${numberFmt.format((facets.makers || []).length)} makers`;
      if (facets.generated_at) {
        $("stamp").textContent =
          `Data updated ${new Date(facets.generated_at).toLocaleString()} · ` +
          "generated by catalog.prepare";
      }
    } catch (error) {
      showError(error);
    }
  }

  init();
})();
