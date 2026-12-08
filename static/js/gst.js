/*
 * Browser-side mirror of billing/gst.py.
 *
 * Uses BigInt integer maths (paise / thousandths / hundredths of a percent) so the
 * live totals in the invoice form round exactly like the server's Decimal maths.
 * The server always recalculates on save, so what is stored is authoritative.
 */
(function (root) {
  "use strict";

  // "12.345" -> BigInt scaled by 10^scale, rounded half-up. Negative / junk -> 0n.
  function parseScaled(value, scale) {
    const s = String(value === null || value === undefined ? "" : value).trim();
    if (!/^\d*\.?\d*$/.test(s) || s === "" || s === ".") return 0n;
    const parts = s.split(".");
    const whole = parts[0] || "0";
    const frac = ((parts[1] || "") + "0".repeat(scale + 1)).slice(0, scale + 1);
    let n = BigInt(whole + frac.slice(0, scale));
    if (frac.charAt(scale) >= "5") n += 1n;
    return n;
  }

  // integer division rounding half-up (operands are non-negative)
  function divRound(num, den) {
    return (num * 2n + den) / (den * 2n);
  }

  function fmtPaise(p) {
    const neg = p < 0n;
    if (neg) p = -p;
    const s = (p / 100n).toString() + "." + (p % 100n).toString().padStart(2, "0");
    return neg ? "-" + s : s;
  }

  // qty (3dp), rate (2dp), tax rates in % (2dp) -> amounts in paise
  function calcLine(qty, rate, cgstPct, sgstPct, igstPct, invoiceType) {
    const qtyM = parseScaled(qty, 3);
    const ratePaise = parseScaled(rate, 2);
    const taxable = divRound(qtyM * ratePaise, 1000n);
    let cgst = 0n, sgst = 0n, igst = 0n;
    if (invoiceType === "IGST") {
      igst = divRound(taxable * parseScaled(igstPct, 2), 10000n);
    } else {
      cgst = divRound(taxable * parseScaled(cgstPct, 2), 10000n);
      sgst = divRound(taxable * parseScaled(sgstPct, 2), 10000n);
    }
    return { taxable, cgst, sgst, igst, total: taxable + cgst + sgst + igst };
  }

  // lines: [{taxable,cgst,sgst,igst, cgstPct,sgstPct,igstPct}], freight in rupees (string)
  function calcInvoice(lines, freight, invoiceType) {
    const t = { taxable: 0n, cgst: 0n, sgst: 0n, igst: 0n };
    const slabs = new Map();
    lines.forEach(function (ln) {
      t.taxable += ln.taxable; t.cgst += ln.cgst; t.sgst += ln.sgst; t.igst += ln.igst;
      const rateHundredths = invoiceType === "IGST"
        ? parseScaled(ln.igstPct, 2)
        : parseScaled(ln.cgstPct, 2) + parseScaled(ln.sgstPct, 2);
      const key = rateHundredths.toString();
      if (!slabs.has(key)) {
        slabs.set(key, { rate: rateHundredths, taxable: 0n, cgst: 0n, sgst: 0n, igst: 0n });
      }
      const s = slabs.get(key);
      s.taxable += ln.taxable; s.cgst += ln.cgst; s.sgst += ln.sgst; s.igst += ln.igst;
    });
    const slabList = Array.from(slabs.values())
      .sort(function (a, b) { return a.rate < b.rate ? -1 : a.rate > b.rate ? 1 : 0; })
      .map(function (s) { s.tax = s.cgst + s.sgst + s.igst; return s; });
    const totalTax = t.cgst + t.sgst + t.igst;
    const freightPaise = parseScaled(freight, 2);
    return {
      taxable: t.taxable, cgst: t.cgst, sgst: t.sgst, igst: t.igst,
      totalTax: totalTax, freight: freightPaise,
      grandTotal: t.taxable + totalTax + freightPaise, slabs: slabList,
    };
  }

  // 1224 -> "12.24" ; 1200 -> "12" (for "12%" style labels)
  function fmtRate(hundredths) {
    return fmtPaise(hundredths).replace(/\.?0+$/, "");
  }

  // ---- amount in words (Indian numbering, same wording as gst.amount_in_words)
  const ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen",
    "Eighteen", "Nineteen"];
  const TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty",
    "Ninety"];

  function below1000(n) {
    const parts = [];
    if (n >= 100) { parts.push(ONES[Math.floor(n / 100)] + " Hundred"); n %= 100; }
    if (n >= 20) parts.push(TENS[Math.floor(n / 10)] + (n % 10 ? " " + ONES[n % 10] : ""));
    else if (n > 0) parts.push(ONES[n]);
    return parts.join(" ");
  }

  function intToWords(n) {
    n = Number(n);
    if (n === 0) return "Zero";
    const parts = [];
    const crore = Math.floor(n / 10000000); n %= 10000000;
    const lakh = Math.floor(n / 100000); n %= 100000;
    const thousand = Math.floor(n / 1000); n %= 1000;
    if (crore) parts.push(intToWords(crore) + (crore === 1 ? " Crore" : " Crores"));
    if (lakh) parts.push(below1000(lakh) + (lakh === 1 ? " Lakh" : " Lakhs"));
    if (thousand) parts.push(below1000(thousand) + " Thousand");
    if (n) parts.push(below1000(n));
    return parts.join(" ");
  }

  function amountInWords(paiseBig) {
    const rupees = paiseBig / 100n;
    const paise = Number(paiseBig % 100n);
    let text = intToWords(rupees) + " Rupees";
    if (paise) text += " and " + intToWords(paise) + " Paise";
    return text;
  }

  const api = {
    parseScaled: parseScaled, fmtPaise: fmtPaise, fmtRate: fmtRate, calcLine: calcLine,
    calcInvoice: calcInvoice, amountInWords: amountInWords, intToWords: intToWords,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.GST = api;
})(typeof window !== "undefined" ? window : globalThis);
