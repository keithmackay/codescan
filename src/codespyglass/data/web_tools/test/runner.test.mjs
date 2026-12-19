import test from 'node:test';
import assert from 'node:assert/strict';
import { writeFile, stat, readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { browserOptions, CHROMIUM, ConfigError, detailText, detailUrl, diagnoseNavigationFailure, LIGHTHOUSE_THRESHOLDS, lighthouseMeasurement, LIMITS, normalizeAxe, normalizeLighthouse, resourceUrlAllowed, runAudit, safeDisplayValue, selectorHint, serializeReport, validateConfig, VERSIONS } from '../runner.mjs';

const config = {url:'https://example.com/page',tools:['axe','lighthouse'],device:'desktop',proxy_server:'http://127.0.0.1:49152'};
const axe = {violations:[{id:'image-alt',help:'Images must have text alternatives',description:'Add useful alternative text.',impact:'critical',helpUrl:'https://dequeuniversity.com/rules/axe/4.14/image-alt?application=tool',node_count:23,nodes:[{target:['html > body > img#private-user[data-name="Private Person"]'],html:'PRIVATE_FULL_HTML',failureSummary:'PRIVATE_PAGE_CONTENT'}]}],incomplete:[{id:'color-contrast',help:'Check contrast',impact:'serious',nodes:[{target:['p.some-person']}]}]};
const lighthouse = {lhr:{categories:{performance:{score:.65},accessibility:{score:.8},seo:{score:1},'best-practices':{score:.9}},audits:{'image-alt':{id:'image-alt',title:'Images have alternative text',description:'[Learn how](https://developer.chrome.com/docs/lighthouse/accessibility/image-alt?utm=test)',score:0,details:{items:[{node:{snippet:'PRIVATE_HTML'},url:'https://private.example/?secret=token'}]}},'largest-contentful-paint':{id:'largest-contentful-paint',title:'Largest contentful paint',description:'Page rendering speed',score:.7,numericValue:4300,numericUnit:'millisecond'},'visual-order-follows-dom':{id:'visual-order-follows-dom',title:'Check visual order',score:null,scoreDisplayMode:'manual'}}}};

for(const url of ['http://localhost/','https://127.0.0.1/','http://2130706433/','http://0x7f000001/','https://[::1]/','https://[::ffff:127.0.0.1]/','https://10.0.0.1/','https://169.254.169.254/','https://172.31.0.1/','https://192.168.1.1/','https://100.64.0.1/','https://198.18.0.1/','https://224.0.0.1/','https://service.internal/','https://service.local/','https://localhost./','file:///etc/passwd','data:text/html,test','https://user:secret@example.com/','https://example.com:8443/','https://example.com/\nsecret','https://example.com\\@127.0.0.1/']) {
  test(`request syntax blocks reserved/unsupported target: ${url.replace(/\n/g,'\\n')}`,()=>assert.equal(resourceUrlAllowed(url),false));
}
test('initial URL forbids queries, resources allow transient queries and fragments never persist',()=>{
  assert.equal(resourceUrlAllowed('https://cdn.example.com/app.js?v=1'),true);
  assert.equal(resourceUrlAllowed('https://example.com/?token=private',{initial:true}),false);
  const normalized=validateConfig({...config,url:'https://example.com/page#fragment'});
  assert.equal(normalized.url,'https://example.com/page');
  assert.deepEqual(config.tools,['axe','lighthouse']);
});
test('mandatory proxy cannot be omitted, remote, authenticated or contain path/query',()=>{
  for(const proxy of [undefined,'http://localhost:8000','https://127.0.0.1:8000','http://127.0.0.2:8000','http://127.0.0.1','http://user:secret@127.0.0.1:8000','http://127.0.0.1:8000/path','http://127.0.0.1:8000/?x=1'])assert.throws(()=>validateConfig({...config,proxy_server:proxy}),ConfigError);
});
test('config has no arbitrary browser flags/profile/env hooks',()=>{
  for(const extra of [{args:['--no-sandbox']},{user_data_dir:'/private'},{cookies:[{}]},{device:'tablet'},{tools:['axe','axe']},{browser_executable_path:'relative/chrome'}])assert.throws(()=>validateConfig({...config,...extra}),ConfigError);
});
test('sandbox and request containment settings remain enabled for both profiles',()=>{
  for(const device of ['mobile','desktop']){
    const options=browserOptions({...config,device});
    assert.equal(options.chromiumSandbox,true);assert.equal(options.acceptDownloads,false);assert.equal(options.serviceWorkers,'block');
    assert.deepEqual(options.proxy,{server:config.proxy_server,bypass:'<-loopback>'});
    assert.equal(options.args.some(arg=>arg.includes('no-sandbox') || arg.includes('disable-setuid-sandbox')),false);
    assert.equal(options.ignoreHTTPSErrors,undefined);assert.equal(options.args.some(arg=>arg.includes('ignore-certificate-errors') || arg.includes('allow-insecure')),false);
    assert(options.args.includes('--disable-quic'));assert(options.args.includes('--force-webrtc-ip-handling-policy=disable_non_proxied_udp'));
    assert(options.args.includes('--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'));
    assert.equal(options.isMobile,device==='mobile');
  }
});
test('axe normalization keeps counts/severity/help, strips HTML and identifier-valued selectors',()=>{
  const result=normalizeAxe(axe),serialized=JSON.stringify(result);
  assert.equal(result.findings[0].affected_elements,23);assert.equal(result.findings[0].severity,'critical');assert.equal(result.findings[0].help_url,'https://dequeuniversity.com/rules/axe/4.14/image-alt');
  assert.equal(result.manual_checks.length,1);assert.equal(result.scores.accessibility,undefined);
  assert(!serialized.includes('PRIVATE_'));assert(!serialized.includes('Private Person'));assert(!serialized.includes('private-user'));assert(!serialized.includes('some-person'));
  assert.equal(selectorHint(['button#johnsmith[name="john@example.com"]']),'button[id][attribute]');
  assert(!selectorHint('CustomPerson PrivateName').includes('PrivateName'));
});
test('lighthouse keeps actionable failed audits, typed metrics and manual checks without source details',()=>{
  const result=normalizeLighthouse(lighthouse),serialized=JSON.stringify(result);
  assert.deepEqual(result.scores,{performance:65,accessibility:80,'best-practices':90,seo:100});
  assert.deepEqual(result.metrics['largest-contentful-paint'],{value:4300,unit:'ms'});
  assert.equal(result.findings.length,2);assert.equal(result.manual_checks[0].severity,'unknown');assert(result.findings.every(row=>row.severity==='unknown'));assert(result.findings.every(row=>typeof row.audit_score==='number'));
  assert(!serialized.includes('PRIVATE_'));assert(!serialized.includes('secret=token'));assert(!serialized.includes('utm='));
});
test('missing data never becomes a completed empty pass and omitted findings are explicit',()=>{
  assert.equal(normalizeAxe({}).status,'failed');assert.equal(normalizeLighthouse({}).status,'failed');
  const result=normalizeAxe({violations:Array.from({length:101},()=>axe.violations[0]),incomplete:[]});
  assert.equal(result.status,'partial');assert.equal(result.findings.length,100);assert.equal(result.coverage.findings_omitted,1);
  assert.equal(normalizeLighthouse({lhr:{...lighthouse.lhr,runtimeError:{message:'PRIVATE_ERROR'}}}).status,'partial');
});
test('UTF-8-heavy reports fit the byte limit with explicit extra omissions and no mutation',()=>{
  const rule={...axe.violations[0],help:'🟩'.repeat(1000),description:'🟧'.repeat(1000)};
  const tool=normalizeAxe({violations:Array.from({length:100},()=>rule),incomplete:Array.from({length:100},()=>rule)});
  const report={schema_version:'1.0',status:'completed',device:'mobile',tools:[tool,structuredClone(tool)],limitations:[]},before=JSON.stringify(report);
  const output=serializeReport(report),bounded=JSON.parse(output);
  assert(Buffer.byteLength(output)+1<=LIMITS.outputBytes);assert.equal(bounded.status,'partial');assert.equal(JSON.stringify(report),before);
  for(const result of bounded.tools){assert.equal(result.coverage.violation_rules,result.findings.length+result.coverage.findings_omitted);assert.equal(result.coverage.incomplete_rules,result.manual_checks.length+result.coverage.manual_checks_omitted);}
});

function adapters({fail=false,navigationError=null,evaluationError=null,lighthouseResult=lighthouse,requests=[],browserVersion=CHROMIUM.version}={}){
  const observed={profiles:[],options:[],closed:0,routed:[],websocket:false};let routeHandler;
  const page={goto:async()=>{for(const [url,method] of requests){const entry={url,method};await routeHandler({request:()=>({url:()=>url,method:()=>method}),abort:async()=>{entry.action='abort';},continue:async()=>{entry.action='continue';}});observed.routed.push(entry);}if(navigationError)throw navigationError;if(fail)throw new Error('PRIVATE_TOOL_ERROR https://target/?token=secret');},evaluate:async source=>{if(evaluationError)throw evaluationError;return typeof source==='string'?null:axe;}};
  const context={browser:()=>({version:()=>browserVersion}),route:async(pattern,handler)=>{assert.equal(pattern,'**/*');routeHandler=handler;},routeWebSocket:async(pattern,handler)=>{observed.websocket=typeof handler==='function';},on:()=>{},newPage:async()=>page,close:async()=>{observed.closed++;}};
  return {observed,deps:{chromium:{launchPersistentContext:async(profile,options)=>{observed.profiles.push(profile);observed.options.push(options);await writeFile(join(profile,'DevToolsActivePort'),'49153\n/browser/local\n');return context;}},axe:{source:'trusted axe source'},lighthouse:async(url,options)=>{assert.equal(url,config.url);assert.equal(options.port,49153);assert.equal(options.hostname,'127.0.0.1');return lighthouseResult;}}};
}
test('each selected tool uses and cleans a separate fresh sandboxed profile',async()=>{
  const {observed,deps}=adapters(),result=await runAudit(config,deps);
  assert.equal(result.status,'completed');assert.deepEqual(result.tools.map(tool=>tool.id),['axe','lighthouse']);
  assert.equal(observed.closed,2);assert.equal(new Set(observed.profiles).size,2);assert(observed.websocket);
  for(const profile of observed.profiles)await assert.rejects(stat(profile),{code:'ENOENT'});
  assert(observed.options.every(options=>options.chromiumSandbox===true));
  assert.equal(result.tools[0].version,VERSIONS.axe);assert(!JSON.stringify(result).includes(config.url));
  assert.deepEqual(result.tools[0].browser,{engine:'chromium',version:CHROMIUM.version,source:'playwright_managed',expected_revision:'1255',expected_version:CHROMIUM.version});
});
test('unexpected default browser is rejected; explicitly provided browser records actual version',async()=>{
  const rejected=adapters({browserVersion:'148.0.7778.96'}),result=await runAudit({...config,tools:['axe']},rejected.deps);
  assert.equal(result.status,'failed');assert.equal(rejected.observed.closed,1);
  assert.equal(result.tools[0].failure_reason_code,'BROWSER_VERSION_MISMATCH');
  const alternate=adapters({browserVersion:'148.0.7778.96'}),accepted=await runAudit({...config,tools:['axe'],browser_executable_path:process.execPath},alternate.deps);
  assert.equal(accepted.status,'completed');assert.equal(accepted.tools[0].browser.version,'148.0.7778.96');assert.equal(accepted.tools[0].browser.source,'provided_executable');
  assert(accepted.tools[0].limitations.some(note=>note.includes('separately supplied browser')));
});
test('every intercepted request blocks unsafe URLs and writes; blocked coverage becomes partial',async()=>{
  const {observed,deps}=adapters({requests:[['https://example.com/app.js?v=1','GET'],['https://127.0.0.1/private','GET'],['https://example.com/write','POST']]}),result=await runAudit({...config,tools:['axe']},deps);
  assert.deepEqual(observed.routed.map(entry=>entry.action),['continue','abort','abort']);
  assert.equal(result.status,'partial');assert.equal(result.tools[0].coverage.blocked_browser_requests,2);
});
test('page/tool failures are sanitized and still close browsers and remove profiles',async()=>{
  const {observed,deps}=adapters({fail:true}),result=await runAudit({...config,tools:['axe']},deps);
  assert.equal(result.status,'failed');assert.equal(observed.closed,1);assert(!JSON.stringify(result).includes('PRIVATE_TOOL_ERROR'));assert(!JSON.stringify(result).includes('token=secret'));
  await assert.rejects(stat(observed.profiles[0]),{code:'ENOENT'});
});

for(const code of ['ERR_CERT_AUTHORITY_INVALID','ERR_CERT_COMMON_NAME_INVALID','ERR_CERT_DATE_INVALID','ERR_NAME_NOT_RESOLVED','ERR_CONNECTION_REFUSED','ERR_CONNECTION_RESET','ERR_CONNECTION_CLOSED','ERR_CONNECTION_TIMED_OUT','ERR_TUNNEL_CONNECTION_FAILED','ERR_PROXY_CONNECTION_FAILED','ERR_TIMED_OUT']){
  test(`navigation diagnostic retains only allowlisted code ${code}`,()=>{
    const result=diagnoseNavigationFailure(new Error(`page.goto: net::${code} at https://PRIVATE_HOST/?key=PRIVATE_KEY\n/private/PRIVATE_PATH`));
    assert.equal(result.failure_reason_code,code);assert(result.reason.length>30);
    assert(!JSON.stringify(result).includes('PRIVATE_'));assert.deepEqual(result,diagnoseNavigationFailure({code}));
  });
}
test('navigation timeout is distinct; unknown, URL-embedded and overlong error text stays generic',()=>{
  assert.equal(diagnoseNavigationFailure({name:'TimeoutError',message:'PRIVATE_SECRET'}).failure_reason_code,'NAVIGATION_TIMEOUT');
  for(const message of ['net::ERR_PRIVATE_SECRET','net::ERR_CERT_AUTHORITY_INVALID_PRIVATE','https://PRIVATE_HOST/net::ERR_CERT_AUTHORITY_INVALID','https://PRIVATE_HOST/?code=net::ERR_CERT_AUTHORITY_INVALID','x'.repeat(4096)+' net::ERR_CERT_AUTHORITY_INVALID']){
    const result=diagnoseNavigationFailure({message});assert.equal(result.failure_reason_code,'PAGE_NAVIGATION_FAILED');assert(!JSON.stringify(result).includes('PRIVATE_'));
  }
});
test('Lighthouse page load certificate cause survives even when all audits error and runtimeError is absent',()=>{
  const raw={lhr:{categories:{performance:{score:null}},audits:Object.fromEntries(Array.from({length:155},(_,index)=>[`audit-${index}`,{id:`audit-${index}`,score:null,scoreDisplayMode:'error',errorMessage:'PRIVATE_SOURCE_ERROR'}]))},artifacts:{PageLoadError:{code:'INSECURE_DOCUMENT_REQUEST',securityMessages:'net::ERR_CERT_AUTHORITY_INVALID',message:'PRIVATE_HOST PRIVATE_PATH'}}};
  const result=normalizeLighthouse(raw),serialized=JSON.stringify(result);
  assert.equal(result.status,'failed');assert.equal(result.coverage.error_audits,155);assert.equal(result.failure_reason_code,'ERR_CERT_AUTHORITY_INVALID');assert.equal(result.lighthouse_page_load_error_code,'INSECURE_DOCUMENT_REQUEST');assert.equal(result.lighthouse_runtime_error_code,null);assert.match(result.reason,/certificate issuer/);assert(!serialized.includes('PRIVATE_'));
});
test('Lighthouse runtime codes, page load causes and all-error fallbacks have static explanations',()=>{
  const noScores={categories:{},audits:{a:{id:'a',scoreDisplayMode:'error'}}};
  for(const code of ['NO_FCP','DNS_FAILURE','FAILED_DOCUMENT_REQUEST','ERRORED_DOCUMENT_REQUEST','PROTOCOL_TIMEOUT']){
    const result=normalizeLighthouse({lhr:{...noScores,runtimeError:{code,message:'PRIVATE_MESSAGE https://PRIVATE_HOST/?key=PRIVATE_KEY'}}});
    assert.equal(result.failure_reason_code,code);assert.equal(result.lighthouse_runtime_error_code,code);assert(result.reason);assert(!JSON.stringify(result).includes('PRIVATE_'));
  }
  assert.equal(normalizeLighthouse({lhr:noScores}).failure_reason_code,'LIGHTHOUSE_AUDIT_ERRORS');
  assert.equal(normalizeLighthouse({}).failure_reason_code,'LIGHTHOUSE_NO_MEASUREMENTS');
  const unknown=normalizeLighthouse({lhr:{...noScores,runtimeError:{code:'PRIVATE_UNKNOWN',message:'PRIVATE_MESSAGE'}}});
  assert.equal(unknown.failure_reason_code,'LIGHTHOUSE_RUNTIME_ERROR');assert.equal(unknown.lighthouse_runtime_error_code,null);assert(!JSON.stringify(unknown).includes('PRIVATE_'));
  const partial=normalizeLighthouse({lhr:{...lighthouse.lhr,runtimeError:{code:'NO_FCP'}}});assert.equal(partial.status,'partial');assert.equal(partial.failure_reason_code,'NO_FCP');
});
test('Lighthouse navigation logs distinguish the top document from failed subresources and child frames',()=>{
  const request=(requestId,type,url,frameId)=>({method:'Network.requestWillBeSent',params:{requestId,type,frameId,request:{url}}});
  const failure=(requestId,errorText)=>({method:'Network.loadingFailed',params:{requestId,errorText}});
  const page=(id,parentId)=>({method:'Page.frameNavigated',params:{frame:{id,...(parentId?{parentId}:{})}}});
  const prefix=[page('PRIVATE_TOP'),page('PRIVATE_CHILD','PRIVATE_TOP'),request('PRIVATE_IMAGE','Image','https://PRIVATE_HOST/image','PRIVATE_TOP'),failure('PRIVATE_IMAGE','net::ERR_CONNECTION_RESET'),request('PRIVATE_FRAME','Document','https://PRIVATE_HOST/frame','PRIVATE_CHILD'),failure('PRIVATE_FRAME','net::ERR_NAME_NOT_RESOLVED')];
  const clean=normalizeLighthouse({...lighthouse,artifacts:{DevtoolsLog:prefix}});assert.equal(clean.failure_reason_code,null);assert.equal(clean.status,'completed');
  const failed=normalizeLighthouse({lhr:{categories:{},audits:{}},artifacts:{DevtoolsLogError:[...prefix,request('PRIVATE_MAIN','Document','https://PRIVATE_HOST/','PRIVATE_TOP'),failure('PRIVATE_MAIN','net::ERR_CERT_COMMON_NAME_INVALID')]}});
  assert.equal(failed.failure_reason_code,'ERR_CERT_COMMON_NAME_INVALID');assert(!JSON.stringify(failed).includes('PRIVATE_'));
});
test('Lighthouse document-log fallback requires an exact requested URL if the top frame is not recorded',()=>{
  const events=[{method:'Network.requestWillBeSent',params:{requestId:'PRIVATE_MAIN',type:'Document',request:{url:'https://PRIVATE_HOST/page'}}},{method:'Network.loadingFailed',params:{requestId:'PRIVATE_MAIN',errorText:'net::ERR_CONNECTION_REFUSED'}}];
  assert.equal(normalizeLighthouse({lhr:{requestedUrl:'https://PRIVATE_HOST/page'},artifacts:{DevtoolsLogError:events}}).failure_reason_code,'ERR_CONNECTION_REFUSED');
  assert.equal(normalizeLighthouse({lhr:{requestedUrl:'https://PRIVATE_HOST/other'},artifacts:{DevtoolsLogError:events}}).failure_reason_code,'LIGHTHOUSE_NO_MEASUREMENTS');
});
test('Lighthouse artifacts and error strings are bounded and unknown codes never leak',()=>{
  const events=Array.from({length:20000},()=>({method:'Other.event'}));
  events.push({method:'Network.requestWillBeSent',params:{requestId:'PRIVATE_MAIN',type:'Document',request:{url:'https://PRIVATE_HOST/'}}},{method:'Network.loadingFailed',params:{requestId:'PRIVATE_MAIN',errorText:'net::ERR_CONNECTION_RESET'}});
  const result=normalizeLighthouse({lhr:{requestedUrl:'https://PRIVATE_HOST/'},artifacts:{PageLoadError:{code:'PRIVATE_ERROR',errorDetails:'PRIVATE_DETAILS'},DevtoolsLogError:events}});
  assert.equal(result.failure_reason_code,'LIGHTHOUSE_RUNTIME_ERROR');assert.equal(result.lighthouse_page_load_error_code,null);assert(!JSON.stringify(result).includes('PRIVATE_'));
});
test('failed axe navigation retains actual browser and blocked-request evidence without becoming partial',async()=>{
  const {observed,deps}=adapters({navigationError:new Error('page.goto: net::ERR_CERT_AUTHORITY_INVALID at https://PRIVATE_HOST/?token=PRIVATE_TOKEN'),requests:[['https://127.0.0.1/PRIVATE_PATH','GET']]}),result=await runAudit({...config,tools:['axe']},deps),tool=result.tools[0];
  assert.equal(result.status,'failed');assert.equal(tool.status,'failed');assert.equal(tool.failure_reason_code,'ERR_CERT_AUTHORITY_INVALID');assert.equal(tool.coverage.blocked_browser_requests,1);assert.equal(tool.browser.version,CHROMIUM.version);assert.equal(observed.closed,1);assert(!JSON.stringify(result).includes('PRIVATE_'));
  await assert.rejects(stat(observed.profiles[0]),{code:'ENOENT'});
});
test('axe evaluation failures cannot masquerade as navigation diagnostics',async()=>{
  const {deps}=adapters({evaluationError:new Error('page content net::ERR_CERT_AUTHORITY_INVALID PRIVATE_TOKEN')}),result=await runAudit({...config,tools:['axe']},deps);
  assert.equal(result.tools[0].failure_reason_code,'TOOL_EXECUTION_FAILED');assert(!JSON.stringify(result).includes('PRIVATE_TOKEN'));
});
test('completed tool rows have no failure reason and malformed axe results have an explicit reason',()=>{
  for(const result of [normalizeAxe(axe),normalizeLighthouse(lighthouse)]){assert.equal(result.failure_reason_code,null);assert.equal(result.reason,null);}
  const invalid=normalizeAxe({});assert.equal(invalid.failure_reason_code,'AXE_NO_MEASUREMENTS');assert(invalid.reason);
});
test('CLI invalid/oversized input emits only a bounded sanitized JSON failure',()=>{
  const runner=fileURLToPath(new URL('../runner.mjs',import.meta.url));
  for(const input of ['{"url":"PRIVATE_SECRET"}', 'x'.repeat(LIMITS.inputBytes+1)]){
    const result=spawnSync(process.execPath,[runner],{input,encoding:'utf8',timeout:5000});
    assert.equal(result.status,2);assert.equal(result.stderr,'');assert.equal(JSON.parse(result.stdout).status,'failed');assert(!result.stdout.includes('PRIVATE_SECRET'));assert(Buffer.byteLength(result.stdout)<1024);
  }
});
test('package lock pins every downloadable package with integrity; direct versions have no ranges',async()=>{
  const lock=JSON.parse(await readFile(new URL('../package-lock.json',import.meta.url),'utf8'));
  assert.deepEqual(lock.packages[''].dependencies,{'axe-core':'4.14.1',lighthouse:'13.7.0',playwright:'1.65.2'});
  for(const [name,pkg] of Object.entries(lock.packages)){if(!name)continue;assert(pkg.version);assert(pkg.integrity?.startsWith('sha512-') || pkg.integrity?.startsWith('sha1-'));assert(pkg.resolved.startsWith('https://registry.npmjs.org/'));}
});

// Finding detail (#69): default "why" evidence and opt-in page-specific evidence.
const hostileAxe={violations:[{id:'button-name',help:'Buttons must have discernible text',description:'Name the button.',impact:'critical',helpUrl:'https://dequeuniversity.com/rules/axe/4.14/button-name',node_count:9,nodes:Array.from({length:9},(_,index)=>({target:[`html > body > button#PRIVATE_ID_${index}[data-user="PRIVATE_ATTR"]`],any:[{id:'button-has-visible-text',message:'PRIVATE_MESSAGE'},{id:'aria-label'},{id:'aria-labelledby'},{id:'role-presentation'},'non-empty-title',{id:'NOT VALID <script>'},{id:'x'.repeat(81)},{id:'future-check'}],all:[],none:[{id:'focusable-no-name'}],html:`<button data-token="PRIVATE_TOKEN" onclick="x()" style="a"><script>alert(1)</script>\u0000\u001b[31m ${'word '.repeat(5000)}</button>`,failureSummary:'Fix any of the following:\n  Element has PRIVATE_TEXT at https://user:pw@cdn.example.com/a.js?session=PRIVATE_Q#frag contact me@example.com'}))}],incomplete:[]};
test('axe default keeps per-element fixed check ids and explanations, never page text',()=>{
  const result=normalizeAxe(hostileAxe),finding=result.findings[0],serialized=JSON.stringify(result);
  assert.equal(result.finding_detail,false);
  assert.equal(finding.elements.length,LIMITS.selectors);assert.equal(finding.affected_elements,9);
  const element=finding.elements[0];
  assert.equal(element.selector,'html > body > button[id][attribute]');
  assert.deepEqual(element.fix_any,['button-has-visible-text','aria-label','aria-labelledby','role-presentation','non-empty-title','future-check']);
  assert.deepEqual(element.fix_all,['focusable-no-name']);
  assert.equal(finding.check_explanations['button-has-visible-text'],'Element does not have inner text that is visible to screen readers.');
  assert.equal(finding.check_explanations['future-check'],null);
  assert.equal(Object.keys(finding.check_explanations).length,7);
  assert.equal(element.evidence,undefined);
  for(const leak of ['PRIVATE_','<script','alert(','cdn.example.com','me@example.com','NOT VALID'])assert(!serialized.includes(leak),leak);
  assert(result.limitations.some(note=>note.includes('was not collected')));
});
test('axe check lists are bounded and malformed nodes or check lists are ignored',()=>{
  const many=Array.from({length:40},(_,index)=>({id:`check-${index}`}));
  const result=normalizeAxe({violations:[{id:'r',nodes:[null,'text',{target:42,any:'not-a-list',all:many,none:many},{}]}],incomplete:[]});
  const elements=result.findings[0].elements;
  assert.equal(elements.length,1);assert.equal(elements[0].selector,null);assert.deepEqual(elements[0].fix_any,[]);
  assert.equal(elements[0].fix_all.length,LIMITS.checksPerElement);
  assert.deepEqual(normalizeAxe({violations:[{id:'r',nodes:{not:'array'}}],incomplete:[null]}).findings[0].elements,[]);
});
test('axe opt-in evidence keeps bounded sanitized selector, HTML and failure summary',()=>{
  const result=normalizeAxe(hostileAxe,{detail:true}),element=result.findings[0].elements[0],evidence=element.evidence,serialized=JSON.stringify(result);
  assert.equal(result.finding_detail,true);
  assert.match(evidence.selector,/^html > body > button#PRIVATE_ID_0\[data-user=/);
  assert(evidence.html.length<=LIMITS.detailHtml);assert(evidence.html.endsWith('…'));
  assert(!/[\u0000-\u001f\u007f]/.test(evidence.html));assert(!evidence.html.includes('PRIVATE_TOKEN'));assert(evidence.html.includes('data-token="[redacted]"'));
  assert(evidence.failure_summary.length<=LIMITS.detailSummary);assert(!/[\n\u0000]/.test(evidence.failure_summary));
  assert(evidence.failure_summary.includes('https://cdn.example.com/a.js'));
  for(const leak of ['session=','PRIVATE_Q','#frag','user:pw','me@example.com'])assert(!serialized.includes(leak),leak);
  assert(result.limitations.some(note=>note.includes('must be reviewed before sharing')));
});
test('detail sanitizers drop non-web and credentialed URLs and redact token-like values',()=>{
  assert.equal(detailUrl('javascript:alert(1)'),null);assert.equal(detailUrl('data:text/html,x'),null);
  assert.equal(detailUrl('https://user:secret@example.com/x'),null);assert.equal(detailUrl('not a url'),null);
  assert.equal(detailUrl('https://example.com/a.js?token=1#x'),'https://example.com/a.js');
  assert(detailUrl('https://example.com/'+'a'.repeat(1000)).length<=LIMITS.detailUrl);
  assert.equal(detailText('id abcdef0123456789ABCDEF0123456789 end',200),'id [redacted] end');
  assert.equal(detailText('long-bem-class-name-without-digits-at-all',200),'long-bem-class-name-without-digits-at-all');
  assert.equal(detailText(42,200),null);assert.equal(detailText('\u0000\u0001',200),null);
});

const lighthouseDetail={lhr:{categories:{performance:{score:.4}},audits:{
  'cumulative-layout-shift':{id:'cumulative-layout-shift',title:'Cumulative Layout Shift',description:'d',score:.2,numericValue:0.3124,numericUnit:'unitless',displayValue:'0.312'},
  'largest-contentful-paint':{id:'largest-contentful-paint',title:'LCP',score:.3,numericValue:4812.5,numericUnit:'millisecond',displayValue:'<img src=x onerror=alert(1)> PRIVATE_TEXT'},
  'render-blocking-resources':{id:'render-blocking-resources',title:'Eliminate render-blocking resources',score:.5,numericValue:1230,numericUnit:'millisecond',displayValue:'Est savings of 1,230\u00a0ms',metricSavings:{LCP:900,FCP:1230,PRIVATE:5,TBT:-1},details:{type:'opportunity',overallSavingsMs:1230,overallSavingsBytes:'NaN',items:[{url:'https://cdn.example.com/app.css?v=PRIVATE_Q#x',wastedMs:600,totalBytes:12345},{url:'https://user:pw@cdn.example.com/a.js'},{url:'chrome-extension://abc/x.js',wastedMs:Infinity},null,'text']}},
  'layout-shifts':{id:'layout-shifts',title:'Avoid large layout shifts',score:0,displayValue:'3 layout shifts found',details:{items:Array.from({length:12},(_,index)=>({score:0.1+index/100,node:{type:'node',selector:`div#PRIVATE_${index} > img`,snippet:`<img src="https://img.example.com/a.png?sig=PRIVATE_SIG" alt="\u0007x">`,nodeLabel:'PRIVATE_LABEL'}}))}},
  'long-tasks':{id:'long-tasks',title:'Avoid long main-thread tasks',score:.5,displayValue:'2 long tasks found',details:{items:[{url:'https://example.com/main.js',duration:250.55,startTime:1000},{url:'https://example.com/b.js',duration:Infinity}]}},
  'total-byte-weight':{id:'total-byte-weight',title:'Avoid enormous network payloads',score:.4,numericValue:5242880,numericUnit:'byte',displayValue:'Total size was 5,120\u00a0KiB',details:{items:[{url:'https://example.com/huge.mp4',totalBytes:4000000}]}},
  'weird':{id:'weird',title:'Weird',score:.1,numericValue:'12',numericUnit:'millisecond',displayValue:'x'.repeat(500)},
}}};
test('lighthouse default measurement keeps validated values, thresholds and savings only',()=>{
  const result=normalizeLighthouse(lighthouseDetail,{device:'mobile'}),rows=Object.fromEntries(result.findings.map(row=>[row.id,row])),serialized=JSON.stringify(result);
  assert.equal(result.finding_detail,false);
  assert.equal(rows['cumulative-layout-shift'].measurement.threshold.good_at_most,0.1);
  assert.equal(rows['cumulative-layout-shift'].measurement.display_value,'0.312');assert.equal(rows['cumulative-layout-shift'].measurement.value,0.312);
  const lcp=rows['largest-contentful-paint'].measurement;
  assert.equal(lcp.display_value,'4.8 s');assert.equal(lcp.threshold.good_at_most,2500);assert.equal(lcp.threshold.display,'2.5 s');assert.equal(lcp.threshold.device,'mobile');assert.match(lcp.threshold.source_url,/^https:\/\/developer\.chrome\.com\//);
  const blocking=rows['render-blocking-resources'].measurement;
  assert.equal(blocking.display_value,'Est savings of 1,230 ms');assert.equal(blocking.savings_ms,1230);assert.equal(blocking.savings_bytes,null);assert.deepEqual(blocking.metric_savings,{FCP:1230,LCP:900});assert.equal(blocking.threshold,null);
  assert.equal(rows['total-byte-weight'].measurement.unit,'bytes');assert.equal(rows['total-byte-weight'].measurement.display_value,'Total size was 5,120 KiB');
  assert.equal(rows['layout-shifts'].measurement.display_value,'3 layout shifts found');assert.equal(rows['layout-shifts'].measurement.value,null);
  assert.equal(rows.weird.measurement,null);
  assert(rows['layout-shifts'].evidence===undefined);
  for(const leak of ['PRIVATE','onerror','<img','cdn.example.com','img.example.com'])assert(!serialized.includes(leak),leak);
  assert.equal(normalizeLighthouse(lighthouseDetail,{device:'desktop'}).findings.find(row=>row.id==='largest-contentful-paint').measurement.threshold.good_at_most,1200);
});
test('lighthouse display values must match fixed numeric patterns',()=>{
  for(const ok of ['1.2\u00a0s','120 ms','0.031','Est savings of 12\u00a0KiB','Root document took 600 ms','1 element found','12 long tasks found','Failed with HTTP status 404'])assert.notEqual(safeDisplayValue(ok),null,ok);
  for(const bad of ['Hello 12 ms','12 ms <b>','javascript:1','1 secret found','12 ms\nX','1'.repeat(200),null,12])assert.equal(safeDisplayValue(bad),null,String(bad));
  assert.equal(lighthouseMeasurement(null),null);assert.equal(lighthouseMeasurement({id:'x'}),null);
  assert.equal(lighthouseMeasurement({id:'first-contentful-paint',numericValue:-5,numericUnit:'millisecond'}),null);
  assert.equal(lighthouseMeasurement({id:'speed-index',numericValue:950,numericUnit:'millisecond'}).display_value,'950 ms');
  assert.equal(lighthouseMeasurement({id:'cumulative-layout-shift',numericValue:0.5,numericUnit:'millisecond'}).threshold,null);
  assert.deepEqual(Object.keys(LIGHTHOUSE_THRESHOLDS).sort(),['cumulative-layout-shift','first-contentful-paint','largest-contentful-paint','speed-index','total-blocking-time']);
});
test('lighthouse opt-in evidence keeps bounded URLs, selectors, snippets and numeric item fields',()=>{
  const result=normalizeLighthouse(lighthouseDetail,{detail:true}),rows=Object.fromEntries(result.findings.map(row=>[row.id,row])),serialized=JSON.stringify(result);
  assert.equal(result.finding_detail,true);
  assert.deepEqual(rows['render-blocking-resources'].evidence.items,[{url:'https://cdn.example.com/app.css',total_bytes:12345,wasted_ms:600}]);
  assert.equal(rows['render-blocking-resources'].evidence.items_total,5);
  const shifts=rows['layout-shifts'].evidence;
  assert.equal(shifts.items.length,LIMITS.detailItems);assert.equal(shifts.items_total,12);
  assert.equal(shifts.items[0].layout_shift_score,0.1);assert.equal(shifts.items[0].selector,'div#PRIVATE_0 > img');
  assert.equal(shifts.items[0].html,'<img src="https://img.example.com/a.png" alt=" x">');
  assert.deepEqual(rows['long-tasks'].evidence.items,[{url:'https://example.com/main.js',duration_ms:250.6,start_time_ms:1000},{url:'https://example.com/b.js'}]);
  assert.equal(rows['cumulative-layout-shift'].evidence,undefined);
  for(const leak of ['PRIVATE_Q','PRIVATE_SIG','PRIVATE_LABEL','user:pw','chrome-extension','\u0007'])assert(!serialized.includes(leak),leak);
});
test('finding_detail config is boolean-only and reaches the report and normalizers',async()=>{
  assert.equal(validateConfig(config).finding_detail,false);
  assert.equal(validateConfig({...config,finding_detail:true}).finding_detail,true);
  for(const value of ['yes',1,null,{}])assert.throws(()=>validateConfig({...config,finding_detail:value}),ConfigError);
  const plain=await runAudit({...config,tools:['axe']},adapters().deps);
  assert.equal(plain.finding_detail,false);assert(!JSON.stringify(plain).includes('PRIVATE_'));
  const detailed=await runAudit({...config,tools:['axe'],finding_detail:true},adapters().deps);
  assert.equal(detailed.finding_detail,true);assert.equal(detailed.tools[0].finding_detail,true);
  assert.match(detailed.tools[0].findings[0].elements[0].evidence.html,/PRIVATE_FULL_HTML/);
});
test('oversized opt-in evidence is dropped before any finding is omitted',()=>{
  const rule={...hostileAxe.violations[0],help:'🟩'.repeat(40),description:'🟧'.repeat(40)};
  const tool=normalizeAxe({violations:Array.from({length:100},()=>rule),incomplete:Array.from({length:100},()=>rule)},{detail:true});
  const report={schema_version:'1.0',status:'completed',device:'mobile',finding_detail:true,tools:[tool],limitations:[]};
  assert(Buffer.byteLength(JSON.stringify(report))>LIMITS.outputBytes);
  const bounded=JSON.parse(serializeReport(report)),result=bounded.tools[0];
  assert.equal(result.findings.length,100);assert.equal(result.manual_checks.length,100);
  assert(result.coverage.evidence_omitted>0);assert(result.limitations.some(note=>note.includes('opt-in finding evidence was omitted')));
  assert(result.findings[0].elements[0].fix_any.length>0);
});
test('normalized finding shapes match the published website results schema',async t=>{
  let schema;
  try{schema=JSON.parse(await readFile(new URL('../../../../../schemas/website-results-v1.schema.json',import.meta.url),'utf8'));}catch{t.skip('schema is only present in a source checkout');return;}
  const defs=schema.$defs;
  const check=(name,value)=>{
    const definition=defs[name],keys=Object.keys(value);
    for(const key of definition.required || [])assert(keys.includes(key),`${name} missing ${key}`);
    if(definition.additionalProperties===false)for(const key of keys)assert(Object.hasOwn(definition.properties,key),`${name} unexpected ${key}`);
  };
  for(const detail of [false,true]){
    for(const finding of [...normalizeAxe(hostileAxe,{detail}).findings,...normalizeLighthouse(lighthouseDetail,{detail}).findings]){
      check('Finding',finding);
      if(finding.measurement){check('Measurement',finding.measurement);if(finding.measurement.threshold)check('Threshold',finding.measurement.threshold);}
      for(const element of finding.elements || []){check('AxeElement',element);if(element.evidence)check('AxeEvidence',element.evidence);}
      if(finding.evidence){check('LighthouseEvidence',finding.evidence);for(const item of finding.evidence.items)check('LighthouseItem',item);}
    }
  }
});
