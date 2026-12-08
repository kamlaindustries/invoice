/*
 * Invoice entry form (create + edit).
 *
 *  - rows are built from the products / existing items embedded in the page
 *  - choosing a product fetches HSN, unit, rate and CGST/SGST/IGST for that line
 *  - CGST/SGST <-> IGST switch re-labels the columns and re-computes everything
 *  - totals use GST.* (BigInt maths, identical to the server); the server
 *    recalculates on save, so these numbers are for preview only
 */
(function () {
  "use strict";
  const DATA = JSON.parse(document.getElementById("invoice-data").textContent);
  const COMPANY_STATE = DATA.company_state_code;
  const $ = (sel, el) => (el || document).querySelector(sel);

  const typeSelect = $("#id_invoice_type");
  const itemsBody = $("#items");
  const itemsFillerBody = $("#items-filler");
  const summaryBody = $("#summary");
  const freightInput = $("#id_freight_charges");
  const productsById = {};
  DATA.products.forEach(p => { productsById[String(p.id)] = p; });

  const RUPEE = "\u20b9";
  const mode = () => (typeSelect.value === "IGST" ? "IGST" : "CGST/SGST");

  // ------------------------------------------------------------ helpers
  function el(tag, props, children) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    (children || []).forEach(c => e.appendChild(typeof c === "string" ? document.createTextNode(c) : c));
    return e;
  }
  const money = p => RUPEE + " " + GST.fmtPaise(p);
  const pct = v => GST.fmtPaise(GST.parseScaled(v, 2)) + " %";

  // -------------------------------------------------------------- rows
  function productOptions() {
    const frag = document.createDocumentFragment();
    frag.appendChild(el("option", { value: "", textContent: "-- select product --" }));
    DATA.products.forEach(p => frag.appendChild(el("option", { value: String(p.id), textContent: p.name })));
    return frag;
  }

  const fillerRow = el("tr", { className: "filler" });
  [
    ["sn"], ["name"], ["hsn"], ["qty"], ["unit"], ["price"],
    ["pct", "CGST/SGST"], ["amt", "CGST/SGST"],
    ["pct", "CGST/SGST"], ["amt", "CGST/SGST"],
    ["pct", "IGST"], ["amt", "IGST"], ["total"]
  ].forEach(([col, taxMode]) => {
    const td = el("td");
    td.dataset.col = col;
    if (taxMode) td.dataset.mode = taxMode;
    td.textContent = "\u00a0";
    fillerRow.appendChild(td);
  });
  itemsFillerBody.appendChild(fillerRow);

  function addRow(item) {
    item = item || {};
    const tr = el("tr", { className: "item-row" });
    const cell = (col, extra) => { const td = el("td"); td.dataset.col = col; if (extra) Object.entries(extra).forEach(([k, v]) => { td.dataset[k] = v; }); tr.appendChild(td); return td; };

    const sn = cell("sn");
    const del = el("button", { type: "button", className: "row-del", title: "Remove item", textContent: "\u2212" });
    sn.appendChild(del); sn.appendChild(el("span", { className: "sn" }));

    const select = el("select", { name: "item_product", className: "cell-input" });
    select.appendChild(productOptions());
    cell("name").appendChild(select);

    const hsn = cell("hsn"); const unit = el("td");
    const qty = el("input", { type: "number", name: "item_quantity", className: "cell-input", step: "any", min: "0" });
    cell("qty").appendChild(qty);
    unit.dataset.col = "unit";
    tr.appendChild(unit);

    const priceTd = cell("price"); priceTd.className = "price-cell";
    const rate = el("input", { type: "number", name: "item_rate", className: "cell-input", step: "0.01", min: "0" });
    priceTd.appendChild(el("span", { className: "rs", textContent: RUPEE + " " })); priceTd.appendChild(rate);

    const cgstPct = cell("pct", { mode: "CGST/SGST" }), cgstAmt = cell("amt", { mode: "CGST/SGST" });
    const sgstPct = cell("pct", { mode: "CGST/SGST" }), sgstAmt = cell("amt", { mode: "CGST/SGST" });
    const igstPct = cell("pct", { mode: "IGST" }), igstAmt = cell("amt", { mode: "IGST" });
    const total = cell("total");

    tr._ui = { select, qty, rate, hsn, unit, cgstPct, cgstAmt, sgstPct, sgstAmt, igstPct, igstAmt, total };
    tr._tax = { cgst: "0", sgst: "0", igst: "0" };

    function fromProduct(p, keepSnapshot) {
      if (!p) { hsn.textContent = ""; unit.textContent = ""; tr._tax = { cgst: "0", sgst: "0", igst: "0" }; return; }
      hsn.textContent = keepSnapshot ? (item.hsn || p.hsn) : p.hsn;
      unit.textContent = keepSnapshot ? (item.unit || p.unit) : p.unit;
      tr._tax = keepSnapshot
        ? { cgst: item.cgst, sgst: item.sgst, igst: item.igst }
        : { cgst: p.cgst, sgst: p.sgst, igst: p.igst };
    }

    select.addEventListener("change", () => {
      const p = productsById[select.value];
      fromProduct(p, false);
      rate.value = p ? GST.fmtPaise(GST.parseScaled(p.rate, 2)) : "";
      if (p && !qty.value) qty.value = "1";
      render();
    });
    [qty, rate].forEach(i => i.addEventListener("input", render));
    del.addEventListener("click", () => {
      if (itemsBody.children.length > 1) { tr.remove(); } else { select.value = ""; qty.value = ""; rate.value = ""; fromProduct(null); }
      render();
    });

    // initial values (edit / duplicate / failed POST)
    if (item.product_id && productsById[String(item.product_id)]) {
      select.value = String(item.product_id);
      fromProduct(productsById[String(item.product_id)], item.cgst !== undefined);
      qty.value = item.quantity || ""; rate.value = item.rate || "";
    }
    itemsBody.appendChild(tr);
    return tr;
  }

  // ------------------------------------------------- column layout / mode
  function applyMode() {
    const m = mode(), spans = DATA.layout[m].items;
    document.querySelectorAll("#sheet [data-col]").forEach(td => {
      const only = td.dataset.mode;
      td.style.display = (only && only !== m) ? "none" : "";
      if (!only || only === m) td.colSpan = spans[td.dataset.col];
    });
  }

  // ----------------------------------------------------------- summary
  function td(span, content, style) {
    const t = el("td", {}, typeof content === "string" ? [content] : content);
    t.colSpan = span; if (style) t.setAttribute("style", style); return t;
  }
  function bold(text) { return el("b", { textContent: text }); }

  function renderSummary(calc) {
    const m = mode(), sc = DATA.layout[m].summary, igst = m === "IGST";
    summaryBody.textContent = "";
    const head = el("tr");
    head.appendChild(td(sc.rate, [bold("Tax Rate")]));
    head.appendChild(td(sc.taxable, [bold("Taxable Amt.")]));
    if (igst) head.appendChild(td(sc.amt, [bold("IGST Amt.")]));
    else { head.appendChild(td(sc.amt, [bold("CGST Amt.")])); head.appendChild(td(sc.amt, [bold("SGST Amt.")])); }
    head.appendChild(td(sc.tax, [bold("Total Tax")]));
    head.appendChild(td(sc.label, [bold("Grand Total")], "text-align:right;border-bottom:none"));
    head.appendChild(td(sc.total, [bold(money(calc.grandTotal))]));
    summaryBody.appendChild(head);

    function slabRow(label, s) {
      const r = el("tr");
      r.appendChild(td(sc.rate, label)); r.appendChild(td(sc.taxable, money(s.taxable)));
      if (igst) r.appendChild(td(sc.amt, money(s.igst)));
      else { r.appendChild(td(sc.amt, money(s.cgst))); r.appendChild(td(sc.amt, money(s.sgst))); }
      r.appendChild(td(sc.tax, money(s.tax)));
      r.appendChild(td(sc.spacer, "\u00a0", "border-top:none;border-bottom:none"));
      summaryBody.appendChild(r);
    }
    calc.slabs.forEach(s => slabRow(GST.fmtRate(s.rate) + "%", s));
    if (calc.slabs.length > 1) slabRow("Total", { taxable: calc.taxable, cgst: calc.cgst, sgst: calc.sgst, igst: calc.igst, tax: calc.totalTax });
    if (!calc.slabs.length) slabRow("-", { taxable: 0n, cgst: 0n, sgst: 0n, igst: 0n, tax: 0n });

    const blank = el("tr"); blank.appendChild(td(60, "\u00a0", "border-top:none;border-bottom:none")); summaryBody.appendChild(blank);
    const words = el("tr");
    words.appendChild(td(60, ["Total amount (in words) : ", bold(GST.amountInWords(calc.grandTotal))], "border-top:none"));
    summaryBody.appendChild(words);
    const sig = el("tr"); sig.style.height = "50px";
    sig.appendChild(td(30, "Receiver's Signature", "vertical-align:bottom"));
    sig.appendChild(td(30, "Authorised Signatory", "vertical-align:bottom;text-align:right"));
    summaryBody.appendChild(sig);
  }

  // ------------------------------------------------------------ render
  function render() {
    const m = mode(), lines = [];
    const fillerHeight = Math.max(0, DATA.min_items_area_px - DATA.item_row_px * itemsBody.children.length);
    fillerRow.hidden = fillerHeight === 0;
    fillerRow.style.height = fillerHeight + "px";
    Array.from(itemsBody.children).forEach((tr, i) => {
      const u = tr._ui;
      tr.querySelector(".sn").textContent = String(i + 1);
      const c = GST.calcLine(u.qty.value, u.rate.value, tr._tax.cgst, tr._tax.sgst, tr._tax.igst, m);
      u.cgstPct.textContent = pct(tr._tax.cgst); u.cgstAmt.textContent = money(c.cgst);
      u.sgstPct.textContent = pct(tr._tax.sgst); u.sgstAmt.textContent = money(c.sgst);
      u.igstPct.textContent = pct(tr._tax.igst); u.igstAmt.textContent = money(c.igst);
      u.total.textContent = money(c.total);
      if (u.select.value) {
        lines.push(Object.assign(c, { cgstPct: tr._tax.cgst, sgstPct: tr._tax.sgst, igstPct: tr._tax.igst }));
      }
    });
    renderSummary(GST.calcInvoice(lines, freightInput.value, m));
  }

  typeSelect.addEventListener("change", () => { applyMode(); render(); });
  freightInput.addEventListener("input", render);
  $("#add-item").addEventListener("click", () => { addRow(); applyMode(); render(); });

  // --------------------------------------------------------- customers
  const custSelect = $("#customer-select"), hint = $("#tax-hint");
  DATA.customers.forEach(c => custSelect.appendChild(el("option", { value: String(c.id), textContent: c.name + " - " + c.address })));
  const customersById = {}; DATA.customers.forEach(c => { customersById[String(c.id)] = c; });

  function suggestTax() {
    const g = ($("#id_cust_gstin").value || "").trim().toUpperCase();
    if (g.length < 15) { hint.textContent = ""; return; }
    const code = g.slice(0, 2), name = DATA.states[code];
    if (!name) { hint.textContent = ""; return; }
    const type = code === COMPANY_STATE ? "CGST/SGST" : "IGST";
    typeSelect.value = type;
    $("#id_place_of_supply").value = name + " (" + code + ")";
    hint.textContent = "Customer GSTIN is in " + name + " (" + code + ") \u2192 " + type +
      " selected. You can change the bill type if needed.";
    applyMode(); render();
  }
  $("#id_cust_gstin").addEventListener("change", suggestTax);
  custSelect.addEventListener("change", () => {
    const c = customersById[custSelect.value];
    $("#id_customer").value = c ? c.id : "";
    if (!c) return;
    $("#id_cust_name").value = c.name; $("#id_cust_add").value = c.address;
    $("#id_cust_place").value = c.place; $("#id_cust_gstin").value = c.gstin;
    if (c.gstin) suggestTax(); else hint.textContent = "Customer has no GSTIN - choose the bill type manually.";
  });
  // typing a different name detaches the invoice from the saved customer record
  ["id_cust_name", "id_cust_gstin"].forEach(id => $("#" + id).addEventListener("input", () => {
    const c = customersById[$("#id_customer").value];
    if (c && (c.name !== $("#id_cust_name").value || c.gstin !== $("#id_cust_gstin").value)) $("#id_customer").value = "";
  }));

  // ------------------------------------------- invoice number follows the date
  if (DATA.mode === "create") {
    $("#id_date").addEventListener("change", () => {
      fetch(DATA.next_number_url + "?date=" + encodeURIComponent($("#id_date").value), { credentials: "same-origin" })
        .then(r => r.json()).then(j => { $("#invoice-num").textContent = j.number; }).catch(() => {});
    });
  }

  // Enter in a field must not submit the whole invoice by accident
  $("#invoice-form").addEventListener("keydown", e => {
    if (e.key === "Enter" && e.target.tagName === "INPUT") e.preventDefault();
  });

  // ----------------------------------------------------------- start up
  (DATA.items.length ? DATA.items : [{}]).forEach(addRow);
  applyMode();
  render();
})();
