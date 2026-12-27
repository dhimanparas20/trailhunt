/** Formatting helpers (dates, money, file sizes). */

export function formatDate(value?: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export function formatDateRange(start?: string | null, end?: string | null): string {
  if (!start && !end) return "Dates to be decided";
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

export function formatMoney(amount?: string | number | null, _currency?: string): string {
  if (amount === null || amount === undefined || amount === "") return "—";
  try {
    const value = typeof amount === "string" ? Number.parseFloat(amount) : amount;
    // India-first: always the rupee, regardless of any stored currency code.
    // Paise only when there are some, so small balances never read as ₹0.
    const digits = Math.round(Math.abs(value) * 100) % 100 === 0 ? 0 : 2;
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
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

/** Experience labels shared by Profile and the host safety view. */
export const EXPERIENCE_LABELS: Record<string, string> = {
  FIRST_TIMER: "First-timer",
  BEGINNER: "Beginner (< 5 trips)",
  INTERMEDIATE: "Intermediate (5-15 trips)",
  ADVANCED: "Advanced (15+ trips)",
  EXPERT: "Expert / guide-level",
};

/* Trip kinds + trip types (treks keep the difficulty badge instead). */

export const KIND_LABELS: Record<string, string> = {
  TREK: "Trek",
  TRIP: "Trip",
};

export const TRIP_TYPES = [
  { value: "Cycling", label: "Cycling tour" },
  { value: "Road trip", label: "Road trip" },
  { value: "Recreational", label: "Recreational" },
  { value: "Adventure", label: "Adventure" },
  { value: "International", label: "International" },
  { value: "Family", label: "Family trip" },
  { value: "Other", label: "Other (write your own)" },
];

/** Safety notice shown across the site and before joining a trip. */
export const MONEY_SAFETY_NOTICE =
  "Never pay anyone in advance without verifying the host in person or over a video call. " +
  "TrailHunt is a planning tool only — it does not process payments and is not responsible for " +
  "any money exchanged between members. If a deal looks too good to be true, it is.";

export const LINK_LABELS: Record<string, { label: string; icon: "whatsapp-logo" | "hard-drive" | "map-pin" | "link" }> = {
  WHATSAPP: { label: "WhatsApp group", icon: "whatsapp-logo" },
  DRIVE: { label: "Photo album", icon: "hard-drive" },
  MAPS: { label: "Map / meeting point", icon: "map-pin" },
  OTHER: { label: "Link", icon: "link" },
};

/** The three self-ratings every fitness form asks for. */
export const FITNESS_RATINGS = [
  { key: "strength", label: "Strength" },
  { key: "endurance", label: "Endurance" },
  { key: "altitude", label: "Altitude tolerance" },
] as const;

/** States and union territories, as the API stores them. */
export const INDIAN_STATES = [
  "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat",
  "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh",
  "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab",
  "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh",
  "Uttarakhand", "West Bengal", "Andaman and Nicobar Islands", "Chandigarh",
  "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh",
  "Lakshadweep", "Puducherry",
];

/** Trips that only take one gender; "ANY" has no label on purpose. */
export const GENDER_POLICY_LABELS: Record<string, string> = { FEMALE: "Women only", MALE: "Men only" };
export const GENDER_LABELS: Record<string, string> = { MALE: "Male", FEMALE: "Female", OTHER: "Other" };
