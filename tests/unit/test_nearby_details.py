"""Behavior checks for reversible, offline report drilldowns without npm deps."""

import shutil
import subprocess
from pathlib import Path

import pytest

from codespyglass.renderers.nearby_details import NEARBY_CONTROLLER


def test_nearby_panels_restore_nodes_focus_and_native_navigation():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is optional; real-browser verification covers nearby details.")
    harness = (Path(__file__).parents[1] / "fixtures" / "nearby_dom.js").read_text()
    checks = r"""
const source=link(add('p'),'source','#finding-example');
const finding=add('details',body,'finding-example');
const nested=link(add('p',finding),'nested','#analyzer-example');
const original=add('table',body,'original-table'),head=add('thead',original),headRow=add('tr',head);
add('th',headRow,'column-name');add('th',headRow);
const originalBody=add('tbody',original),analyzer=add('tr',originalBody,'analyzer-example');
add('td',analyzer);add('td',analyzer);
const rowTable=add('table'),rowBody=add('tbody',rowTable),sourceRow=add('tr',rowBody);
add('td',sourceRow).colSpan=2;const cell=add('td',sourceRow),rowLink=link(cell,'row-source','#analyzer-example');
const originalIndex=body.childNodes.indexOf(finding);
assert(click(source).defaultPrevented,'Finding click must prevent anchor scroll');
assert(panels()===1&&finding.closest('.nearby-panel'),'Finding stays in nearby panel');
assert(document.getElementById('finding-example')===finding,'Original node and ID are retained');
assert(finding.open&&source.getAttribute('aria-expanded')==='true','Expanded state is announced');
assert(document.activeElement.classList.contains('nearby-panel'),'Panel receives focus');
click(nested);assert(panels()===2,'Related evidence nests without destroying context');
escape();assert(panels()===1&&analyzer.parentNode===originalBody,'Escape restores nested row');
assert(document.activeElement===nested,'Escape returns focus to nested link');
escape();assert(panels()===0&&document.activeElement===source,'Parent Escape returns to original link');
assert(!finding.open&&body.childNodes.indexOf(finding)===originalIndex,'Original order and collapsed state restored');
assert(!source.hasAttribute('aria-controls')&&source.getAttribute('aria-expanded')==='false','No stale panel reference');
click(rowLink);assert(panels()===1,'Row evidence opens');
const disclosure=sourceRow.parentNode.children[1];
assert(disclosure.tagName==='TR'&&disclosure.children[0].colSpan===3,'Table disclosure has valid row/cell and spans columns');
assert(analyzer.closest('table').tHead,'Moved row retains headings');
assert(body.querySelectorAll('[id]').filter(n=>n.id==='column-name').length===1,'Table headings do not duplicate IDs');
nearby.restore(analyzer);assert(panels()===0&&analyzer.parentNode===originalBody,'Programmatic restore is reversible');
click(source);click(source);assert(panels()===0&&!finding.open,'Repeated link toggles the same disclosure');
assert(!click(source,{ctrlKey:true}).defaultPrevented&&panels()===0,'Modified links retain native behavior');
assert(!click(link(add('p'),'missing','#finding-missing')).defaultPrevented,'Missing target retains fallback');
assert(!click(link(add('p'),'ordinary','#summary')).defaultPrevented,'Section link remains navigation');
click(source);const navigation=link(add('nav'),'navigation','#summary');
assert(!click(navigation).defaultPrevented&&panels()===0,'Main navigation closes panels and retains anchor');
click(source);document.activeElement=body;escape();assert(panels()===1,'Escape outside a disclosure does not change it');
nearby.closeAll();assert(panels()===0,'All original nodes restored');
const appLinks=add('nav'),actionLink=link(appLinks,'action-link','#credential-123');actionLink.setAttribute('data-nearby','');
const article=add('article',body,'credential-123'),articleDetails=add('details',article);
assert(click(actionLink).defaultPrevented&&panels()===1,'Explicit action-plan links expand despite nav container');
assert(articleDetails.open,'Action-plan finding content is expanded');
escape();assert(panels()===0&&!articleDetails.open&&article.parentNode===body,'Action-plan close restores article and collapsed state');
console.log('nearby behavior passed');
"""
    result = subprocess.run(
        [node, "-e", harness + NEARBY_CONTROLLER + checks],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    assert result.stdout.strip() == "nearby behavior passed"
