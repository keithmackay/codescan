# Optional website audit runtime

This packaged data folder (`src/codespyglass/data/web_tools` in a source checkout) supports CodeSpyglass’s separate public-website assessment. It does not read a target checkout or run its build/test scripts. The Python `codespyglass-web` command owns consent, public DNS/IP validation, the forward proxy, overall deadlines, output limits and report generation.

The exact dependency tree is in `package-lock.json`. Preparation is explicit:

```sh
npm ci --ignore-scripts --no-audit --no-fund
node node_modules/playwright/cli.js install chromium
```

These commands run only in CodeSpyglass’s managed tools directory. The first installs locked JavaScript packages without package lifecycle scripts; the second explicitly downloads Chromium revision **1255 / Chrome 159.0.8154.6**, specified by the locked `playwright-core/browsers.json`. The runner checks the default browser version and records the actual browser/version source per tool. Browser downloads remain a separate opt-in network step. Node.js 22.19 or newer is required. Linux may additionally need documented system browser libraries; no root/system installer runs automatically.

Run the dependency-free fixture tests with `npm test`. Live public-page acceptance is separate and must use CodeSpyglass’s Python proxy. There is no private-target bypass in this runner.

## Process contract

Use `node runner.mjs --config /absolute/owned-config.json`, or pass the same JSON on stdin:

```json
{
  "url": "https://example.com/",
  "tools": ["lighthouse", "axe"],
  "device": "mobile",
  "proxy_server": "http://127.0.0.1:49152"
}
```

The loopback proxy is mandatory. An optional absolute `browser_executable_path` can select a separately prepared compatible Chromium/Chrome binary; this is not the pinned default and may change results. Arbitrary browser flags, cookies, credentials, profile paths and environment hooks are not accepted. The initial URL cannot contain credentials, a query or custom port; fragments are discarded. Resource query strings are permitted transiently, never copied into normalized results. IPv6 literals are conservatively blocked, while public domains with IPv6 addresses can be resolved and pinned by the Python proxy.

Each tool launches its own new Chromium process/profile with `chromiumSandbox: true`. The runner never retries with the sandbox disabled. Temporary profiles are deleted in `finally`. Chromium is configured to use only the supplied HTTP proxy, including loopback targets, with QUIC/non-proxied WebRTC disabled and local hostname resolution blocked. Playwright intercepts requests, allows only HTTP(S) public-looking resource URLs and GET/HEAD/OPTIONS, blocks WebSockets and service workers, and disables downloads. The proxy remains the authority for every destination’s public DNS/IP checks and numeric-IP connection pinning. These controls are **not an OS network sandbox**. HTTPS CONNECT tunnels are opaque to the proxy; page JavaScript and automated tool/browser code execute in the fresh browser. Requests blocked by policy make the tool result partial.

Stdout contains one normalized JSON document (maximum 512 KiB), with per-tool `completed`, `partial` or `failed` status, tool versions, device, scores/typed metrics, actionable rules and human-review checks. There are at most 100 findings and 100 manual checks per tool; omissions and blocked requests are counted. Individual findings include publisher rule IDs/help links, impact, affected-node counts and bounded structural selector hints. Lighthouse findings add a `measurement` (numeric value, a display string only if it matches a fixed numeric template, the fixed "good" threshold for the five lab metrics, and numeric savings). axe findings add per-element `elements` (structural hint plus failing check IDs matching `^[a-z0-9-]{1,80}$`) and `check_explanations` from the reviewed table in `runner.mjs`; axe check messages never leave the page because they can interpolate page data. Selector identifiers, class names and attribute values are omitted; HTML snippets, page text, screenshots, request/response bodies, headers and raw error logs are not retained.

The optional boolean config key `finding_detail` (default `false`) adds bounded `evidence`: axe node selectors, HTML excerpts (200 characters) and failure summaries (400), and up to five Lighthouse detail items per audit (URL without query/fragment/credentials, selector, HTML excerpt and numeric fields). Likely tokens and credential-named attribute values are redacted and control characters removed. If the output would exceed 512 KiB, evidence is dropped (counted in `coverage.evidence_omitted`) before any finding is. The Python caller must still apply its process deadline/output limit and terminate the process group if needed.

Lighthouse is a one-run **lab** estimate, not real-user field data. axe-core incomplete results and other manual checks need human review. Neither tool establishes usability, accessibility conformance or the absence of defects. Fresh unauthenticated profiles cannot assess signed-in or personalized flows.

## Dependencies and notices

| Tool | Exact version | License | Primary documentation |
|---|---|---|---|
| Lighthouse | 13.7.0 | Apache-2.0 | [Node module and result API](https://github.com/GoogleChrome/lighthouse/blob/main/docs/readme.md), [package](https://www.npmjs.com/package/lighthouse) |
| axe-core | 4.14.1 | MPL-2.0 | [API and result definitions](https://github.com/dequelabs/axe-core/blob/develop/doc/API.md), [license](https://github.com/dequelabs/axe-core/blob/v4.14.1/LICENSE) |
| Playwright | 1.65.2 | Apache-2.0 | [browser launch/proxy/sandbox options](https://playwright.dev/docs/api/class-browsertype), [request routing](https://playwright.dev/docs/api/class-browsercontext#browser-context-route), [package](https://www.npmjs.com/package/playwright) |

Packages and Chromium are downloaded unmodified during explicit preparation. Their license/notice files remain in the installed packages/browser distribution; the lock records exact versions, registry locations and integrity digests for transitive dependencies. The `licenses` folder also preserves the direct tools’ upstream license texts and available notices; see [NOTICES.md](NOTICES.md) for Chromium and redistribution notes. Browser and tool updates require a reviewed lock update and repeat acceptance. No third-party implementation source is vendored in this folder.
