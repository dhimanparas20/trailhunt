/**
 * Itinerary, checklist, Q&A and expenses endpoints.
 */

import { allPages, api, query, type Identity, type Page } from "./client";
/* -------------------------------- itinerary ------------------------------- */

export interface ItineraryDay {
  id: number;
  day_number: number;
  date: string | null;
  title: string;
  description: string;
  image: File | null;
  image_url: string | null;
  altitude_m: number | null;
  distance_km: string | null;
  stay: string;
  notes: string;
}

export interface ItineraryFile {
  id: number;
  title: string;
  kind: "MARKDOWN" | "PDF" | "OTHER";
  filename: string;
  size_bytes: number;
  uploaded_by_name: string;
  uploaded_at: string;
}

export function listDays(slug: string) {
  return allPages<ItineraryDay>(`/api/v1/treks/${slug}/itinerary/days/`);
}

export function createDay(slug: string, day: Omit<ItineraryDay, "id" | "image_url">) {
  return api<ItineraryDay>(`/api/v1/treks/${slug}/itinerary/days/`, { method: "POST", body: {
    ...day,
    image_url: undefined,
  } });
}

export function updateDay(slug: string, id: number, day: Record<string, unknown>, imageFile?: File) {
  if (imageFile) {
    const formData = new FormData();
    for (const [key, value] of Object.entries(day)) {
      formData.append(key, value === null ? "" : String(value));
    }
    formData.append("image", imageFile);
    return api<ItineraryDay>(`/api/v1/treks/${slug}/itinerary/days/${id}/`, { method: "PATCH", formData });
  }
  return api<ItineraryDay>(`/api/v1/treks/${slug}/itinerary/days/${id}/`, { method: "PATCH", body: day });
}

export function deleteDay(slug: string, id: number) {
  return api<void>(`/api/v1/treks/${slug}/itinerary/days/${id}/`, { method: "DELETE" });
}

export function listFiles(slug: string) {
  return allPages<ItineraryFile>(`/api/v1/treks/${slug}/itinerary/files/`);
}

export function uploadFile(slug: string, title: string, file: File) {
  const formData = new FormData();
  formData.append("title", title);
  formData.append("file", file);
  return api<ItineraryFile>(`/api/v1/treks/${slug}/itinerary/files/`, { method: "POST", formData });
}

export function deleteFile(slug: string, id: number) {
  return api<void>(`/api/v1/treks/${slug}/itinerary/files/${id}/`, { method: "DELETE" });
}

export function fetchFileContent(slug: string, id: number) {
  return api<{ filename: string; title: string; content: string }>(
    `/api/v1/treks/${slug}/itinerary/files/${id}/content/`,
  );
}

/** Members only: fetch it with downloadFile(), a plain link would be refused. */
export function fileDownloadPath(slug: string, id: number) {
  return `/api/v1/treks/${slug}/itinerary/files/${id}/download/`;
}

/* -------------------------------- checklist ------------------------------- */

export interface ChecklistItem {
  id: number;
  name: string;
  category: string;
  notes: string;
  member_specific: boolean;
  checked: boolean;
  checked_at: string | null;
}

export interface GeneralItem {
  id: number;
  name: string;
  category: string;
  quantity: string;
  notes: string;
  /** write-only on the API (user id of the assignee) */
  assigned_to: number | null;
  assigned_to_user_id: number | null;
  assigned_to_name: string;
  done: boolean;
  done_by_name: string;
  created_at: string;
}

export interface MyChecklist {
  items: ChecklistItem[];
  grouped_by?: string;
  progress: { packed: number; total: number };
  general_items: GeneralItem[];
}

export interface ChecklistGroup {
  category: string;
  items: ChecklistItem[];
  packed: number;
  total: number;
}

export type ChecklistResponse = MyChecklist & { items: ChecklistItem[] | ChecklistGroup[] };

export function getMyChecklist(slug: string, groupBy?: boolean) {
  return api<ChecklistResponse>(`/api/v1/treks/${slug}/checklist/${groupBy ? "?group_by=category" : ""}`);
}

export function toggleChecklistItem(slug: string, id: number, checked: boolean) {
  return api<{ id: number; checked: boolean; checked_at: string | null }>(
    `/api/v1/treks/${slug}/checklist/${id}/`,
    { method: "PATCH", body: { checked } },
  );
}

export function listGeneralItems(slug: string) {
  return allPages<GeneralItem>(`/api/v1/treks/${slug}/general-items/`);
}

export function createGeneralItem(slug: string, item: Record<string, unknown>) {
  return api<GeneralItem>(`/api/v1/treks/${slug}/general-items/`, { method: "POST", body: item });
}

export function updateGeneralItem(slug: string, id: number, item: Record<string, unknown>) {
  return api<GeneralItem>(`/api/v1/treks/${slug}/general-items/${id}/`, { method: "PATCH", body: item });
}

export function deleteGeneralItem(slug: string, id: number) {
  return api<void>(`/api/v1/treks/${slug}/general-items/${id}/`, { method: "DELETE" });
}

export interface PersonalItem {
  id: number;
  name: string;
  category: string;
  notes: string;
  applies_to_all: boolean;
  is_private: boolean;
  member: number | null;
  member_name: string;
  created_at: string;
}

export function listPersonalItems(slug: string) {
  return allPages<PersonalItem>(`/api/v1/treks/${slug}/personal-items/`);
}

export function createPersonalItem(slug: string, item: Record<string, unknown>) {
  return api<PersonalItem>(`/api/v1/treks/${slug}/personal-items/`, { method: "POST", body: item });
}

export function updatePersonalItem(slug: string, id: number, item: Record<string, unknown>) {
  return api<PersonalItem>(`/api/v1/treks/${slug}/personal-items/${id}/`, { method: "PATCH", body: item });
}

export function deletePersonalItem(slug: string, id: number) {
  return api<void>(`/api/v1/treks/${slug}/personal-items/${id}/`, { method: "DELETE" });
}

/** Host view: who has packed the applies-to-all templates (never private items). */
export function getChecklistProgress(slug: string) {
  return api<{
    items: {
      user_id: number;
      display_name: string;
      avatar_url: string | null;
      role: string;
      packed: number;
      total: number;
    }[];
  }>(`/api/v1/treks/${slug}/checklist/progress/`);
}

/* ------------------------------------ Q&A --------------------------------- */

export interface Reply {
  id: number;
  author: Identity;
  body: string;
  is_answer: boolean;
  reactions: { emoji: string; count: number; mine: boolean }[];
  edited: boolean;
  created_at: string;
  updated_at: string;
}

export interface Question {
  id: number;
  author: Identity;
  body: string;
  is_hidden: boolean;
  reply_policy: "MEMBERS" | "HOSTS_ONLY";
  replies: Reply[];
  reply_count: number;
  edited: boolean;
  created_at: string;
  updated_at: string;
}

export function setReplyPolicy(slug: string, questionId: number, policy: "MEMBERS" | "HOSTS_ONLY") {
  return api<Question>(`/api/v1/treks/${slug}/questions/${questionId}/`, {
    method: "PATCH",
    body: { reply_policy: policy },
  });
}

export function updateReply(slug: string, questionId: number, replyId: number, body: string) {
  return api<Reply>(`/api/v1/treks/${slug}/questions/${questionId}/replies/${replyId}/`, {
    method: "PATCH",
    body: { body },
  });
}

export function deleteReply(slug: string, questionId: number, replyId: number) {
  return api<void>(`/api/v1/treks/${slug}/questions/${questionId}/replies/${replyId}/`, {
    method: "DELETE",
  });
}

export function updateQuestion(slug: string, questionId: number, body: string) {
  return api<Question>(`/api/v1/treks/${slug}/questions/${questionId}/`, {
    method: "PATCH",
    body: { body },
  });
}

export function deleteQuestion(slug: string, questionId: number) {
  return api<void>(`/api/v1/treks/${slug}/questions/${questionId}/`, {
    method: "DELETE",
  });
}

export function listQuestions(slug: string, page = 1) {
  return api<Page<Question>>(`/api/v1/treks/${slug}/questions/${query({ page })}`);
}

export function createQuestion(slug: string, body: string) {
  return api<Question>(`/api/v1/treks/${slug}/questions/`, { method: "POST", body: { body } });
}

export function createReply(slug: string, questionId: number, body: string) {
  return api<Reply>(`/api/v1/treks/${slug}/questions/${questionId}/replies/`, {
    method: "POST",
    body: { body },
  });
}

/* --------------------------------- expenses ------------------------------- */

export interface ExpenseShareRow {
  member: Identity;
  weight: number;
  amount: string;
}

export interface ExpenseRow {
  id: number;
  paid_by: Identity;
  amount: string;
  category: string;
  description: string;
  notes: string;
  split_type: "EQUAL" | "WEIGHTS" | "EXACT";
  expense_date: string;
  shares: ExpenseShareRow[];
  created_at: string;
}

export interface BalanceRow {
  user: Identity;
  paid: string;
  owed: string;
  net: string;
}

export interface SuggestedTransfer {
  from_user_id: number;
  to_user_id: number;
  from_user: string;
  to_user: string;
  amount: string;
}

export interface Balances {
  balances: BalanceRow[];
  suggested_transfers: SuggestedTransfer[];
}

export interface SettlementRow {
  id: number;
  from_user: Identity;
  to_user: Identity;
  amount: string;
  note: string;
  created_at: string;
}

export function listExpenses(slug: string, page = 1) {
  return api<Page<ExpenseRow>>(`/api/v1/treks/${slug}/expenses/${query({ page })}`);
}

export function createExpense(slug: string, expense: Record<string, unknown>) {
  return api<ExpenseRow>(`/api/v1/treks/${slug}/expenses/`, { method: "POST", body: expense });
}

export function deleteExpense(slug: string, id: number) {
  return api<void>(`/api/v1/treks/${slug}/expenses/${id}/`, { method: "DELETE" });
}

export function updateExpense(slug: string, id: number, expense: Record<string, unknown>) {
  return api<ExpenseRow>(`/api/v1/treks/${slug}/expenses/${id}/`, {
    method: "PATCH",
    body: expense,
  });
}

export interface ExpenseStats {
  total: string;
  count: number;
  by_category: { category: string; total: string }[];
  by_date: { date: string; total: string }[];
  by_member: {
    user: { user_id: number; display_name: string; avatar_url: string | null };
    paid: string;
    owed: string;
  }[];
}

export function getExpenseStats(slug: string) {
  return api<ExpenseStats>(`/api/v1/treks/${slug}/expenses/stats/`);
}

export function getBalances(slug: string) {
  return api<Balances>(`/api/v1/treks/${slug}/expenses/balances/`);
}

export function listSettlements(slug: string) {
  return allPages<SettlementRow>(`/api/v1/treks/${slug}/settlements/`);
}

/** `from_user` is who paid, when that is not you: hosts and the person repaid may record it. */
export function createSettlement(
  slug: string,
  settlement: { to_user: number; from_user?: number; amount: string; note?: string },
) {
  return api<SettlementRow>(`/api/v1/treks/${slug}/settlements/`, { method: "POST", body: settlement });
}

export function deleteSettlement(slug: string, id: number) {
  return api<void>(`/api/v1/treks/${slug}/settlements/${id}/`, { method: "DELETE" });
}

/** Hosts only: fetch it with downloadFile(). */
export function expenseExportPath(slug: string) {
  return `/api/v1/treks/${slug}/expenses/export/`;
}
