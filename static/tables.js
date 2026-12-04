/*
 * Column filters and sorting for <table class="filterable">.
 *
 * Each header cell may carry:
 *   data-filter="text"    - a "contains" box (case-insensitive)
 *   data-filter="select"  - a drop-down of the column's values, with counts
 *   data-filter="min"     - a number box: rows with a value >= it
 *   data-sort="text|num"  - click the header to sort (num uses the cell's data-value)
 * The table's data-key names where the filters are remembered for this
 * browser tab (sessionStorage), so they survive a move, return or refresh.
 * Everything runs in the browser; no extra requests are made.
 */
(function () {
  "use strict";

  function cellValue(row, i) {
    var cell = row.cells[i];
    if (!cell) return "";
    return (cell.getAttribute("data-value") || cell.textContent || "").trim();
  }

  function load(key) {
    try { return JSON.parse(sessionStorage.getItem(key) || "null"); } catch (e) { return null; }
  }

  function save(key, state) {
    try { sessionStorage.setItem(key, JSON.stringify(state)); } catch (e) { /* private mode etc. */ }
  }

  function setup(table) {
    var head = table.tHead.rows[0];
    var body = table.tBodies[0];
    var rows = Array.prototype.slice.call(body.rows);
    var key = "ltw-filters:" + (table.getAttribute("data-key") || "table");
    var saved = load(key) || {};
    var state = { filters: saved.filters || {}, sort: saved.sort || null };
    var controls = [];

    // -- filter row --------------------------------------------------------
    var filterRow = table.tHead.insertRow(-1);
    filterRow.className = "filter-row";
    Array.prototype.forEach.call(head.cells, function (th, i) {
      var cell = document.createElement("th");
      filterRow.appendChild(cell);
      var kind = th.getAttribute("data-filter");
      var label = "Filter " + th.textContent.trim();
      var input = null;
      if (kind === "select") {
        input = document.createElement("select");
        var counts = {};
        rows.forEach(function (r) { var v = cellValue(r, i); counts[v] = (counts[v] || 0) + 1; });
        var all = document.createElement("option");
        all.value = ""; all.textContent = "All";
        input.appendChild(all);
        Object.keys(counts).sort().forEach(function (v) {
          var o = document.createElement("option");
          o.value = v; o.textContent = (v || "(blank)") + " (" + counts[v] + ")";
          input.appendChild(o);
        });
      } else if (kind === "text" || kind === "min") {
        input = document.createElement("input");
        input.type = kind === "min" ? "number" : "search";
        input.placeholder = kind === "min" ? "≥ min" : "contains…";
        if (kind === "min") input.min = "0";
      }
      if (!input) return;
      input.setAttribute("aria-label", label);
      input.dataset.col = i;
      input.dataset.kind = kind;
      if (state.filters[i] !== undefined) input.value = state.filters[i];
      if (kind === "select" && input.value !== (state.filters[i] || "")) input.value = "";  // value gone
      input.addEventListener(kind === "select" ? "change" : "input", apply);
      cell.appendChild(input);
      controls.push(input);
    });

    // -- sorting -----------------------------------------------------------
    Array.prototype.forEach.call(head.cells, function (th, i) {
      var how = th.getAttribute("data-sort");
      if (!how) return;
      th.classList.add("sortable");
      th.tabIndex = 0;
      th.setAttribute("role", "button");
      th.title = "Sort by " + th.textContent.trim();
      function toggle() {
        var dir = state.sort && state.sort.col === i && state.sort.dir === "asc" ? "desc" : "asc";
        state.sort = { col: i, dir: dir, how: how };
        apply();
      }
      th.addEventListener("click", toggle);
      th.addEventListener("keydown", function (e) {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); }
      });
    });

    // -- status line + clear button ---------------------------------------
    var bar = document.createElement("div");
    bar.className = "filter-bar";
    var status = document.createElement("span");
    status.className = "muted small";
    status.setAttribute("aria-live", "polite");
    var clear = document.createElement("button");
    clear.type = "button";
    clear.className = "small";
    clear.textContent = "Clear filters";
    clear.addEventListener("click", function () {
      controls.forEach(function (c) { c.value = ""; });
      state.sort = null;
      apply();
    });
    bar.appendChild(status);
    bar.appendChild(clear);
    var holder = table.closest(".scroll") || table;
    holder.parentNode.insertBefore(bar, holder);

    function apply() {
      state.filters = {};
      controls.forEach(function (c) { if (c.value !== "") state.filters[c.dataset.col] = c.value; });

      var shown = 0;
      rows.forEach(function (r) {
        var ok = controls.every(function (c) {
          if (c.value === "") return true;
          var v = cellValue(r, +c.dataset.col);
          if (c.dataset.kind === "select") return v === c.value;
          if (c.dataset.kind === "min") return parseFloat(v) >= parseFloat(c.value);
          return v.toLowerCase().indexOf(c.value.trim().toLowerCase()) !== -1;
        });
        r.hidden = !ok;
        if (ok) shown++;
      });

      Array.prototype.forEach.call(head.cells, function (th, i) {
        th.removeAttribute("aria-sort");
        if (state.sort && state.sort.col === i) {
          th.setAttribute("aria-sort", state.sort.dir === "asc" ? "ascending" : "descending");
        }
      });
      var ordered = rows.slice();
      if (state.sort) {
        var s = state.sort, mult = s.dir === "asc" ? 1 : -1;
        ordered.sort(function (a, b) {
          var x = cellValue(a, s.col), y = cellValue(b, s.col);
          if (s.how === "num") return mult * ((parseFloat(x) || 0) - (parseFloat(y) || 0));
          return mult * x.localeCompare(y, undefined, { numeric: true, sensitivity: "base" });
        });
      }
      ordered.forEach(function (r) { body.appendChild(r); });

      var filtered = Object.keys(state.filters).length > 0;
      status.textContent = filtered ? "Showing " + shown + " of " + rows.length
                                    : rows.length + " row" + (rows.length === 1 ? "" : "s");
      clear.hidden = !filtered && !state.sort;
      table.classList.toggle("no-matches", shown === 0);
      save(key, state);
    }

    apply();
  }

  document.querySelectorAll("table.filterable").forEach(setup);
})();
