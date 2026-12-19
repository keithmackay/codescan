// Synthetic fixture: an import type as a generic argument, and a bare ampersand in JSX text.
import { useMemo, useState } from "react";

interface Row {
  id: string;
  label: string;
  done: boolean;
}

function useLiveQuery<T>(query: () => T): T {
  return query();
}

export function formatLabel(row: Row): string {
  if (row.done) {
    return `${row.label} (done)`;
  }
  return row.label.length > 20 ? `${row.label.slice(0, 20)}...` : row.label;
}

export function sortRows(rows: Row[]): Row[] {
  return [...rows].sort((left, right) => {
    if (left.done !== right.done) {
      return left.done ? 1 : -1;
    }
    return left.label.localeCompare(right.label);
  });
}

export function countOpen(rows: Row[]): number {
  let open = 0;
  for (const row of rows) {
    if (!row.done) {
      open += 1;
    }
  }
  return open;
}

export function filterRows(rows: Row[], text: string, showDone: boolean): Row[] {
  const needle = text.trim().toLowerCase();
  return rows.filter((row) => {
    if (!showDone && row.done) {
      return false;
    }
    return needle === "" || row.label.toLowerCase().includes(needle);
  });
}

export function groupRows(rows: Row[]): Record<"open" | "done", Row[]> {
  const groups: Record<"open" | "done", Row[]> = { open: [], done: [] };
  for (const row of rows) {
    if (row.done) {
      groups.done.push(row);
    } else {
      groups.open.push(row);
    }
  }
  return groups;
}

export function RunList() {
  const runs = useLiveQuery<import("./models").Run[]>(() => []);
  return <ul>{runs.map((run) => <li key={run.id}>{run.id}</li>)}</ul>;
}

export function Header() {
  return <h4>Search & Filters</h4>;
}

export function Toolbar({ rows }: { rows: Row[] }) {
  const [text, setText] = useState("");
  const [showDone, setShowDone] = useState(false);
  const visible = useMemo(() => sortRows(filterRows(rows, text, showDone)), [rows, text, showDone]);
  return (
    <div>
      <input value={text} onChange={(event) => setText(event.target.value)} />
      <label>
        <input type="checkbox" checked={showDone} onChange={() => setShowDone(!showDone)} />
        Show completed
      </label>
      <p>{countOpen(visible)} open</p>
      <ul>
        {visible.map((row) => (
          <li key={row.id}>{formatLabel(row)}</li>
        ))}
      </ul>
    </div>
  );
}
