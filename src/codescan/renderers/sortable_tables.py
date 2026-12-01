"""Offline progressive enhancement for sortable composition report tables."""

SORTABLE_TABLE_STYLE = """
table[data-sortable] .sys-sort-button{display:inline-flex;align-items:center;gap:.35rem;max-width:100%;padding:.25rem .1rem;border:0;border-radius:3px;background:none;color:inherit;font:inherit;font-weight:700;text-align:left;cursor:pointer}
table[data-sortable] .sys-sort-button:disabled{opacity:1;color:inherit;cursor:default}
table[data-sortable] .sys-sort-button:not(:disabled):hover{text-decoration:underline;text-underline-offset:3px}
table[data-sortable] .sys-sort-button:focus-visible{outline:3px solid #f1a82b;outline-offset:3px}
table[data-sortable] .sys-sort-indicator{display:inline-block;flex:0 0 1em;font-size:.75em;text-align:center;line-height:1.2}
"""

_CONTROLLER = r"""
(() => {
  'use strict';
  const decimal = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;
  const groupedDecimal = /^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?$/;
  const compareText = (a,b) => a < b ? -1 : a > b ? 1 : 0;
  document.querySelectorAll('table[data-sortable]').forEach(table => {
    if (table.getAttribute('data-sort-initialized') === 'true') return;
    const cells = Array.from(table.tHead && table.tHead.rows[0] ? table.tHead.rows[0].cells : []);
    const headers = cells.map((cell,index) => {
      const type = cell.getAttribute('data-sort-type');
      const button = cell.querySelector('button.sys-sort-button');
      if (!button || !['number','text'].includes(type)) return null;
      const indicator = button.querySelector('.sys-sort-indicator');
      const label = Array.from(button.childNodes).filter(node => node !== indicator).map(node => node.textContent || '').join('').trim() || `Column ${index + 1}`;
      return {cell,index,type,button,indicator,label};
    });
    if (!headers.some(Boolean)) return;
    table.setAttribute('data-sort-initialized','true');
    const originalIndex = new WeakMap(); let nextIndex = 0;
    const bodies = Array.from(table.tBodies);
    bodies.forEach(body => Array.from(body.rows).forEach(row => originalIndex.set(row,nextIndex++)));
    const rawDefault = table.getAttribute('data-default-sort') || '';
    let active = /^(?:0|[1-9]\d*)$/.test(rawDefault) && headers[Number(rawDefault)] ? Number(rawDefault) : -1;
    let direction = 'descending';
    const updateHeaders = () => {
      headers.forEach(header => {
        if (!header) return;
        const current = header.index === active;
        if (current) header.cell.setAttribute('aria-sort',direction);
        else header.cell.removeAttribute('aria-sort');
        const next = current && direction === 'ascending' ? 'descending' : 'ascending';
        header.button.setAttribute('aria-label',`${header.label}, sort ${next}`);
        header.button.disabled = false;
        if (header.indicator) {
          header.indicator.setAttribute('aria-hidden','true');
          header.indicator.textContent = current ? direction === 'ascending' ? '▲' : '▼' : '↕';
        }
      });
    };
    const key = (row,column,type) => {
      const cell = row.cells[column];
      if (!cell) return {missing:true,value:type === 'number' ? 0 : ''};
      const hasRaw = cell.hasAttribute('data-sort-value');
      let value = String(hasRaw ? cell.getAttribute('data-sort-value') : cell.textContent || '').trim();
      if (!value) return {missing:true,value:type === 'number' ? 0 : ''};
      if (type === 'text') return {missing:false,value:value.toLowerCase()};
      // Explicit values are authoritative. Legacy display-only cells may have
      // conventional thousands separators or a trailing percentage sign.
      if (!hasRaw) {
        if (groupedDecimal.test(value)) value = value.replace(/,/g,'');
        if (value.endsWith('%')) value = value.slice(0,-1).trim();
      }
      const numeric = decimal.test(value) ? Number(value) : NaN;
      return {missing:!Number.isFinite(numeric),value:Number.isFinite(numeric) ? numeric : 0};
    };
    const sortRows = () => {
      const header = headers[active];
      if (!header) { updateHeaders(); return; }
      bodies.forEach(body => {
        const rows = Array.from(body.rows);
        const sortable = rows.filter(row => !(row.cells.length === 1 && row.cells[0].colSpan > 1));
        sortable.forEach(row => { if (!originalIndex.has(row)) originalIndex.set(row,nextIndex++); });
        const keys = new Map(sortable.map(row => [row,key(row,active,header.type)]));
        sortable.sort((a,b) => {
          const left = keys.get(a), right = keys.get(b);
          if (left.missing !== right.missing) return left.missing ? 1 : -1;
          const order = left.missing ? 0 : header.type === 'number' ? left.value - right.value : compareText(left.value,right.value);
          return (direction === 'ascending' ? order : -order) || originalIndex.get(a) - originalIndex.get(b);
        });
        let index = 0;
        // Reuse existing rows, preserving links, event listeners and disclosure
        // state. Non-data colspan messages retain their original row slots.
        rows.forEach(row => body.appendChild(row.cells.length === 1 && row.cells[0].colSpan > 1 ? row : sortable[index++]));
      });
      updateHeaders();
    };
    headers.forEach(header => {
      if (!header) return;
      header.button.addEventListener('click',() => {
        direction = active === header.index && direction === 'ascending' ? 'descending' : 'ascending';
        active = header.index;
        sortRows();
      });
    });
    sortRows();
  });
})();
"""


def render_sortable_tables_script() -> str:
    """Return one inline controller; headers keep their server order without JS."""
    return "<script>" + _CONTROLLER + "</script>"
