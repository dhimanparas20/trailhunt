/** Formatting helpers (dates, money, file sizes). */

export function formatDate(value?: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export function formatDateRange(start?: string | null, end?: string | null): string {
  if (!start && !end) return "Dates TBD";
  if (start && end && start !== end) {
    return `${formatDate(start)} → ${formatDate(end)}`;
  }
  return formatDate(start ?? end);
}

export function formatDateTime(value?: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function formatMoney(amount?: string | number | null, currency = "INR"): string {
  if (amount === null || amount === undefined || amount === "") return "—";
  try {
    const value = typeof amount === "string" ? Number.parseFloat(amount) : amount;
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency,
      maximumFractionDigits: 0,
    }).format(value);
  } catch {
    return String(amount);
  }
}

export function formatBytes(bytes: number): string {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 10 || unit === 0 ? 0 : 1)} ${units[unit]}`;
}

export const CATEGORY_LABELS: Record<string, string> = {
  CLOTHING: "Clothing",
  FOOTWEAR: "Footwear",
  TOILETRIES: "Toiletries",
  DOCUMENTS: "Documents",
  ELECTRONICS: "Electronics",
  MEDS: "Medicines",
  FOOD: "Food",
  GEAR: "Gear",
  FIRST_AID: "First aid",
  TRANSPORT: "Transport",
  OTHER: "Other",
  TRAVEL: "Travel",
  STAY: "Stay",
  FEES: "Fees / tickets",
  PRETRIP: "Pre-trip purchases",
  RENTAL: "Rentals",
  GUIDE: "Guide / instructor",
  PERMIT: "Permits / entry",
};

export function categoryLabel(key: string): string {
  return CATEGORY_LABELS[key] ?? key;
}

export const LINK_LABELS: Record<string, { label: string; icon: "whatsapp-logo" | "hard-drive" | "map-pin" | "link" }> = {
  WHATSAPP: { label: "WhatsApp group", icon: "whatsapp-logo" },
  DRIVE: { label: "Photo album", icon: "hard-drive" },
  MAPS: { label: "Map / meeting point", icon: "map-pin" },
  OTHER: { label: "Link", icon: "link" },
};
