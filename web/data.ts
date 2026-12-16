export type Box = [number, number, number, number];
export type Cell = {
  raw: string;
  value: string | number | null;
  page: number;
  box: Box | null;
  state: string;
  method: string;
};
export type Line = Record<string, Cell>;
export type Doc = {
  vendor: Cell;
  number: Cell;
  date: Cell;
  total: Cell;
  currency: Cell;
  lines: Line[];
  pages: { width: number; height: number; rotation: number; engine: string }[];
};
export type Issue = {
  reason: string;
  path: string;
  expected?: number | string;
  actual?: number | string;
  delta?: number;
};
export type Row = {
  id: string;
  filename: string;
  mime: string;
  processing: string;
  decision: string;
  training: boolean;
  version: number;
  attempt: number;
  error?: string;
  number?: string;
  date?: string;
  vendor?: string;
  total?: number;
  issues?: Issue[];
  calculated?: number;
  tariff?: string;
  prices?: number[];
};
export type Full = Row & {
  doc: Doc;
  other?: { id: string; current_data: Doc; filename: string };
  events: {
    action: string;
    at: string;
    actor: string;
    detail: {
      path?: string;
      reason?: string;
      filename?: string;
      attempt?: number;
      old?: number | string;
      new?: number | string;
    };
  }[];
};
export const names: Record<string, string> = {
  vendor: "Поставщик",
  number: "Номер",
  date: "Дата",
  currency: "Валюта",
  price: "Цена",
  name: "Наименование",
  code: "Код",
  amount: "Сумма",
  qty: "Кол-во",
  total: "Итог",
};
export const decisions: Record<string, string> = {
  approved: "В реестре",
  duplicate: "Повтор",
  rejected: "Отклонён",
  clarify: "На уточнении",
};
export const processing: Record<string, string> = {
  queued: "В очереди",
  running: "Распознаётся",
  failed: "Ошибка",
};
export const status = (r: Row) =>
  processing[r.processing] ||
  decisions[r.decision] ||
  (r.issues?.length ? "Нужна проверка" : "К подтверждению");
export const rub = (n?: number | null, unit = true) =>
  n == null
    ? "—"
    : Math.abs(Math.trunc(n / 100))
        .toString()
        .replace(/\B(?=(\d{3})+(?!\d))/g, " ")
        .replace(/^/, n < 0 ? "−" : "") +
      (n % 100 ? "," + String(Math.abs(n % 100)).padStart(2, "0") : "") +
      (unit ? " ₽" : "");
export const date = (v?: string) =>
  v ? v.split("-").reverse().join(".") : "—";
export const key = (p: string) => p.split(".").at(-1)!;
export const cell = (d: Doc, p: string): Cell =>
  p.startsWith("lines.") ? d.lines[+p.split(".")[1]][key(p)] : d[p as "vendor"];
export function display(p: string, v?: string | number | null, unit = true) {
  if (v == null) return "—";
  if (["total", "price", "amount"].includes(key(p))) return rub(+v, unit);
  return key(p) === "date" ? date(String(v)) : String(v);
}
export async function api<T>(
  url: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch("/api/" + url, {
    cache: "no-store",
    ...options,
  });
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({}))).detail;
    throw Error(
      typeof detail === "string"
        ? detail
        : "Ошибка запроса · " + response.status,
    );
  }
  return response.json();
}
export const detailUrl = (id: string) => "documents/" + id;
