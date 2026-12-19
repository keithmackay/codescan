// Synthetic fixture: import type queries in the positions tree-sitter-typescript 0.23.2 cannot parse.
import { describe, expect, it, vi } from "vitest";

export type Clean = import("./models").Inventory;

export interface Inventory {
  id: string;
  name: string;
  quantity: number;
  tags: string[];
}

export function summarize(items: Inventory[]): string {
  let total = 0;
  for (const item of items) {
    if (item.quantity > 0 && item.tags.length > 0) {
      total += item.quantity;
    } else if (item.quantity < 0) {
      total -= 1;
    }
  }
  return `total=${total}`;
}

export function classify(item: Inventory): "empty" | "low" | "high" {
  if (item.quantity === 0) {
    return "empty";
  }
  return item.quantity < 10 ? "low" : "high";
}

export function normalizeTags(tags: string[]): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const tag of tags) {
    const key = tag.trim().toLowerCase();
    if (!key || seen.has(key)) {
      continue;
    }
    seen.add(key);
    result.push(key);
  }
  return result;
}

export function loadDocuments(raw: unknown) {
  const documents = raw as unknown as import("./models").Document[];
  return documents.filter((document) => document.id !== "");
}

export function mergeInventories(left: Inventory[], right: Inventory[]): Inventory[] {
  const byId = new Map<string, Inventory>();
  for (const item of [...left, ...right]) {
    const existing = byId.get(item.id);
    if (existing === undefined) {
      byId.set(item.id, { ...item, tags: normalizeTags(item.tags) });
    } else {
      byId.set(item.id, {
        ...existing,
        quantity: existing.quantity + item.quantity,
        tags: normalizeTags([...existing.tags, ...item.tags]),
      });
    }
  }
  return [...byId.values()];
}

export function describeInventory(items: Inventory[]): string[] {
  const lines: string[] = [];
  for (const item of items) {
    switch (classify(item)) {
      case "empty":
        lines.push(`${item.name}: none left`);
        break;
      case "low":
        lines.push(`${item.name}: running low (${item.quantity})`);
        break;
      default:
        lines.push(`${item.name}: in stock`);
    }
  }
  return lines;
}

export function paginate<T>(rows: T[], page: number, size: number): T[] {
  if (page < 1 || size < 1) {
    return [];
  }
  const start = (page - 1) * size;
  return rows.slice(start, start + size);
}

export function totalQuantity(items: Inventory[]): number {
  return items.reduce((sum, item) => sum + Math.max(item.quantity, 0), 0);
}

export function findByTag(items: Inventory[], tag: string): Inventory[] {
  const wanted = tag.trim().toLowerCase();
  return items.filter((item) => item.tags.some((candidate) => candidate === wanted));
}

vi.mock("./models", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./models")>();
  return { ...actual, fetchInventory: vi.fn() };
});

describe("summarize", () => {
  it("counts positive quantities", () => {
    expect(summarize([{ id: "a", name: "A", quantity: 2, tags: ["x"] }])).toBe("total=2");
  });

  it("ignores empty tags", () => {
    expect(summarize([{ id: "b", name: "B", quantity: 3, tags: [] }])).toBe("total=0");
  });

  it("paginates rows", () => {
    expect(paginate([1, 2, 3, 4, 5], 2, 2)).toEqual([3, 4]);
    expect(paginate([1, 2, 3], 0, 2)).toEqual([]);
  });
});
