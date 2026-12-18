/** Public-page audits only. Python owns consent, DNS/IP pinning and process limits. */
import { readFile, mkdtemp, rm, lstat } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, isAbsolute } from 'node:path';
import { pathToFileURL } from 'node:url';
import { isIP } from 'node:net';

export const LIMITS = Object.freeze({ inputBytes: 16384, outputBytes: 512 * 1024, findings: 100, selectors: 5, text: 500, toolMs: 55000 });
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
  if (!value || typeof value !== 'object' || Array.isArray(value) || Object.keys(value).some(key => !['url','tools','device','proxy_server','browser_executable_path'].includes(key))) throw new ConfigError('Invalid website audit configuration.');
  if (!resourceUrlAllowed(value.url, { initial: true })) throw new ConfigError('Use an HTTP(S) public-page URL without credentials, a query or a custom port.');
  if (!Array.isArray(value.tools) || !value.tools.length || value.tools.length > 2 || value.tools.some(tool => !TOOLS.has(tool)) || new Set(value.tools).size !== value.tools.length) throw new ConfigError('Choose lighthouse, axe, or both.');
  if (!['mobile','desktop'].includes(value.device)) throw new ConfigError('Choose mobile or desktop.');
  let proxy;
  try { proxy = new URL(value.proxy_server); } catch { throw new ConfigError('A CodeSpyglass loopback public-target proxy is required.'); }
  if (proxy.protocol !== 'http:' || proxy.hostname !== '127.0.0.1' || !proxy.port || proxy.username || proxy.password || proxy.pathname !== '/' || proxy.search || proxy.hash) throw new ConfigError('A CodeSpyglass loopback public-target proxy is required.');
  if (value.browser_executable_path !== undefined && (typeof value.browser_executable_path !== 'string' || !isAbsolute(value.browser_executable_path) || /[\u0000-\u001f\u007f]/.test(value.browser_executable_path))) throw new ConfigError('The optional browser executable must be an absolute local path.');
  const url = new URL(value.url); url.hash = '';
  return { url: url.href, tools: [...value.tools], device: value.device, proxy_server: proxy.origin, ...(value.browser_executable_path ? { browser_executable_path: value.browser_executable_path } : {}) };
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

export function normalizeAxe(raw) {
  const violations=Array.isArray(raw?.violations)?raw.violations:[], incomplete=Array.isArray(raw?.incomplete)?raw.incomplete:[];
  const normalize = rule => ({id:ruleId(rule.id),title:boundedText(rule.help),description:boundedText(rule.description),severity:['critical','serious','moderate','minor'].includes(rule.impact)?rule.impact:'unknown',help_url:helpUrl(rule.helpUrl),affected_elements:safeCount(rule.node_count ?? rule.nodes?.length),selectors:(rule.nodes || []).slice(0,LIMITS.selectors).map(node=>selectorHint(node.target)).filter(Boolean)});
  const invalid=!Array.isArray(raw?.violations) || !Array.isArray(raw?.incomplete);
  return {id:'axe',status:invalid?'failed':violations.length>LIMITS.findings || incomplete.length>LIMITS.findings?'partial':'completed',version:VERSIONS.axe,...(invalid?diagnostic('AXE_NO_MEASUREMENTS'):{failure_reason_code:null,reason:null}),scores:{},metrics:{},findings:violations.slice(0,LIMITS.findings).map(normalize),manual_checks:incomplete.slice(0,LIMITS.findings).map(normalize),coverage:{violation_rules:violations.length,incomplete_rules:incomplete.length,findings_omitted:Math.max(0,violations.length-LIMITS.findings),manual_checks_omitted:Math.max(0,incomplete.length-LIMITS.findings)},limitations:['axe-core incomplete results require human review. Passing automated rules does not establish WCAG conformance.','Selectors are structural hints; identifiers, class names, attribute values and HTML excerpts are omitted.']};
}

export function normalizeLighthouse(raw) {
  const lhr=raw?.lhr || raw || {}, categories=lhr.categories || {}, audits=Object.values(lhr.audits || {}), scores={};
  for(const id of ['performance','accessibility','best-practices','seo']) if(Number.isFinite(categories[id]?.score) && categories[id].score>=0 && categories[id].score<=1)scores[id]=Math.round(categories[id].score*100);
  const normalize=audit=>({id:ruleId(audit.id),title:boundedText(audit.title),description:boundedText(audit.description),severity:'unknown',audit_score:Number.isFinite(audit.score) && audit.score>=0 && audit.score<=1?audit.score:null,help_url:helpUrl(/\]\((https:\/\/[^)]+)\)/.exec(audit.description || '')?.[1]),affected_elements:null,selectors:[]});
  const failures=audits.filter(audit=>Number.isFinite(audit.score) && audit.score<.9), manual=audits.filter(audit=>audit.scoreDisplayMode==='manual'), errors=audits.filter(audit=>audit.scoreDisplayMode==='error');
  const metrics={};for(const id of ['first-contentful-paint','largest-contentful-paint','speed-index','total-blocking-time','cumulative-layout-shift']){const audit=lhr.audits?.[id];if(Number.isFinite(audit?.numericValue) && audit.numericValue>=0)metrics[id]={value:audit.numericValue,unit:audit.numericUnit==='millisecond'?'ms':audit.numericUnit==='unitless'?'unitless':'tool-defined'};}
  const diagnosis=lighthouseDiagnostic(raw,lhr,errors,Boolean(Object.keys(scores).length));
  return {id:'lighthouse',status:!Object.keys(scores).length?'failed':diagnosis.failure_reason_code || errors.length || failures.length>LIMITS.findings || manual.length>LIMITS.findings?'partial':'completed',version:VERSIONS.lighthouse,...diagnosis,scores,metrics,findings:failures.slice(0,LIMITS.findings).map(normalize),manual_checks:manual.slice(0,LIMITS.findings).map(normalize),coverage:{failed_audits:failures.length,manual_audits:manual.length,error_audits:errors.length,findings_omitted:Math.max(0,failures.length-LIMITS.findings),manual_checks_omitted:Math.max(0,manual.length-LIMITS.findings)},limitations:['Lighthouse scores are one simulated lab run; they are not real-user field data. Tool/device/version/network conditions affect comparisons.',...(diagnosis.failure_reason_code?['Lighthouse reported an incomplete page measurement.']:[])]};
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
  try{deps=injected || await dependencies();}catch{return {schema_version:'1.0',status:'failed',device:config.device,tools:config.tools.map(id=>failedResult(id,'TOOLS_NOT_PREPARED')),limitations:COMMON_LIMITATIONS};}
  for(const id of config.tools){
    try{
      const result=await protectedContext(config,deps.chromium,async(context,port)=>{
        if(id==='lighthouse')return normalizeLighthouse(await deps.lighthouse(config.url,{port,hostname:'127.0.0.1',logLevel:'silent',output:'json',onlyCategories:['performance','accessibility','best-practices','seo'],formFactor:config.device,screenEmulation:config.device==='desktop'?{mobile:false,width:1365,height:900,deviceScaleFactor:1,disabled:false}:{mobile:true,width:390,height:844,deviceScaleFactor:1,disabled:false},maxWaitForLoad:25000}));
        const page=await context.newPage();
        try{await page.goto(config.url,{waitUntil:'domcontentloaded',timeout:25000});}
        catch(error){return {...failedResult(id,'PAGE_NAVIGATION_FAILED'),...diagnoseNavigationFailure(error)};}
        await page.evaluate(deps.axe.source);
        const raw=await page.evaluate(async tags=>{const result=await globalThis.axe.run(document,{runOnly:{type:'tag',values:tags},resultTypes:['violations','incomplete']});const compact=rules=>rules.map(rule=>({id:rule.id,help:rule.help,description:rule.description,impact:rule.impact,helpUrl:rule.helpUrl,node_count:rule.nodes.length,nodes:rule.nodes.slice(0,5).map(node=>({target:node.target}))}));return {violations:compact(result.violations),incomplete:compact(result.incomplete)};},TAGS);
        return normalizeAxe(raw);
      });
      results.push(result);
    }catch(error){results.push(failedResult(id,error instanceof AuditFailure?error.failureReasonCode:'TOOL_EXECUTION_FAILED'));}
  }
  return {schema_version:'1.0',status:results.every(result=>result.status==='completed')?'completed':results.some(result=>result.status!=='failed')?'partial':'failed',device:config.device,tools:results,limitations:COMMON_LIMITATIONS};
}

export function serializeReport(report) {
  const bounded=structuredClone(report);let output=JSON.stringify(bounded);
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
