import assert from "node:assert/strict";
import type { CurrencyInfo } from "@hackathon418/shared";
import { currencySourceLine, formatMoney, formatMoneyRate, formatUnitPrice, GBP_TARIFF } from "../src/lib/format.ts";

const PLN: CurrencyInfo = {
  code: "PLN",
  symbol: "zł",
  minor: "gr",
  unitPrice: "zł/kWh",
  rate: 5.3218,
  rateDate: "2026-12-04",
  base: "GBP",
  source: { kind: "cache", name: "NBP table A, GBP mid rate 2026-12-04" },
};

assert.equal(formatMoney(2.95, PLN), "2,95 zł");
assert.equal(formatMoney(-3.351, PLN), "−3,35 zł");
assert.equal(formatMoney(0.4, PLN, { signed: true }), "+0,40 zł");
assert.equal(formatMoney(0.001, PLN, { signed: true }), "0,00 zł");
assert.equal(formatMoney(2.95, GBP_TARIFF), "£2.95");
assert.equal(formatMoney(-0.63), "−£0.63");
assert.equal(formatUnitPrice(1.5387, PLN), "1,54 zł/kWh");
assert.equal(formatUnitPrice(0.314, GBP_TARIFF), "31.4p/kWh");
assert.equal(formatMoneyRate(0.42, PLN), "0,42 zł/h");
assert.equal(
  currencySourceLine(PLN),
  "Octopus Agile (UK) prices, shown in zł at the NBP rate of 2026-12-04: 1 GBP = 5,3218 zł",
);
assert.ok(!currencySourceLine(GBP_TARIFF).includes("NBP"));
console.log("format-check: ok");
