/** Public-page audits only. Python owns consent, DNS/IP pinning and process limits. */
import { readFile, mkdtemp, rm, lstat } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, isAbsolute } from 'node:path';
import { pathToFileURL } from 'node:url';
import { isIP } from 'node:net';

export const LIMITS = Object.freeze({ inputBytes: 16384, outputBytes: 512 * 1024, findings: 100, selectors: 5, text: 500, toolMs: 55000, checksPerElement: 8, detailItems: 5, detailUrl: 300, detailSelector: 300, detailHtml: 200, detailSummary: 400, displayValue: 80 });
export const VERSIONS = Object.freeze({ playwright: '1.65.2', lighthouse: '13.7.0', axe: '4.14.1' });
export const CHROMIUM = Object.freeze({ revision: '1255', version: '159.0.8154.6' });
const TOOLS = new Set(['lighthouse', 'axe']);
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'];
const COMMON_LIMITATIONS = ['One unauthenticated page and device profile only; results are automated checks, not a usability or accessibility certification.', 'A fresh temporary browser profile is used. No saved user cookies, login, extensions or browser profile are loaded.', 'Page traffic is configured through the public-target proxy. This is not OS-level egress containment; encrypted proxy tunnels do not expose inner HTTP paths to the proxy.'];

export class ConfigError extends Error {}
export function resourceUrlAllowed(value, { initial = false } = {}) {
  if (typeof value !== 'string' || value.length > 4096 || /[\u0000-\u0020\u007f\\]/.test(value)) return false;
  let url;
  try { url = new URL(value); } catch { return false; }
  if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password || (initial && url.search)) return false;
  if (url.port && url.port !== (url.protocol === 'https:' ? '443' : '80')) return false;
  const host = url.hostname.replace(/^\[|\]$/g, '').toLowerCase().replace(/\.$/, '');
  if (!host || host === 'localhost' || /\.(localhost|local|internal|invalid|test|onion|home\.arpa)$/.test(host)) return false;
  if (isIP(host) === 6) return false; // Conservative literal policy; public IPv6 domains still work through the proxy.
  if (isIP(host) === 4) {
    const [a,b,c] = host.split('.').map(Number);
    if ([0,10,127].includes(a) || a >= 224 || (a === 100 && b >= 64 && b <= 127) || (a === 169 && b === 254) || (a === 172 && b >= 16 && b <= 31) || (a === 192 && (b === 168 || b === 0)) || (a === 198 && (b === 18 || b === 19 || (b === 51 && c === 100))) || (a === 203 && b === 0 && c === 113)) return false;
  } else if (!host.includes('.')) return false;
  return true; // DNS answers and every actual outbound connection are validated/pinned by Python.
}

export function validateConfig(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value) || Object.keys(value).some(key => !['url','tools','device','proxy_server','browser_executable_path','finding_detail'].includes(key))) throw new ConfigError('Invalid website audit configuration.');
  if (value.finding_detail !== undefined && typeof value.finding_detail !== 'boolean') throw new ConfigError('finding_detail must be true or false.');
  if (!resourceUrlAllowed(value.url, { initial: true })) throw new ConfigError('Use an HTTP(S) public-page URL without credentials, a query or a custom port.');
  if (!Array.isArray(value.tools) || !value.tools.length || value.tools.length > 2 || value.tools.some(tool => !TOOLS.has(tool)) || new Set(value.tools).size !== value.tools.length) throw new ConfigError('Choose lighthouse, axe, or both.');
  if (!['mobile','desktop'].includes(value.device)) throw new ConfigError('Choose mobile or desktop.');
  let proxy;
  try { proxy = new URL(value.proxy_server); } catch { throw new ConfigError('A CodeSpyglass loopback public-target proxy is required.'); }
  if (proxy.protocol !== 'http:' || proxy.hostname !== '127.0.0.1' || !proxy.port || proxy.username || proxy.password || proxy.pathname !== '/' || proxy.search || proxy.hash) throw new ConfigError('A CodeSpyglass loopback public-target proxy is required.');
  if (value.browser_executable_path !== undefined && (typeof value.browser_executable_path !== 'string' || !isAbsolute(value.browser_executable_path) || /[\u0000-\u001f\u007f]/.test(value.browser_executable_path))) throw new ConfigError('The optional browser executable must be an absolute local path.');
  const url = new URL(value.url); url.hash = '';
  return { url: url.href, tools: [...value.tools], device: value.device, proxy_server: proxy.origin, finding_detail: value.finding_detail === true, ...(value.browser_executable_path ? { browser_executable_path: value.browser_executable_path } : {}) };
}

export function browserOptions(config) {
  return {
    headless: true, chromiumSandbox: true, acceptDownloads: false, serviceWorkers: 'block',
    ...(config.browser_executable_path ? { executablePath: config.browser_executable_path } : { channel: 'chromium' }),
    proxy: { server: config.proxy_server, bypass: '<-loopback>' },
    viewport: config.device === 'mobile' ? { width: 390, height: 844 } : { width: 1365, height: 900 },
    isMobile: config.device === 'mobile', hasTouch: config.device === 'mobile',
    timeout: 20000,
    args: ['--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1', '--proxy-bypass-list=<-loopback>', '--disable-quic', '--force-webrtc-ip-handling-policy=disable_non_proxied_udp', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1', '--disable-background-networking', '--disable-component-update', '--disable-domain-reliability', '--disable-sync', '--disable-extensions', '--no-first-run'],
  };
}

function boundedText(value, limit = LIMITS.text) {
  return typeof value === 'string' ? value.replace(/<[^>]*>/g, '').replace(/https?:\/\/[^\s)\]]+/gi, '[link]').replace(/[\w.!#$%&'*+/=?^`{|}~-]+@[\w.-]+\.[a-z]{2,}/gi, '[email]').replace(/[\u0000-\u001f\u007f]/g, ' ').slice(0, limit) : '';
}
function ruleId(value) { return typeof value === 'string' && /^[a-z0-9][a-z0-9-]{0,100}$/.test(value) ? value : 'unidentified-rule'; }
function helpUrl(value) {
  try { const url = new URL(value); if (url.protocol === 'https:' && ['dequeuniversity.com','developer.chrome.com','web.dev'].includes(url.hostname) && !url.username && !url.password) {url.search='';url.hash='';return url.href.slice(0,400);} } catch {}
  return null;
}
/** Structural hints intentionally omit IDs, class names and attribute values. */
export function selectorHint(value) {
  if (Array.isArray(value)) return value.slice(0,4).map(selectorHint).filter(Boolean).join(' > ').slice(0,160);
  if (typeof value !== 'string') return '';
  const structural=value.replace(/\[[^\]]*\]/g, '[attribute]').replace(/#[\w\u0080-\uffff-]+/g, '[id]').replace(/\.[\w\u0080-\uffff-]+/g, '[class]').replace(/:[a-z-]+\([^)]*\)/gi, match => /^:nth-(?:child|of-type)\(\d+\)$/i.test(match) ? match : '').replace(/[^a-zA-Z0-9\[\]:()>+*~\s-]/g, '');
  const vocabulary=new Set('html body main header footer nav section article aside div span p a button input select option textarea label form fieldset legend img svg path canvas table caption thead tbody tr th td ul ol li h1 h2 h3 h4 h5 h6 iframe video audio source picture details summary dialog search slot attribute id class nth-child nth-of-type'.split(' '));
  return structural.replace(/[a-zA-Z_][\w-]*/g,word=>vocabulary.has(word.toLowerCase())?word.toLowerCase():'element').slice(0,160);
}
function safeCount(value) { return Number.isSafeInteger(value) && value >= 0 ? value : 0; }

// "Why this was flagged" (default mode): numbers, fixed units, fixed thresholds and
// fixed check vocabulary only. No page text, URLs or attribute values.

// Lighthouse 13.7.0 metric scoring control points: a value at or below p10 scores 0.9
// ("good"). Copied from lighthouse/core/audits/metrics/*.js (options.scoring.p10).
export const LIGHTHOUSE_THRESHOLDS = Object.freeze({
  'first-contentful-paint': Object.freeze({mobile:1800,desktop:934,unit:'ms'}),
  'largest-contentful-paint': Object.freeze({mobile:2500,desktop:1200,unit:'ms'}),
  'speed-index': Object.freeze({mobile:3387,desktop:1311,unit:'ms'}),
  'total-blocking-time': Object.freeze({mobile:200,desktop:150,unit:'ms'}),
  'cumulative-layout-shift': Object.freeze({mobile:0.1,desktop:0.1,unit:'unitless'}),
});
const THRESHOLD_SOURCE = 'Lighthouse 13.7.0 metric scoring: values at or below this point score 0.9 (good)';
const THRESHOLD_URL = 'https://developer.chrome.com/docs/lighthouse/performance/performance-scoring';
const NUMERIC_UNITS = Object.freeze({millisecond:'ms',unitless:'unitless',byte:'bytes',element:'elements'});
const METRIC_SAVINGS = ['FCP','LCP','TBT','CLS','INP'];
const NUM = '\\d{1,3}(?:,\\d{3})+(?:\\.\\d+)?|\\d{1,12}(?:\\.\\d+)?';
const COUNTED = 'cookies?|errors?|failure reasons?|forms? missing annotations|insecure requests?|links?|user timings?|warnings?|animated elements?|long tasks?|elements?|layout shifts?|requests?|resources?';
// Lighthouse en-US displayValue templates only; anything else is rebuilt from numbers.
const DISPLAY_PATTERNS = [
  new RegExp(`^(?:${NUM})(?: (?:ms|s|KiB|MiB|B|%))?$`),
  new RegExp(`^(?:Est savings of|Total size was|Root document took) (?:${NUM}) (?:KiB|MiB|ms|s)$`),
  new RegExp(`^(?:${NUM}) (?:${COUNTED})(?: found)?$`),
  /^Failed with HTTP status \d{3}$/,
];
function finiteNumber(value) { return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= Number.MAX_SAFE_INTEGER ? value : null; }
function roundTo(value, places) { const factor=10**places; return Math.round(value*factor)/factor; }
function formatValue(value, unit) {
  if (value === null) return null;
  if (unit === 'ms') return value >= 1000 ? `${roundTo(value/1000,1).toFixed(1)} s` : `${Math.round(value).toLocaleString('en-US')} ms`;
  if (unit === 'bytes') return `${Math.round(value/1024).toLocaleString('en-US')} KiB`;
  if (unit === 'unitless') return String(roundTo(value,3));
  if (unit === 'elements') return `${Math.round(value).toLocaleString('en-US')} elements`;
  return null;
}
export function safeDisplayValue(value) {
  if (typeof value !== 'string' || value.length > LIMITS.displayValue) return null;
  const normalized=value.replace(/[\u00a0\u202f]/g,' ').trim();
  return DISPLAY_PATTERNS.some(pattern=>pattern.test(normalized)) ? normalized : null;
}
/** Measured value, threshold and savings for one Lighthouse audit, or null. */
export function lighthouseMeasurement(audit, device='mobile') {
  if (!audit || typeof audit !== 'object') return null;
  const unit=NUMERIC_UNITS[audit.numericUnit] ?? null, value=unit?finiteNumber(audit.numericValue):null;
  const display=safeDisplayValue(audit.displayValue) ?? formatValue(value,unit);
  const known=LIGHTHOUSE_THRESHOLDS[audit.id], profile=device==='desktop'?'desktop':'mobile';
  const threshold=known && value!==null && known.unit===unit ? {good_at_most:known[profile],unit:known.unit,display:formatValue(known[profile],known.unit),device:profile,source:THRESHOLD_SOURCE,source_url:THRESHOLD_URL} : null;
  const savingsMs=finiteNumber(audit.details?.overallSavingsMs), savingsBytes=finiteNumber(audit.details?.overallSavingsBytes);
  const metricSavings={};
  if (audit.metricSavings && typeof audit.metricSavings === 'object') for (const key of METRIC_SAVINGS) { const saved=finiteNumber(audit.metricSavings[key]); if (saved) metricSavings[key]=roundTo(saved,3); }
  const result={value:value===null?null:roundTo(value,3),unit:value===null?null:unit,display_value:display,threshold,savings_ms:savingsMs&&roundTo(savingsMs,1),savings_bytes:savingsBytes&&Math.round(savingsBytes),...(Object.keys(metricSavings).length?{metric_savings:metricSavings}:{})};
  return result.value===null && !display && !result.savings_ms && !result.savings_bytes && !result.metric_savings ? null : result;
}

// axe-core 4.14.1 check ids with short fixed explanations, based on the check failure
// messages in axe-core/locales/_template.json with data placeholders removed (reviewed
// 2026-12-19). Unknown check ids are reported by id only; axe's own messages are never
// copied because they can interpolate page data (colors, text, attribute values).
export const AXE_CHECKS = Object.freeze({
  'abstractrole': "Abstract ARIA roles cannot be used directly.",
  'aria-allowed-attr-elm': "An ARIA attribute is not allowed on this element.",
  'aria-allowed-attr': "An ARIA attribute is not allowed on this element role.",
  'aria-allowed-role': "The ARIA role is not allowed for this element.",
  'aria-busy': "Element uses aria-busy=\"true\" while showing a loader.",
  'aria-conditional-attr': "aria-checked does not match the real checkbox state.",
  'aria-errormessage': "aria-errormessage must reference a message that is announced (for example with aria-live or aria-describedby).",
  'aria-hidden-body': "aria-hidden=true should not be present on the document body.",
  'aria-level': "aria-level is not valid here.",
  'aria-no-deprecated-attr': "A deprecated ARIA attribute is used.",
  'aria-prohibited-attr': "ARIA attributes are used that the element role prohibits.",
  'aria-required-attr': "A required ARIA attribute is not present.",
  'aria-required-children': "A required ARIA child role is not present.",
  'aria-required-parent': "A required ARIA parent role is not present.",
  'aria-roledescription': "Give the element a role that supports aria-roledescription.",
  'aria-unsupported-attr': "An ARIA attribute is not widely supported by assistive technologies.",
  'aria-valid-attr-value': "An ARIA attribute has an invalid value.",
  'aria-valid-attr': "An ARIA attribute name is invalid.",
  'braille-label-equivalent': "aria-braillelabel is used on an element with no accessible text.",
  'braille-roledescription-equivalent': "aria-brailleroledescription is used on an element with no aria-roledescription.",
  'deprecatedrole': "The role used is deprecated.",
  'fallbackrole': "Use only one role value, since fallback roles are not supported in older browsers.",
  'has-global-aria-attribute': "Element does not have global ARIA attribute.",
  'has-widget-role': "Element does not have a widget role.",
  'invalidrole': "The role is not one of the valid ARIA roles.",
  'is-element-focusable': "Element is not focusable.",
  'no-implicit-explicit-label': "The element has no implicit or explicit label.",
  'unsupportedrole': "The role used is not widely supported by assistive technologies.",
  'valid-scrollable-semantics': "Element has invalid semantics for an element in the focus order.",
  'color-contrast-enhanced': "Text has insufficient color contrast against its background (enhanced level).",
  'color-contrast': "Text has insufficient color contrast against its background.",
  'link-in-text-block-style': "The link has no styling (such as underline) to distinguish it from the surrounding text.",
  'link-in-text-block': "The link has insufficient color contrast with the surrounding text.",
  'autocomplete-appropriate': "The autocomplete value is inappropriate for this type of input.",
  'autocomplete-valid': "The autocomplete attribute is incorrectly formatted.",
  'accesskeys': "Document has multiple elements with the same accesskey.",
  'focusable-content': "Element should have focusable content.",
  'focusable-disabled': "Focusable content should be disabled, be removed from the DOM, or not be hidden with aria-hidden.",
  'focusable-element': "Element should be focusable.",
  'focusable-modal-open': "Focusable content outside an open modal is not disabled.",
  'focusable-no-name': "Element is in tab order and does not have accessible text.",
  'focusable-not-tabbable': "Focusable content should have tabindex=\"-1\", be removed from the DOM, or not be hidden with aria-hidden.",
  'frame-focusable-content': "Element has focusable descendants.",
  'landmark-is-top-level': "The landmark is contained in another landmark.",
  'no-focusable-content': "Element has focusable descendants. Move them outside of the element, or remove them.",
  'page-has-heading-one': "Page must have a level-one heading.",
  'page-has-main': "Document does not have a main landmark.",
  'page-no-duplicate-banner': "Document has more than one banner landmark.",
  'page-no-duplicate-contentinfo': "Document has more than one contentinfo landmark.",
  'page-no-duplicate-main': "Document has more than one main landmark.",
  'tabindex': "Element has a tabindex greater than 0.",
  'alt-space-value': "Element has an alt attribute containing only a space character, which is not ignored by all screen readers.",
  'duplicate-img-label': "Element contains <img> element with alt text that duplicates existing text.",
  'explicit-label': "Element does not have an explicit <label>.",
  'help-same-as-label': "Help text (title or aria-describedby) text is the same as the label text.",
  'hidden-explicit-label': "Form element has explicit <label> that is hidden.",
  'implicit-label': "Element does not have an implicit (wrapped) <label>.",
  'label-content-name-mismatch': "Text inside the element is not included in the accessible name.",
  'multiple-label': "The form field has multiple label elements.",
  'title-only': "Only title used to generate label for form element.",
  'landmark-is-unique': "The landmark must have a unique aria-label, aria-labelledby, or title to make landmarks distinguishable.",
  'has-lang': "The xml:lang attribute is not valid on HTML pages, use the lang attribute.",
  'valid-lang': "Value of lang attribute not included in the list of valid languages.",
  'xml-lang-mismatch': "Lang and xml:lang attributes do not have the same base language.",
  'dlitem': "Description list item does not have a <dl> parent element.",
  'listitem': "The list item does not have a ul or ol parent element.",
  'only-dlitems': "The dl element has direct children that are not allowed.",
  'only-listitems': "The list element has direct children that are not allowed.",
  'structured-dlitems': "When not empty, element does not have at least one <dt> element followed by at least one <dd> element.",
  'caption': "The media element has no captions track.",
  'frame-tested': "The iframe could not be tested with axe-core.",
  'no-autoplay-audio': "<video> or <audio> outputs audio for more than allowed duration and does not have a controls mechanism.",
  'css-orientation-lock': "CSS Orientation lock is applied, and makes display inoperable.",
  'meta-viewport-large': "<meta> tag limits zooming on mobile devices.",
  'meta-viewport': "The viewport meta tag disables zooming on mobile devices.",
  'target-offset': "The target has insufficient space to its closest neighbors.",
  'target-size': "The target is smaller than the minimum size.",
  'header-present': "Page does not have a heading.",
  'heading-order': "Heading order invalid.",
  'identical-links-same-purpose': "Links with the same accessible name may serve different purposes.",
  'internal-link-present': "No valid skip link found.",
  'landmark': "Page does not have a landmark region.",
  'meta-refresh-no-exceptions': "<meta> tag forces timed refresh of page.",
  'meta-refresh': "<meta> tag forces timed refresh of page (less than 20 hours).",
  'p-as-heading': "Heading elements should be used instead of styled <p> elements.",
  'region': "Some page content is not contained by landmarks.",
  'skip-link': "No skip link target.",
  'unique-frame-title': "Element's title attribute is not unique.",
  'duplicate-id-active': "The document has active elements with the same id attribute.",
  'duplicate-id-aria': "The document has multiple elements referenced by ARIA with the same id attribute.",
  'duplicate-id': "The document has multiple static elements with the same id attribute.",
  'aria-label': "aria-label attribute does not exist or is empty.",
  'aria-labelledby': "aria-labelledby attribute does not exist, references elements that do not exist or references elements that are empty.",
  'avoid-inline-spacing': "An inline style uses !important for text spacing, which users cannot override.",
  'button-has-visible-text': "Element does not have inner text that is visible to screen readers.",
  'doc-has-title': "Document does not have a non-empty <title> element.",
  'error-occurred': "axe-core could not complete this check.",
  'exists': "The element is present.",
  'has-alt': "Element does not have an alt attribute.",
  'has-visible-text': "Element does not have text that is visible to screen readers.",
  'important-letter-spacing': "Inline letter-spacing uses !important or is below the minimum.",
  'important-line-height': "Inline line-height uses !important or is below the minimum.",
  'important-word-spacing': "Inline word-spacing uses !important or is below the minimum.",
  'is-on-screen': "Element is visible.",
  'non-empty-alt': "Element has no alt attribute.",
  'non-empty-if-present': "Element has a value attribute and the value attribute is empty.",
  'non-empty-placeholder': "Element has no placeholder attribute.",
  'non-empty-title': "Element has no title attribute.",
  'non-empty-value': "Element has no value attribute.",
  'presentational-role': "Element's default semantics were not overridden with role=\"none\" or role=\"presentation\".",
  'role-none': "Element's default semantics were not overridden with role=\"none\".",
  'role-presentation': "Element's default semantics were not overridden with role=\"presentation\".",
  'svg-non-empty-title': "Element has no child that is a title.",
  'caption-faked': "The first child of the table should be a caption instead of a table cell.",
  'html5-scope': "In HTML 5, scope attributes may only be used on table header elements (<th>).",
  'same-caption-summary': "Content of summary attribute and <caption> element are identical.",
  'scope-value': "The value of the scope attribute may only be 'row' or 'col'.",
  'td-has-header': "Some non-empty data cells do not have table headers.",
  'td-headers-attr': "The headers attribute is not exclusively used to refer to other header cells in the table.",
  'th-has-data-cells': "A table header does not refer to any data cells.",
  'hidden-content': "There were problems analyzing the content on this page.",
});
function checkId(value) { const id=typeof value==='string'?value:value?.id; return typeof id==='string' && /^[a-z0-9-]{1,80}$/.test(id) ? id : null; }
function axeChecks(list) {
  return [...new Set((Array.isArray(list)?list.slice(0,50):[]).map(checkId).filter(Boolean))].slice(0,LIMITS.checksPerElement);
}
/** One explanation per distinct check id in a finding (elements hold ids only). */
function checkExplanations(elements) {
  const ids=new Set(elements.flatMap(element=>[...element.fix_any,...element.fix_all]));
  return Object.fromEntries([...ids].sort().map(id=>[id,Object.hasOwn(AXE_CHECKS,id)?AXE_CHECKS[id]:null]));
}

// Opt-in page-specific evidence (finding_detail). Bounded, control characters removed,
// URL queries/fragments and credential-like values stripped.
function looksLikeToken(word) { return word.length >= 24 && /[0-9]/.test(word) && /[A-Za-z]/.test(word); }
export function detailText(value, limit) {
  if (typeof value !== 'string') return null;
  let text=value.slice(0,limit*8).replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029]/g,' ');
  text=text.replace(/\b(https?:\/\/)[^\s"'<>@/]*@/gi,'$1').replace(/(https?:\/\/[^\s"'<>?#]*)[?#][^\s"'<>]*/gi,'$1');
  text=text.replace(/\b([\w:-]*(?:value|nonce|integrity|token|secret|key|session|csrf|xsrf|auth|password|passwd|signature|sig)[\w:-]*)\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi,'$1="[redacted]"');
  text=text.replace(/[A-Za-z0-9+/_=-]{24,}/g,word=>looksLikeToken(word)?'[redacted]':word);
  text=text.replace(/[\w.!#$%&'*+/=?^`{|}~-]+@[\w.-]+\.[a-z]{2,}/gi,'[email]').replace(/\s+/g,' ').trim();
  return text ? (text.length>limit?text.slice(0,limit-1)+'…':text) : null;
}
export function detailUrl(value) {
  if (typeof value !== 'string' || value.length > 4096 || /[\u0000- \u007f\\]/.test(value)) return null;
  let url;
  try { url=new URL(value); } catch { return null; }
  if (!['https:','http:'].includes(url.protocol) || url.username || url.password) return null;
  url.search='';url.hash='';
  return url.href.length>LIMITS.detailUrl ? url.href.slice(0,LIMITS.detailUrl-1)+'…' : url.href;
}
function detailSelector(value) {
  const joined=Array.isArray(value)?value.slice(0,4).filter(part=>typeof part==='string').join(' > '):value;
  return detailText(joined,LIMITS.detailSelector);
}
const ITEM_NUMBERS = Object.freeze({score:'layout_shift_score',wastedBytes:'wasted_bytes',transferSize:'transfer_size',totalBytes:'total_bytes',resourceSize:'resource_size',wastedMs:'wasted_ms',duration:'duration_ms',startTime:'start_time_ms'});
export function lighthouseEvidence(details) {
  const items=Array.isArray(details?.items)?details.items:[];
  const rows=[];
  for (const item of items.slice(0,LIMITS.detailItems*4)) {
    if (!item || typeof item !== 'object') continue;
    const row={};
    const url=detailUrl(item.url ?? item.source?.url);if(url)row.url=url;
    const node=item.node && typeof item.node==='object'?item.node:null;
    if(node){const selector=detailSelector(node.selector),html=detailText(node.snippet,LIMITS.detailHtml);if(selector)row.selector=selector;if(html)row.html=html;}
    for(const [key,name] of Object.entries(ITEM_NUMBERS)){const number=finiteNumber(item[key]);if(number!==null)row[name]=roundTo(number,key==='score'?4:1);}
    if(Object.keys(row).length)rows.push(row);
    if(rows.length>=LIMITS.detailItems)break;
  }
  return {items:rows,items_total:Number.isSafeInteger(items.length)?items.length:0};
}
function axeEvidence(node) {
  const evidence={},selector=detailSelector(node?.target),html=detailText(node?.html,LIMITS.detailHtml),summary=detailText(node?.failureSummary,LIMITS.detailSummary);
  if(selector)evidence.selector=selector;if(html)evidence.html=html;if(summary)evidence.failure_summary=summary;
  return Object.keys(evidence).length?evidence:null;
}
function axeElement(node, detail) {
  if (!node || typeof node !== 'object') return null;
  const element={selector:selectorHint(node.target) || null,fix_any:axeChecks(node.any),fix_all:[...new Set([...axeChecks(node.all),...axeChecks(node.none)])].slice(0,LIMITS.checksPerElement)};
  if (detail) { const evidence=axeEvidence(node); if (evidence) element.evidence=evidence; }
  return element.selector || element.fix_any.length || element.fix_all.length || element.evidence ? element : null;
}

// Only these fixed codes and explanations may cross the browser/tool boundary.
// Browser exceptions and Lighthouse artifacts can contain URLs, paths and page text.
const FAILURE_REASONS = Object.freeze({
  ERR_CERT_AUTHORITY_INVALID: 'The browser could not verify the website certificate issuer. Check the website certificate chain and any network security proxy with the site or network administrator.',
  ERR_CERT_COMMON_NAME_INVALID: 'The website certificate does not match the requested hostname. Ask the site administrator to correct the certificate or hostname.',
  ERR_CERT_DATE_INVALID: 'The website certificate is expired or not yet valid, or the computer clock is incorrect. Check the clock and ask the site administrator to check the certificate.',
  ERR_CERT_INVALID: 'The browser rejected the website certificate. Ask the site or network administrator to check the certificate.',
  ERR_SSL_PROTOCOL_ERROR: 'The browser could not establish a secure connection. Ask the site or network administrator to check the website TLS configuration.',
  ERR_SSL_VERSION_OR_CIPHER_MISMATCH: 'The website and browser could not agree on a supported secure connection. Ask the site administrator to check the TLS configuration.',
  ERR_NAME_NOT_RESOLVED: 'The website hostname could not be resolved. Check the hostname and network DNS service.',
  ERR_NAME_RESOLUTION_FAILED: 'The website hostname could not be resolved. Check the hostname and network DNS service.',
  ERR_DNS_TIMED_OUT: 'The DNS lookup timed out. Check the network DNS service and try again.',
  ERR_CONNECTION_REFUSED: 'The website refused the connection. Check that the public website is available and permits the connection.',
  ERR_CONNECTION_RESET: 'The website connection was reset. Check site availability and whether a network security service interrupted the connection.',
  ERR_CONNECTION_CLOSED: 'The website closed the connection before the page loaded. Check site availability and the network connection.',
  ERR_CONNECTION_ABORTED: 'The website connection was interrupted. Check site availability and the network connection.',
  ERR_CONNECTION_FAILED: 'The browser could not connect to the website. Check site availability and the network connection.',
  ERR_CONNECTION_TIMED_OUT: 'The website connection timed out. Check site availability and the network connection, then try again.',
  ERR_TIMED_OUT: 'The website did not respond before the browser timeout. Check site availability and try again.',
  ERR_TUNNEL_CONNECTION_FAILED: 'The browser could not establish the website connection through the required public-target proxy. Check network and proxy reachability.',
  ERR_PROXY_CONNECTION_FAILED: 'The browser could not connect to the required public-target proxy. Check that the local audit proxy is available.',
  ERR_EMPTY_RESPONSE: 'The website returned no page response. Check site availability and try again.',
  ERR_TOO_MANY_REDIRECTS: 'The website redirected too many times. Ask the site administrator to check the redirect configuration.',
  ERR_BLOCKED_BY_CLIENT: 'The page request was blocked. Review the public-page request policy and network security settings.',
  DNS_FAILURE: 'Lighthouse could not resolve the website hostname. Check the hostname and network DNS service.',
  FAILED_DOCUMENT_REQUEST: 'Lighthouse could not load the main page. Check the website connection, certificate and availability.',
  ERRORED_DOCUMENT_REQUEST: 'The main page returned an HTTP error. Check that the public page is available at the requested address.',
  INSECURE_DOCUMENT_REQUEST: 'The browser rejected the main page secure connection. Ask the site or network administrator to check the website certificate.',
  CHROME_INTERSTITIAL_ERROR: 'A browser warning page prevented the website audit. Check the website certificate and network security settings.',
  NO_DOCUMENT_REQUEST: 'Lighthouse could not identify a main page response. Check that the website loads successfully and try again.',
  NO_FCP: 'The page did not display measurable content before the Lighthouse deadline. Check that it loads successfully and try again.',
  NO_DCL: 'The page did not finish its initial load before the Lighthouse deadline. Check the page load and try again.',
  NO_NAVSTART: 'Lighthouse could not record the start of the page load. Retry the assessment with the prepared browser.',
  PAGE_HUNG: 'The page stopped responding during measurement. Check the page load and retry the assessment.',
  TARGET_CRASHED: 'The audit browser page crashed. Retry the assessment and check available system resources.',
  PROTOCOL_TIMEOUT: 'The audit browser did not respond before the measurement deadline. Retry the assessment and check available system resources.',
  NOT_HTML: 'The website response was not an HTML page. Choose a public web page to assess.',
  NAVIGATION_TIMEOUT: 'The main page did not load before the browser deadline. Check that the website is reachable and try again.',
  PAGE_NAVIGATION_FAILED: 'The browser could not load the main page. Check the website connection, certificate and availability.',
  TOOL_TIMEOUT: 'The page audit exceeded its overall deadline. Check site availability and retry the assessment.',
  TOOLS_NOT_PREPARED: 'Website tools are not prepared. Run codespyglass-web tools prepare.',
  BROWSER_VERSION_MISMATCH: 'The prepared browser version does not match the reviewed browser. Run codespyglass-web tools prepare again.',
  BROWSER_CONTROL_UNAVAILABLE: 'The audit could not connect to the prepared browser controls. Run codespyglass-web tools prepare again and retry.',
  TOOL_EXECUTION_FAILED: 'The page audit could not complete. Check prepared browser availability and retry the assessment.',
  AXE_NO_MEASUREMENTS: 'axe-core did not return usable check results. Retry the assessment with the prepared tools.',
  LIGHTHOUSE_AUDIT_ERRORS: 'Lighthouse could not complete some page checks. Review the missing checks and retry after confirming that the page loads successfully.',
  LIGHTHOUSE_NO_MEASUREMENTS: 'Lighthouse returned no usable category scores. Check that the page loads successfully and retry the assessment.',
  LIGHTHOUSE_RUNTIME_ERROR: 'Lighthouse reported an incomplete page measurement. Check that the page loads successfully and retry the assessment.',
});
const NETWORK_CODES = new Set(Object.keys(FAILURE_REASONS).filter(code => code.startsWith('ERR_')));
const LIGHTHOUSE_CODES = new Set(['DNS_FAILURE','FAILED_DOCUMENT_REQUEST','ERRORED_DOCUMENT_REQUEST','INSECURE_DOCUMENT_REQUEST','CHROME_INTERSTITIAL_ERROR','NO_DOCUMENT_REQUEST','NO_FCP','NO_DCL','NO_NAVSTART','PAGE_HUNG','TARGET_CRASHED','PROTOCOL_TIMEOUT','NOT_HTML']);
function diagnostic(code) { return {failure_reason_code: code, reason: FAILURE_REASONS[code]}; }
function knownCode(value, allowed) { return typeof value === 'string' && allowed.has(value) ? value : null; }
function networkCode(value) {
  if (typeof value !== 'string') return null;
  const bounded=value.slice(0,4096);
  if (NETWORK_CODES.has(bounded)) return bounded;
  // A code embedded in a URL/path is not evidence of a browser network error.
  const match=/(?:^|[^A-Za-z0-9_/:@?=&.%+#-])net::(ERR_[A-Z0-9_]+)(?![A-Za-z0-9_])/.exec(bounded);
  return knownCode(match?.[1],NETWORK_CODES);
}
function errorNetworkCode(error) {
  if (!error || typeof error !== 'object') return networkCode(error);
  for (const key of ['code','errorDetails','securityMessages','message']) {
    const values=Array.isArray(error[key])?error[key].slice(0,6):[error[key]];
    for (const value of values) { const code=networkCode(value);if(code)return code; }
  }
  return null;
}
/** Inspect only a bounded, allowlisted error signature; never return its text. */
export function diagnoseNavigationFailure(error) {
  return diagnostic(errorNetworkCode(error) || (error?.name==='TimeoutError'?'NAVIGATION_TIMEOUT':'PAGE_NAVIGATION_FAILED'));
}
class AuditFailure extends Error {
  constructor(code) { super(FAILURE_REASONS[code]);this.failureReasonCode=code; }
}
function failedResult(id, code) {
  return {id,status:'failed',version:VERSIONS[id],...diagnostic(code),scores:{},metrics:{},findings:[],manual_checks:[],coverage:{},limitations:['Raw browser/tool errors are omitted because they can contain page URLs or local paths.']};
}
function mainDocumentNetworkCode(raw,lhr) {
  const artifacts=raw?.artifacts || {}, candidates=[artifacts.DevtoolsLogError,artifacts.DevtoolsLog,raw?.devtoolsLogs?.defaultPass];
  const urls=new Set([lhr.requestedUrl,lhr.finalUrl,lhr.finalDisplayedUrl].filter(value=>typeof value==='string' && value.length<=4096));
  for (const candidate of candidates) {
    const events=(Array.isArray(candidate)?candidate:Array.isArray(candidate?.defaultPass)?candidate.defaultPass:[]).slice(0,20000);
    const topFrames=new Set(), documents=new Set();
    for (const event of events) if(event?.method==='Page.frameNavigated' && event.params?.frame && !event.params.frame.parentId && typeof event.params.frame.id==='string')topFrames.add(event.params.frame.id);
    for (const event of events) {
      const params=event?.params;
      if(event?.method==='Network.requestWillBeSent' && params?.type==='Document' && typeof params.requestId==='string' && (topFrames.size?topFrames.has(params.frameId):urls.has(params.request?.url)))documents.add(params.requestId);
      if(event?.method==='Network.loadingFailed' && documents.has(params?.requestId)) { const code=networkCode(params.errorText);if(code)return code; }
    }
  }
  return null;
}
function lighthouseDiagnostic(raw,lhr,errors,hasScores) {
  const pageError=raw?.artifacts?.PageLoadError, runtimeError=lhr.runtimeError;
  const pageCode=knownCode(pageError?.code,LIGHTHOUSE_CODES),runtimeCode=knownCode(runtimeError?.code,LIGHTHOUSE_CODES);
  const code=errorNetworkCode(pageError) || errorNetworkCode(runtimeError) || mainDocumentNetworkCode(raw,lhr) || pageCode || runtimeCode || (pageError || runtimeError?'LIGHTHOUSE_RUNTIME_ERROR':errors.length?'LIGHTHOUSE_AUDIT_ERRORS':!hasScores?'LIGHTHOUSE_NO_MEASUREMENTS':null);
  return {...(code?diagnostic(code):{failure_reason_code:null,reason:null}),lighthouse_runtime_error_code:runtimeCode,lighthouse_page_load_error_code:pageCode};
}

const DETAIL_NOTE_ON = 'Finding detail was requested: page-specific evidence (element selectors, short HTML excerpts, resource URLs without queries, axe failure summaries and Lighthouse detail items) is included and must be reviewed before sharing.';
const DETAIL_NOTE_OFF = 'Page-specific finding evidence (HTML excerpts, full selectors, resource URLs) was not collected; rerun with finding detail to include it.';

export function normalizeAxe(raw, {detail=false}={}) {
  const violations=Array.isArray(raw?.violations)?raw.violations.filter(rule=>rule && typeof rule==='object'):[], incomplete=Array.isArray(raw?.incomplete)?raw.incomplete.filter(rule=>rule && typeof rule==='object'):[];
  const normalize = rule => {
    const nodes=Array.isArray(rule.nodes)?rule.nodes.slice(0,LIMITS.selectors):[];
    const elements=nodes.map(node=>axeElement(node,detail)).filter(Boolean);
    return {id:ruleId(rule.id),title:boundedText(rule.help),description:boundedText(rule.description),severity:['critical','serious','moderate','minor'].includes(rule.impact)?rule.impact:'unknown',help_url:helpUrl(rule.helpUrl),affected_elements:safeCount(rule.node_count ?? (Array.isArray(rule.nodes)?rule.nodes.length:0)),selectors:nodes.map(node=>selectorHint(node?.target)).filter(Boolean),elements,check_explanations:checkExplanations(elements)};
  };
  const invalid=!Array.isArray(raw?.violations) || !Array.isArray(raw?.incomplete);
  return {id:'axe',status:invalid?'failed':violations.length>LIMITS.findings || incomplete.length>LIMITS.findings?'partial':'completed',version:VERSIONS.axe,...(invalid?diagnostic('AXE_NO_MEASUREMENTS'):{failure_reason_code:null,reason:null}),finding_detail:Boolean(detail),scores:{},metrics:{},findings:violations.slice(0,LIMITS.findings).map(normalize),manual_checks:incomplete.slice(0,LIMITS.findings).map(normalize),coverage:{violation_rules:violations.length,incomplete_rules:incomplete.length,findings_omitted:Math.max(0,violations.length-LIMITS.findings),manual_checks_omitted:Math.max(0,incomplete.length-LIMITS.findings)},limitations:['axe-core incomplete results require human review. Passing automated rules does not establish WCAG conformance.',detail?'Structural selector hints omit identifiers, class names and attribute values; the separate opt-in evidence keeps bounded selectors and HTML excerpts.':'Selectors are structural hints; identifiers, class names, attribute values and HTML excerpts are omitted.',detail?DETAIL_NOTE_ON:DETAIL_NOTE_OFF]};
}

export function normalizeLighthouse(raw, {device='mobile',detail=false}={}) {
  const lhr=raw?.lhr || raw || {}, categories=lhr.categories || {}, audits=Object.values(lhr.audits || {}).filter(audit=>audit && typeof audit==='object'), scores={};
  for(const id of ['performance','accessibility','best-practices','seo']) if(Number.isFinite(categories[id]?.score) && categories[id].score>=0 && categories[id].score<=1)scores[id]=Math.round(categories[id].score*100);
  const normalize=audit=>{
    const row={id:ruleId(audit.id),title:boundedText(audit.title),description:boundedText(audit.description),severity:'unknown',audit_score:Number.isFinite(audit.score) && audit.score>=0 && audit.score<=1?audit.score:null,help_url:helpUrl(/\]\((https:\/\/[^)]+)\)/.exec(typeof audit.description==='string'?audit.description:'')?.[1]),affected_elements:null,selectors:[],measurement:lighthouseMeasurement(audit,device)};
    if(detail){const evidence=lighthouseEvidence(audit.details);if(evidence.items.length)row.evidence=evidence;}
    return row;
  };
  const failures=audits.filter(audit=>Number.isFinite(audit.score) && audit.score<.9), manual=audits.filter(audit=>audit.scoreDisplayMode==='manual'), errors=audits.filter(audit=>audit.scoreDisplayMode==='error');
  const metrics={};for(const id of ['first-contentful-paint','largest-contentful-paint','speed-index','total-blocking-time','cumulative-layout-shift']){const audit=lhr.audits?.[id];if(Number.isFinite(audit?.numericValue) && audit.numericValue>=0)metrics[id]={value:audit.numericValue,unit:audit.numericUnit==='millisecond'?'ms':audit.numericUnit==='unitless'?'unitless':'tool-defined'};}
  const diagnosis=lighthouseDiagnostic(raw,lhr,errors,Boolean(Object.keys(scores).length));
  return {id:'lighthouse',status:!Object.keys(scores).length?'failed':diagnosis.failure_reason_code || errors.length || failures.length>LIMITS.findings || manual.length>LIMITS.findings?'partial':'completed',version:VERSIONS.lighthouse,...diagnosis,finding_detail:Boolean(detail),scores,metrics,findings:failures.slice(0,LIMITS.findings).map(normalize),manual_checks:manual.slice(0,LIMITS.findings).map(normalize),coverage:{failed_audits:failures.length,manual_audits:manual.length,error_audits:errors.length,findings_omitted:Math.max(0,failures.length-LIMITS.findings),manual_checks_omitted:Math.max(0,manual.length-LIMITS.findings)},limitations:['Lighthouse scores are one simulated lab run; they are not real-user field data. Tool/device/version/network conditions affect comparisons.',...(diagnosis.failure_reason_code?['Lighthouse reported an incomplete page measurement.']:[]),detail?DETAIL_NOTE_ON:DETAIL_NOTE_OFF]};
}

async function dependencies() {
  const [{chromium},{default:lighthouse},{default:axe}] = await Promise.all([import('playwright'),import('lighthouse'),import('axe-core')]);
  return {chromium,lighthouse,axe};
}

async function protectedContext(config, chromium, operation) {
  const profile=await mkdtemp(join(tmpdir(),'codespyglass-web-'));let context,blocked=0;
  try {
    context=await chromium.launchPersistentContext(profile,browserOptions(config));
    const browserVersion=context.browser().version();
    if(!config.browser_executable_path && browserVersion!==CHROMIUM.version)throw new AuditFailure('BROWSER_VERSION_MISMATCH');
    await context.route('**/*',async route=>{const request=route.request();if(!resourceUrlAllowed(request.url()) || !['GET','HEAD','OPTIONS'].includes(request.method())){blocked++;await route.abort('blockedbyclient');}else await route.continue();});
    await context.routeWebSocket('**/*',route=>{blocked++;route.close();});
    context.on('page',page=>{page.on('dialog',dialog=>dialog.dismiss().catch(()=>{}));});
    const port=Number((await readFile(join(profile,'DevToolsActivePort'),'utf8')).split('\n')[0]);
    if(!Number.isInteger(port) || port<1 || port>65535)throw new AuditFailure('BROWSER_CONTROL_UNAVAILABLE');
    let timer;const timeout=new Promise((_,reject)=>{timer=setTimeout(()=>reject(new AuditFailure('TOOL_TIMEOUT')),LIMITS.toolMs);});
    let result;try{result=await Promise.race([operation(context,port),timeout]);}finally{clearTimeout(timer);}
    result.coverage={...result.coverage,blocked_browser_requests:blocked};
    result.browser={engine:'chromium',version:/^\d+(?:\.\d+){1,3}$/.test(browserVersion)?browserVersion:'not recorded',source:config.browser_executable_path?'provided_executable':'playwright_managed',expected_revision:CHROMIUM.revision,expected_version:CHROMIUM.version};
    if(config.browser_executable_path)result.limitations.push('A separately supplied browser was used; comparisons with the pinned browser may differ.');
    if(blocked){if(result.status==='completed')result.status='partial';result.limitations.push('Some requests were blocked by the public-page request policy; missing resources can affect results.');}
    return result;
  } finally {if(context)await context.close().catch(()=>{});await rm(profile,{recursive:true,force:true,maxRetries:3}).catch(()=>{});}
}

export async function runAudit(input, injected = null) {
  const config=validateConfig(input),results=[];
  let deps;
  try{deps=injected || await dependencies();}catch{return {schema_version:'1.0',status:'failed',device:config.device,finding_detail:config.finding_detail,tools:config.tools.map(id=>failedResult(id,'TOOLS_NOT_PREPARED')),limitations:COMMON_LIMITATIONS};}
  for(const id of config.tools){
    try{
      const result=await protectedContext(config,deps.chromium,async(context,port)=>{
        if(id==='lighthouse')return normalizeLighthouse(await deps.lighthouse(config.url,{port,hostname:'127.0.0.1',logLevel:'silent',output:'json',onlyCategories:['performance','accessibility','best-practices','seo'],formFactor:config.device,screenEmulation:config.device==='desktop'?{mobile:false,width:1365,height:900,deviceScaleFactor:1,disabled:false}:{mobile:true,width:390,height:844,deviceScaleFactor:1,disabled:false},maxWaitForLoad:25000}),{device:config.device,detail:config.finding_detail});
        const page=await context.newPage();
        try{await page.goto(config.url,{waitUntil:'domcontentloaded',timeout:25000});}
        catch(error){return {...failedResult(id,'PAGE_NAVIGATION_FAILED'),...diagnoseNavigationFailure(error)};}
        await page.evaluate(deps.axe.source);
        // Browser-boundary compaction: by default only selector targets and axe check ids
        // leave the page (check messages can interpolate page data). With finding_detail the
        // node HTML and failure summary also leave, pre-truncated; normalizeAxe sanitizes both.
        const raw=await page.evaluate(async ({tags,detail,nodes,checks})=>{const result=await globalThis.axe.run(document,{runOnly:{type:'tag',values:tags},resultTypes:['violations','incomplete']});const ids=list=>Array.isArray(list)?list.slice(0,checks).map(check=>check?.id):[];const text=value=>typeof value==='string'?value.slice(0,4000):null;const compact=rules=>rules.map(rule=>({id:rule.id,help:rule.help,description:rule.description,impact:rule.impact,helpUrl:rule.helpUrl,node_count:rule.nodes.length,nodes:rule.nodes.slice(0,nodes).map(node=>({target:node.target,any:ids(node.any),all:ids(node.all),none:ids(node.none),...(detail?{html:text(node.html),failureSummary:text(node.failureSummary)}:{})}))}));return {violations:compact(result.violations),incomplete:compact(result.incomplete)};},{tags:TAGS,detail:config.finding_detail,nodes:LIMITS.selectors,checks:LIMITS.checksPerElement*2});
        return normalizeAxe(raw,{detail:config.finding_detail});
      });
      results.push(result);
    }catch(error){results.push(failedResult(id,error instanceof AuditFailure?error.failureReasonCode:'TOOL_EXECUTION_FAILED'));}
  }
  return {schema_version:'1.0',status:results.every(result=>result.status==='completed')?'completed':results.some(result=>result.status!=='failed')?'partial':'failed',device:config.device,finding_detail:config.finding_detail,tools:results,limitations:COMMON_LIMITATIONS};
}

export function serializeReport(report) {
  const bounded=structuredClone(report);let output=JSON.stringify(bounded);
  // Opt-in evidence is dropped (largest first) before any finding is omitted.
  if(Buffer.byteLength(output)+1>LIMITS.outputBytes){
    const holders=[];
    for(const tool of bounded.tools || [])for(const key of ['findings','manual_checks'])for(const row of tool[key] || []){
      if(row?.evidence)holders.push({tool,holder:row});
      for(const element of Array.isArray(row?.elements)?row.elements:[])if(element?.evidence)holders.push({tool,holder:element});
    }
    for(const entry of holders)entry.size=Buffer.byteLength(JSON.stringify(entry.holder.evidence));
    holders.sort((a,b)=>b.size-a.size);
    let excess=Buffer.byteLength(output)+1-LIMITS.outputBytes;
    for(const {tool,holder,size} of holders){
      if(excess<=0)break;
      delete holder.evidence;excess-=size;
      tool.coverage.evidence_omitted=safeCount(tool.coverage.evidence_omitted)+1;
      const note='Some opt-in finding evidence was omitted to fit the report output limit.';if(!tool.limitations.includes(note))tool.limitations.push(note);
    }
    output=JSON.stringify(bounded);
  }
  while(Buffer.byteLength(output)+1>LIMITS.outputBytes){
    const choices=bounded.tools.flatMap(tool=>['findings','manual_checks'].map(key=>({tool,key,rows:tool[key]}))).filter(choice=>choice.rows?.length).sort((a,b)=>b.rows.length-a.rows.length);
    if(!choices.length)throw new ConfigError('Normalized audit output exceeded its limit.');
    const {tool,key,rows}=choices[0];rows.pop();tool.status='partial';bounded.status='partial';
    const omitted=key==='findings'?'findings_omitted':'manual_checks_omitted';tool.coverage[omitted]=safeCount(tool.coverage[omitted])+1;
    const note='Additional normalized findings were omitted to fit the report output limit.';if(!tool.limitations.includes(note))tool.limitations.push(note);
    output=JSON.stringify(bounded);
  }
  return output;
}

async function readConfig(args) {
  if(args.length && (args.length!==2 || args[0]!=='--config'))throw new ConfigError('Use stdin JSON or --config FILE.');
  if(args.length){const info=await lstat(args[1]);if(!info.isFile() || info.isSymbolicLink() || info.size>LIMITS.inputBytes)throw new ConfigError('Configuration must be a small regular JSON file.');return readFile(args[1],'utf8');}
  const chunks=[];let length=0;for await(const chunk of process.stdin){length+=chunk.length;if(length>LIMITS.inputBytes)throw new ConfigError('Configuration is too large.');chunks.push(chunk);}return Buffer.concat(chunks).toString('utf8');
}

export async function main(args=process.argv.slice(2)) {
  try{const report=await runAudit(JSON.parse(await readConfig(args)));process.stdout.write(serializeReport(report)+'\n');return report.status==='failed'?1:0;}
  catch{process.stdout.write(JSON.stringify({schema_version:'1.0',status:'failed',reason:'Invalid configuration or unavailable website audit runtime.',tools:[]})+'\n');return 2;}
}

if(process.argv[1] && pathToFileURL(process.argv[1]).href===import.meta.url)process.exitCode=await main();
