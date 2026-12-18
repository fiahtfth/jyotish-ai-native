import { req } from "./api";

export type Costs = { question: number; palm: number; compatibility: number; numerology: number; combined: number };
export type Balance = { free: number; promo: number; purchased: number; test: number; total: number; paused: boolean };
export type Pack = { sku: string; name: string; credits: number; bonus: number; active: boolean };
export type Mode = "off" | "test" | "live";
export type CreditEntry = { id: number; at: string; kind: string; bucket: string; amount: number };
export type Order = { ref: string; at: string; sku: string; mode: Mode; credits: number; status: string;
  order: string | null; granted: string | null; refunded: string | null; shortfall: number;
  paise: number; paid: number | null; net: number | null };
export type Wallet = { balance: Balance; version: number; daily: number; history: CreditEntry[]; orders: Order[];
  packs: (Pack & {paise: number})[]; account: string; mode: Mode; costs: Costs };

export function inr(paise: number) {
  return (paise / 100).toLocaleString("en-IN", {style: "currency", currency: "INR",
    minimumFractionDigits: paise % 100 ? 2 : 0, maximumFractionDigits: 2});
}

export const bill = <T>(path: string, data?: unknown, session?: string) =>
  req<T>("/api/billing/" + path, {
    method: data !== undefined ? "POST" : "GET",
    body: data !== undefined ? JSON.stringify(data) : undefined,
    headers: session ? { "X-Billing-Session": session } : {}
  });

export const when = (utc: string) => new Date(utc + "Z").toLocaleString("en-IN",
  { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
