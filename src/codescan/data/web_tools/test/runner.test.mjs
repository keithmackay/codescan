import test from 'node:test';
import assert from 'node:assert/strict';
import { writeFile, stat, readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { browserOptions, CHROMIUM, ConfigError, LIMITS, normalizeAxe, normalizeLighthouse, resourceUrlAllowed, runAudit, selectorHint, serializeReport, validateConfig, VERSIONS } from '../runner.mjs';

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

function adapters({fail=false,requests=[],browserVersion=CHROMIUM.version}={}){
  const observed={profiles:[],options:[],closed:0,routed:[],websocket:false};let routeHandler;
  const page={goto:async()=>{for(const [url,method] of requests){const entry={url,method};await routeHandler({request:()=>({url:()=>url,method:()=>method}),abort:async()=>{entry.action='abort';},continue:async()=>{entry.action='continue';}});observed.routed.push(entry);}if(fail)throw new Error('PRIVATE_TOOL_ERROR https://target/?token=secret');},evaluate:async source=>typeof source==='string'?null:axe};
  const context={browser:()=>({version:()=>browserVersion}),route:async(pattern,handler)=>{assert.equal(pattern,'**/*');routeHandler=handler;},routeWebSocket:async(pattern,handler)=>{observed.websocket=typeof handler==='function';},on:()=>{},newPage:async()=>page,close:async()=>{observed.closed++;}};
  return {observed,deps:{chromium:{launchPersistentContext:async(profile,options)=>{observed.profiles.push(profile);observed.options.push(options);await writeFile(join(profile,'DevToolsActivePort'),'49153\n/browser/local\n');return context;}},axe:{source:'trusted axe source'},lighthouse:async(url,options)=>{assert.equal(url,config.url);assert.equal(options.port,49153);assert.equal(options.hostname,'127.0.0.1');return lighthouse;}}};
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
