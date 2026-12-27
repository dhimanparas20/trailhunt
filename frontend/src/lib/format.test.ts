import { describe, expect, it } from "vitest";

import { categoryLabel, formatBytes, formatDate, formatDateRange, formatDateTime, formatMoney } from "./format";

describe("formatting", () => {
  it("shows a dash for missing or broken dates", () => {
    expect(formatDate(null)).toBe("—");
    expect(formatDate("soon")).toBe("—");
    expect(formatDateTime("")).toBe("—");
  });

  it("describes a date range", () => {
    expect(formatDateRange(null, null)).toBe("Dates to be decided");
    expect(formatDateRange("2026-05-02", "2026-05-02")).toBe(formatDate("2026-05-02"));
    expect(formatDateRange("2026-05-02", null)).toBe(formatDate("2026-05-02"));
    expect(formatDateRange("2026-05-02", "2026-05-06")).toContain("→");
  });

  it("shows money in rupees with Indian grouping", () => {
    expect(formatMoney("125000.00")).toBe("₹1,25,000");
    expect(formatMoney("125000.50")).toBe("₹1,25,000.50");
    expect(formatMoney("-0.01")).toBe("-₹0.01");
    expect(formatMoney(1.999)).toBe("₹2");
    expect(formatMoney(0, "USD")).toBe("₹0");
    expect(formatMoney("")).toBe("—");
  });

  it("formats file sizes", () => {
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(20 * 1024 * 1024)).toBe("20 MB");
  });

  it("falls back to the raw category key", () => {
    expect(categoryLabel("MEDS")).toBe("Medicines");
    expect(categoryLabel("NEW_ONE")).toBe("NEW_ONE");
  });
});
