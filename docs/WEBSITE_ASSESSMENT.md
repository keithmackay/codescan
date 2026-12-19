# Assess a public website

`codespyglass-web` examines a public web page without a Git checkout or access to the
company's source code. It loads the page in a fresh browser session and writes
its own website report. Repository analysis and its five-point metric ratings
remain separate.

The first version assesses **one URL and one device profile per run**. It does
not crawl the whole website, sign in, submit forms, test a purchase journey or
measure whether representative people can use the product successfully.

## Start a scan

Local Lighthouse and axe-core are optional downloads. First install
[Node.js](https://nodejs.org/en/download) **22.19 or later**, including npm, and
make sure `node --version` works in the terminal. Prepare the locked tools once:

```shell
codespyglass-web tools prepare
codespyglass-web tools status
codespyglass-web https://example.com --output website-results --open
```

Without tool flags, the scan runs **local Lighthouse and axe-core**. Preparing
is explicit; normal scans never install missing tools. A missing runtime or
failed check produces an unavailable/partial result, not an invented clean
score. The default output folder is new for each run. Use a fresh `--output`
folder for each snapshot you want to keep.

The portable CodeSpyglass launchers expose the same commands, so a separate Python
installation is unnecessary:

```shell
# macOS / Linux, from the extracted CodeSpyglass folder
bash codespyglass.sh web tools prepare
bash codespyglass.sh web https://example.com --output website-results --open
```

```powershell
# Windows PowerShell, from the extracted CodeSpyglass folder
.\CodeSpyglass.cmd web tools prepare
.\CodeSpyglass.cmd web https://example.com --output website-results --open
```

Select checks or a device explicitly:

```shell
codespyglass-web https://example.com --lighthouse --device mobile --output mobile-results
codespyglass-web https://example.com --axe --device desktop --output desktop-accessibility
codespyglass-web https://example.com --pagespeed --output hosted-results
codespyglass-web https://example.com --all --output all-checks --open
```

Add `--finding-detail` to keep page-specific evidence for each local finding
(see [Why each fix was flagged](#why-each-fix-was-flagged)):

```shell
codespyglass-web https://example.com --finding-detail --output detailed-results
```

`--pagespeed` alone runs only the hosted Google check. `--all` includes it as well
as both local tools. These choices send the target URL to Google. API access and
limits depend on Google's service; this is not an unlimited local FOSS check.
Set `PAGESPEED_API_KEY` in the environment if needed; do not put the key in the
URL or report. The adapter reads that variable without copying it into results.
Google documents keyless access and recommends a key for frequent automated
requests. [PageSpeed API guide](https://developers.google.com/speed/docs/insights/v5/get-started).

For prompts, including run-contact collection, use:

```shell
codespyglass-web --interactive --open
```

Interactive runs save the validated contact on this computer. On later runs,
they show the saved details and ask whether to use them. Choose No to enter and
save a replacement; a blank replacement phone clears the previous number.
Cancelling contact entry preserves the saved profile. Website and repository
runs share this local contact file. [Contact storage and removal](GETTING_STARTED.md#who-to-contact-about-a-run)
describes its location and permissions.

Unattended runs do not prompt or silently reuse saved details. Supply a complete
name/email and optionally phone, explicitly add `--use-saved-contact`, or omit
all contact options. The saved-contact flag cannot be combined with individual
contact fields, and it fails clearly if no valid profile is available. Complete
unattended contact flags affect the current report without updating the saved
profile. Contact details appear in local JSON and the report header; they are
not sent to Google.

```shell
codespyglass-web https://example.com --contact-name "Example Owner" --contact-email owner@example.invalid --output website-results
```

## What each tool contributes

| Check | Evidence | How to interpret it |
|---|---|---|
| Local Lighthouse | Performance, accessibility, best-practices and SEO category scores; measured loading/layout metrics; failed and manual audit records | One lab observation under the recorded browser/device conditions |
| axe-core | Accessibility rule findings, impact labels, affected-element counts, structural selector hints and incomplete checks | Actionable automated leads plus items requiring human judgement; no numeric score is invented |
| Google PageSpeed Insights | A separate hosted Lighthouse lab run, plus page/origin field data when supplied by the response | Keep hosted lab scores distinct from local scores and from real-user data |

**axe-core is the preferred additional accessibility engine** here: it provides
traceable rule IDs, repair guidance, affected elements and incomplete results,
and fits the Playwright browser workflow already used by the local tools.
Playwright's official accessibility guide demonstrates axe integration and
recommends combining automation with manual assessment and inclusive user
research. [Playwright accessibility testing](https://playwright.dev/docs/accessibility-testing).

This is a selection for this tool, not a claim that one engine covers every
accessibility need. W3C explains that evaluation tools assist human judgement
and can miss problems or report misleading results. An automated pass does not
establish WCAG conformance. [W3C tool-selection guidance](https://www.w3.org/WAI/test-evaluate/tools/selecting/).

Lighthouse and axe may flag the same underlying issue. Their counts are retained
with tool attribution, not summed into a unique issue count or averaged into a
new accessibility grade. Lighthouse's accessibility score excludes some manual
and best-practice checks. [Lighthouse accessibility scoring](https://developer.chrome.com/docs/lighthouse/accessibility/scoring).

## Read the report

The output folder contains **report.html**, **report.md** (the same fix order as
text) and **results.json**. Keep the files together. The report is offline HTML with no remotely loaded scripts, fonts or
analytics; opening the assessed site or a rule-help link is an explicit external
navigation.

Start with the page/device/check status and the compact score table. Upstream
scores keep their **0–100** scale and are separate observations; they are not
CodeSpyglass's repository five-point grades, and no overall site score is calculated.
The first three higher-impact findings appear as starting points. Expand the
remaining findings, confirm them in context, follow the rule guidance, repair
and rerun the affected task. axe impact is not a confirmed business-risk rating. Lighthouse does not supply the same impact labels; its findings retain the individual audit score with severity unknown.

Each tool retains its version, environment, reason for any failure, measurements,
coverage and limitations. Expand **Environment and coverage, including blocked
requests** to inspect proxy/browser exclusions or incomplete audits. Missing
resources can change both accessibility and performance observations. Review
**What still needs human review** for keyboard, screen-reader, reflow/readability
and representative-user tasks.

### Why each fix was flagged

Each fix, in the opening **Fix in this order** list, the full findings and
report.md, has a **Why this was flagged for this site** block.

By default it contains only numbers and fixed wording, so it is as private as
the rest of the report:

- **Lighthouse**: the measured value (for example LCP 4.8 s or CLS 0.31) and, for
  the five lab metrics, the "good" threshold for the device: values at or below
  Lighthouse 13.7.0's scoring control point score 0.9. Mobile: FCP 1.8 s, LCP 2.5 s,
  Speed Index 3.4 s, TBT 200 ms, CLS 0.1. Desktop: FCP 0.9 s, LCP 1.2 s, Speed Index
  1.3 s, TBT 150 ms, CLS 0.1 ([Lighthouse performance scoring](https://developer.chrome.com/docs/lighthouse/performance/performance-scoring)).
  Other audits show a threshold only when Lighthouse has one; none is invented.
  Potential savings (ms, KiB and per-metric) appear when the audit reports them
  as numbers. Lighthouse's display text is kept only when it matches a fixed
  numeric template; otherwise it is rebuilt from the numbers.
- **axe-core**: for each of the first five affected elements, the structural
  selector hint and the failing checks by axe check ID (for example
  `button-has-visible-text` or `aria-label`), grouped as "fix at least one of" or
  "fix all of", with a short explanation from a reviewed table of axe-core 4.14.1
  checks. An unknown check shows its ID only.

**Opt-in finding detail.** `--finding-detail` (or yes to the interactive
question) also keeps page-specific evidence for local Lighthouse and axe-core
findings: element selectors, HTML excerpts of up to 200 characters, resource URLs
(HTTP(S) only, without query strings, fragments or credentials), axe failure
summaries and up to five Lighthouse detail items per audit (which elements
shifted and by how much, the heaviest resources with their sizes and savings,
long tasks with durations). Values are bounded, control characters removed and
likely tokens or credential-named attribute values replaced with `[redacted]`;
if the runner output would exceed its size limit, evidence is dropped before any
finding. The evidence is shown as text, never as live links. Hosted PageSpeed
rows keep measurements only.

The report and results.json (`finding_detail.included`) state whether detail
was included, so a missing excerpt is never read as "nothing found". Detail can
contain page text, names, internal identifiers or URLs that are not obvious from
the public page: review the whole report before sharing it, as described in
[Privacy](PRIVACY.md#website-reports-and-opt-in-finding-detail). The guided
`codespyglass start` flow does not offer this option; use the website command.

**Complete scan data** includes a readable nested inspector, the complete JSON
inside the HTML, and a JSON download link. Unknown or unavailable measurements
stay unknown. A partial run with no findings does not establish a clean page.

## Lab data and real-user data

Local Lighthouse and hosted PageSpeed are both lab measurements; do not count
the hosted run as an independent second measure of the same risk or average the
scores. Tool/browser versions, network conditions, hardware, device settings and
page changes affect comparisons. Repeated snapshots should match those
conditions as closely as possible; compare each source separately.

PageSpeed's optional CrUX data describes real-user observations with a page or
origin scope. The report retains that distinction, device segment, available
percentiles/distributions and any supplied period. If the provider does not
supply a period or field measurements, the report says so; absence is not a low
performance score. Preserve the provider's native metric units rather than
comparing unlike lab/field values.

Google plans to remove field data from PageSpeed and recommends the dedicated
CrUX/CrUX History APIs. Direct CrUX history collection and automated snapshot
comparisons remain future work; the current integration preserves any field
data present in the PageSpeed response. [PageSpeed API guidance](https://developers.google.com/speed/docs/insights/v5/get-started),
[CrUX History API](https://developer.chrome.com/docs/crux/history-api).

## Public targets, execution and data handling

Targets must be public HTTP(S) pages. Credentials in URLs, target query strings,
local/private destinations and unsupported schemes are rejected; fragments are stripped.
Target checks and the public proxy validate destination DNS/IPs and connect to
approved numeric addresses. Redirect/resource requests are subject to the
public-target controls. Do not supply login cookies or a company credential;
the CLI does not accept them.

Local tools use fresh browser processes with Chromium sandboxing enabled;
preparation does not disable the sandbox to make an unsupported environment
appear to work. The runner blocks downloads, service workers, WebSockets and
non-read HTTP methods, and uses bounded tool output/time/resource handling.
Public resource query strings may be used transiently to load normal pages but
are not retained in normalized results. These controls are **not an OS network
sandbox**; HTTPS proxy tunnels are opaque, and untrusted page JavaScript runs in
the browser. The browser and the target's public resources still use the network.

By default, local reports retain bounded normalized rule descriptions, structural selector
hints, failing axe check IDs and measurements, without page HTML excerpts, screenshots, page text,
network bodies, headers, cookies or raw browser errors. Selector IDs, classes
and attribute values are omitted; the hints may match several elements and need
investigation in the live page. Complete target URLs and supplied contact are
intentionally visible in the report. `--finding-detail` adds bounded page
evidence (selectors, HTML excerpts, resource URLs without queries); it stays in
the local report files and is not sent anywhere. Review the artifacts before sharing.

PageSpeed sends the public URL/device choice to Google and runs on Google's
infrastructure. This is a separate explicit choice from running local checks.
CodeSpyglass does not upload local reports/source or send the run contact to Google.
An alternate `--browser PATH` is an advanced override: its actual version/source
and comparison limits must remain visible; it is not equivalent to the prepared
browser merely because it launches.

## Free/open-source licenses and notices

The reviewed local package pins are below, checked against official upstream
sources on **2026-12-07**. Installed versions and the actual browser version are
recorded in each assessment; updates require a reviewed lock change.

| Component | Reviewed pin | License/source |
|---|---|---|
| Lighthouse | 13.7.0 | [Apache-2.0 license](https://github.com/GoogleChrome/lighthouse/blob/v13.7.0/LICENSE), [release](https://github.com/GoogleChrome/lighthouse/releases/tag/v13.7.0) |
| axe-core | 4.14.1 | [MPL-2.0 license](https://github.com/dequelabs/axe-core/blob/v4.14.1/LICENSE), [third-party notices](https://github.com/dequelabs/axe-core/blob/v4.14.1/LICENSE-3RD-PARTY.txt) |
| Playwright | 1.65.2 | [Apache-2.0 license](https://github.com/microsoft/playwright/blob/v1.65.2/LICENSE), [release](https://github.com/microsoft/playwright/releases/tag/v1.65.2) |
| Chromium / prepared browser | Revision/version tied to the Playwright lock | [Chromium BSD-style license](https://chromium.googlesource.com/chromium/src/+/refs/heads/main/LICENSE); browser dependencies have additional terms |
| PageSpeed Insights | Hosted v5 API; its Lighthouse version is recorded separately | Google service/API terms, not a locally redistributed FOSS analyzer |

Preserve upstream copyright, license and applicable NOTICE/third-party files
when redistributing the downloaded tool environment or browser. Apache-2.0
requires its distribution conditions/notices; MPL-2.0 has file-level source
availability obligations for covered files and modifications, rather than
blanket relicensing of all independent CodeSpyglass files. Chromium's top-level
license does not replace its third-party notices. These summaries describe the
reviewed sources; they do not establish that every possible redistribution
configuration has completed a licensing review.

The Python wheel ships the runner/lock/notices, not downloaded `node_modules`
or browser binaries. Explicit preparation downloads unmodified packages and a
browser into CodeSpyglass-owned storage, retaining package/browser notices. The
repository preserves direct-tool license texts and notices in
[`data/web_tools/NOTICES.md`](../src/codespyglass/data/web_tools/NOTICES.md). Its lock
records transitive package versions and integrity digests; those packages keep
their own license obligations. [Lighthouse license](https://github.com/GoogleChrome/lighthouse/blob/v13.7.0/LICENSE),
[axe-core license](https://github.com/dequelabs/axe-core/blob/v4.14.1/LICENSE),
[Playwright license](https://github.com/microsoft/playwright/blob/v1.65.2/LICENSE).

## Initial scope and remaining work

This release provides a single-page, unauthenticated snapshot. Authenticated
journeys, whole-site crawling, direct CrUX/history APIs, automatic historical
comparison, Google Trends context, broader browser/platform acceptance and a
whole-distribution review remain separate work. A useful diligence deliverable
combines these automated leads with human accessibility review and user research.

## When a check cannot run

Unavailable evidence is kept separate from a poor website score. Each failed
check includes a short explanation, a stable reason code and available next
steps. Expand **Connection or service details** for sanitized service/quota
metadata; the report never needs to display the provider’s raw error body.

| Diagnostic | Next step |
|---|---|
| Browser certificate authority or hostname error | Confirm the intended URL, certificate chain and hostname binding with the site owner; if a network security proxy intervenes, compare its diagnosis with the network administrator. |
| Python could not verify a certificate | CodeSpyglass uses the existing operating-system trust store via a dedicated TLS context. Certificate and hostname verification stay required; no certificate is installed and no global trust setting is changed. Investigate a remaining certificate rejection rather than disabling verification. |
| PageSpeed `zero_daily_quota` | Configure a PageSpeed API key for an authorized Google Cloud project with the API enabled and available nonzero quota. Repeating the unchanged request cannot overcome a zero daily allowance. |
| PageSpeed `rate_limited` | Respect the applicable quota and retry after the limit resets. |
| API disabled, invalid or restricted key | Review the named Google API/key configuration in the authorized project. Enable only the required service and restrict a dedicated key to PageSpeed; do not publish the key. |

PageSpeed’s two documented Google API hostnames use the same service and quota;
switching between them is not a quota remedy. Existing Google Cloud CLI access
may require the account holder to reauthenticate before project/API/key settings
can be inspected. CodeSpyglass does not silently select a cloud project, create
credentials, enable APIs or change billing. The normal public
[PageSpeed web interface](https://pagespeed.web.dev/) is a separate user-facing
workflow; manually exported evidence must retain that source and its actual
settings rather than being relabeled as a successful API run.

Native certificate validation uses the platform’s existing trust policy:
[truststore documentation](https://truststore.readthedocs.io/en/latest/). The
Google setup steps and quota/key choices are documented in the
[PageSpeed guide](https://developers.google.com/speed/docs/insights/v5/get-started)
and [current REST reference](https://developers.google.com/speed/docs/insights/rest).
For an Azure default-hostname certificate or 404 response, the site owner should
review the custom hostname and certificate binding using
[Azure’s troubleshooting guide](https://learn.microsoft.com/en-us/troubleshoot/azure/app-service/connection-issues-with-ssl-or-tls/troubleshoot-custom-domain-issues-azure-app-service).
