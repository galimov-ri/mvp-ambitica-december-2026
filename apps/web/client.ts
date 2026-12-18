import type { components } from "./schema";
export type Chat = components["schemas"]["Chat"];
export type Line = components["schemas"]["Line"];
export type Plan = components["schemas"]["Plan"];
export type HistoryItem = {
  id: string;
  title: string;
  created: string;
  version: number;
};
export type Config = {
  demo: boolean;
  ai: string;
  catalog: { geography: string[]; snapshot: string; offers: number };
};
export const example =
  "Санкт-Петербург, февраль 2027, 4 недели. Бюджет до 500 000 ₽. Подбери статику и digital.";
export const money = (n: string | null | undefined) =>
  n == null ? "Уточнить" : Number(n).toLocaleString("ru-RU") + " ₽";
export const num = (n: number | null) =>
  n == null ? "—" : n.toLocaleString("ru-RU");
export const uuid = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(16)), (v) =>
    v.toString(16).padStart(2, "0"),
  ).join("");
let token = "";
export function login(key: string) {
  token = key;
}
export async function request<T>(path: string, body?: unknown): Promise<T> {
  const headers = new Headers();
  if (token) headers.set("Authorization", "Bearer " + token);
  if (body && !(body instanceof FormData))
    headers.set("Content-Type", "application/json");
  const resp = await fetch("/v1/" + path, {
    headers,
    method: body ? "POST" : "GET",
    body: body instanceof FormData ? body : JSON.stringify(body),
  });
  if (!resp.ok)
    throw new Error(
      (await resp.json().catch(() => null))?.detail ||
        "Сервер недоступен. Повторите попытку.",
    );
  return path.endsWith(".xlsx") ? (resp.blob() as Promise<T>) : resp.json();
}
export async function download(plan: Pick<Plan, "id" | "number">) {
  const file = await request<Blob>("revisions/" + plan.id + "/estimate.xlsx");
  const anchor = document.createElement("a");
  anchor.href = URL.createObjectURL(file);
  anchor.download = "Амбитика-v" + plan.number + ".xlsx";
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(anchor.href), 30000);
}
