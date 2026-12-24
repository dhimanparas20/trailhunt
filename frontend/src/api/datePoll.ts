/** Date poll for trips whose dates are still to be decided. */

import { api } from "./client";

export interface DateOption {
  id: number;
  start_date: string;
  end_date: string;
  votes: number;
  voted: boolean;
  voters: string[];
}

export interface DatePoll {
  items: DateOption[];
  can_manage: boolean;
}

const base = (slug: string) => `/api/v1/treks/${slug}/date-options/`;

export const getDatePoll = (slug: string) => api<DatePoll>(base(slug));
export const addDateOption = (slug: string, start_date: string, end_date: string) =>
  api<DatePoll>(base(slug), { method: "POST", body: { start_date, end_date } });
export const voteDateOption = (slug: string, id: number) => api<DatePoll>(`${base(slug)}${id}/vote/`, { method: "POST" });
export const chooseDateOption = (slug: string, id: number) =>
  api<DatePoll>(`${base(slug)}${id}/choose/`, { method: "POST" });
export const deleteDateOption = (slug: string, id: number) => api(`${base(slug)}${id}/`, { method: "DELETE" });
