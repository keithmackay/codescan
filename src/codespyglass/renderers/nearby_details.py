"""Move existing report evidence into nearby, reversible disclosures.

The controller uses the original DOM nodes: large tables and their event handlers
are never cloned, and IDs remain unique while the reader opens nested evidence.
"""

NEARBY_STYLE = """
.nearby-panel{clear:both;min-width:0;max-width:100%;margin:.7rem 0;padding:.7rem;border:2px solid #7b9db4;border-radius:8px;background:#f8fafc;overflow-wrap:anywhere;overflow-anchor:none;text-align:left}
.nearby-toolbar{display:flex;justify-content:space-between;align-items:start;gap:.7rem;margin-bottom:.5rem}.nearby-toolbar h3{font-size:1rem;margin:.15rem 0}
.nearby-toolbar button{flex-shrink:0;font:inherit;font-size:.85rem;padding:.4rem .65rem;border:1px solid #64748b;border-radius:5px;background:white;color:#10283f;cursor:pointer}
.nearby-toolbar button:focus-visible,.nearby-panel:focus-visible{outline:3px solid #f1a82b;outline-offset:3px}
.nearby-content{max-height:65vh;overflow:auto;overscroll-behavior:contain;min-width:0;max-width:100%;padding:.2rem;scrollbar-gutter:stable}
.priority-detail li>a[href^="#"],.priority-detail li>a[href^="https:"]{display:inline-flex;align-items:center;min-height:24px}
.nearby-content>.evidence-explorer,.nearby-content>.finding,.nearby-content>.card,.nearby-content>.section,.nearby-content>.evx-record{margin:0;box-shadow:none}
.nearby-row>td{padding:.5rem!important;background:#f8fafc}.nearby-row .nearby-panel{margin:0}
@media(max-width:700px){.evx-table .nearby-row>td{display:block;width:100%}.nearby-panel{padding:.45rem}.nearby-toolbar{gap:.4rem}.nearby-content{max-height:65vh}}
@media print{.nearby-content{max-height:none;overflow:visible}.nearby-toolbar button{display:none}}
"""

NEARBY_CONTROLLER = r"""
  const nearby = (() => {
    const entries = [];
    let serial = 0;
    const preservePosition = (source, operation) => {
      const before = source && source.isConnected ? source.getBoundingClientRect().top : null;
      operation();
      if (before !== null && source.isConnected) {
        const delta = source.getBoundingClientRect().top - before;
        if (Math.abs(delta) > 1) {
          const style = document.documentElement.style, previous = style.scrollBehavior;
          style.scrollBehavior = 'auto'; window.scrollBy(0, delta); style.scrollBehavior = previous;
        }
      }
    };
    const close = (entry, focus = false) => {
      const index = entries.indexOf(entry); if (index < 0) return;
      preservePosition(entry.trigger, () => {
        for (const child of entries.slice().reverse()) if (child !== entry && entry.panel.contains(child.panel)) close(child);
        entries.splice(entries.indexOf(entry), 1);
        entry.marker.replaceWith(entry.target);
        if (entry.disclosure) entry.disclosure.open = entry.wasOpen;
        entry.shell.remove(); entry.trigger.setAttribute('aria-expanded', 'false');
        if (entry.controls === null) entry.trigger.removeAttribute('aria-controls'); else entry.trigger.setAttribute('aria-controls', entry.controls);
        if (entry.onClose) entry.onClose();
      });
      if (focus && entry.trigger.isConnected) entry.trigger.focus({preventScroll:true});
    };
    const restore = target => { const entry = entries.find(item => item.target === target); if (entry) close(entry); };
    const closeAll = () => { for (const entry of entries.slice().reverse()) close(entry); };
    const show = (target, trigger, title, onClose) => {
      if (!target || !trigger || target.contains(trigger)) return false;
      const existing = entries.find(item => item.target === target);
      if (existing && existing.trigger === trigger) { close(existing, true); return false; }
      if (existing) close(existing);
      // Retain ancestors for a drilldown, close an earlier unrelated disclosure.
      for (const entry of entries.slice().reverse()) if (!entry.panel.contains(trigger)) close(entry);
      const panel = document.createElement('div'), toolbar = document.createElement('div'), content = document.createElement('div');
      panel.className = 'nearby-panel'; panel.id = 'nearby-panel-' + (++serial); panel.tabIndex = -1;
      const heading = text('h3', title || 'Supporting evidence'); heading.id = panel.id + '-heading';
      panel.setAttribute('role','group'); panel.setAttribute('aria-labelledby', heading.id); toolbar.className = 'nearby-toolbar'; content.className = 'nearby-content';
      const marker = document.createComment('Evidence returns here when its nearby panel closes');
      const disclosure = target instanceof HTMLDetailsElement ? target : target.tagName === 'ARTICLE' && target.firstElementChild instanceof HTMLDetailsElement ? target.firstElementChild : null;
      const entry = {target, trigger, panel, marker, shell:panel, disclosure, wasOpen:disclosure ? disclosure.open : null, controls:trigger.getAttribute('aria-controls'), onClose};
      toolbar.append(heading, button('Close panel', () => close(entry, true))); panel.append(toolbar, content);
      preservePosition(trigger, () => {
        target.before(marker);
        const row = trigger.closest('tr');
        if (row) {
          const shell = document.createElement('tr'), cell = document.createElement('td'); shell.className = 'nearby-row';
          cell.colSpan = Math.max(1, Array.from(row.cells).reduce((sum,item) => sum + item.colSpan, 0));
          cell.append(panel); shell.append(cell); row.after(shell); entry.shell = shell;
        } else {
          const anchor = trigger.closest('.evidence-shortcuts,p,li,h1,h2,h3,h4,summary') || trigger;
          if (anchor.tagName === 'LI') anchor.append(panel); else anchor.after(panel);
        }
        if (target.tagName === 'TR') {
          const table = document.createElement('table'), body = document.createElement('tbody');
          // A row remains a real table row; each column keeps its original heading.
          const originalTable = marker.parentElement && marker.parentElement.closest('table');
          if (originalTable && originalTable.tHead) {
            const head = originalTable.tHead.cloneNode(true);
            for (const node of [head,...head.querySelectorAll('[id],[aria-labelledby],[aria-describedby]')]) { node.removeAttribute('id'); node.removeAttribute('aria-labelledby'); node.removeAttribute('aria-describedby'); }
            table.append(head);
          }
          body.append(target); table.append(body); content.append(table);
        } else content.append(target);
        if (disclosure) disclosure.open = true;
        trigger.setAttribute('aria-expanded', 'true'); trigger.setAttribute('aria-controls', panel.id); entries.push(entry);
      });
      panel.focus({preventScroll:true}); return true;
    };
    document.addEventListener('keydown', event => {
      if (event.key !== 'Escape' || !entries.length) return;
      const entry = entries.slice().reverse().find(item => item.panel.contains(document.activeElement) || item.trigger === document.activeElement);
      if (entry) { event.preventDefault(); close(entry, true); }
    });
    document.addEventListener('click', event => {
      const link = event.target instanceof Element && event.target.closest('a[href^="#"]');
      if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      if ((link.closest('nav') && !link.hasAttribute('data-nearby')) || link.classList.contains('top-link')) { closeAll(); return; }
      if (link.hasAttribute('data-explorer-section') || link.getAttribute('href') === '#evidence-explorer') return;
      let id; try { id = decodeURIComponent(link.getAttribute('href').slice(1)); } catch (_) { return; }
      if (!link.hasAttribute('data-nearby') && !/^(finding-|metric-|analyzer-|advisory-|group-|priority-)/.test(id) && id !== 'known-vulnerability-results') return;
      const target = document.getElementById(id); if (!target || target.contains(link)) return;
      event.preventDefault(); show(target, link, link.textContent.trim() || 'Supporting evidence');
    });
    return {show, restore, closeAll};
  })();
"""


def render_nearby_details_script() -> str:
    """Enable nearby drilldowns on standalone pages without the JSON browser."""
    return (
        '<script id="codespyglass-nearby-controller">(() => {\n'
        "const text=(tag,value)=>{const n=document.createElement(tag);n.textContent=String(value);return n;};\n"
        "const button=(value,action)=>{const n=text('button',value);n.type='button';n.addEventListener('click',action);return n;};\n"
        + NEARBY_CONTROLLER
        + "\n})();</script>"
    )
