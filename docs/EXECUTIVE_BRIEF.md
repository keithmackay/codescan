# Executive brief, working-practice insights and optional AI review

Status: implemented on the `feature/executive-brief` branch, not merged to main and awaiting
owner acceptance. Recorded as the interstitial Drop-in phase P37 in
[`docs/plans/PHASES_SUMMARY.md`](plans/PHASES_SUMMARY.md) and
[`docs/plans/IMPLEMENTATION_PLAN.md`](plans/IMPLEMENTATION_PLAN.md); requirements are in
[`docs/specs/EXECUTIVE_BRIEF_SPEC.md`](specs/EXECUTIVE_BRIEF_SPEC.md). Thresholds are open for review.

## What a reader sees first

`report.html` now opens with a one-screen brief. Everything the report showed before is still
there, collapsed under **Show the full assessment**.

1. **Overall grade and one-line verdict**, A (healthy) to E (critical).
2. **Scorecard** for eight areas: security, testing, code health, architecture, delivery process,
   team and knowledge, dependencies, documentation. An area with no evidence shows `?` and is left
   out of the overall grade; it is never assumed healthy. Each tile below A opens to show
   **To reach A** (see [Path to A](#path-to-a)).
3. **What is good** and **Biggest risks**.
4. **Fix in this order**: a numbered list ordered by severity, then area. Each item opens to show
   why it matters, how to fix it, where to start and a link to the evidence.
5. **How the team works**: tiles inferred from Git history and, when selected, pull requests and
   issues.
6. **How the modules connect**: a module dependency map.
7. **Where change and risk meet**: complex files that change often, single-author modules, and
   files that change together without an import link.

The report ends, after the full assessment, with **Thresholds used in this report**.

The website report (`codescan-web`) opens the same way: upstream scores as tiles, what is good,
biggest risks, and findings in fix order. It still shows no combined score.

Every statement is labelled by basis. Unlabelled statements are measured counts. **Inferred**
marks a heuristic. **AI-written** marks model output.

## Commands

```shell
# Local only: brief, Git working-practice insights and module map
codescan scan PATH --output OUT

# Add pull-request and issue flow from GitHub (opt-in, network)
codescan scan PATH --output OUT --hosted github

# Add pull-request and work-item flow from Azure DevOps Services (opt-in, network)
ADO_TOKEN=... codescan scan PATH --output OUT --hosted azure-devops

# Both providers: repeat the flag or use a comma list. Only selected providers are contacted.
codescan scan PATH --output OUT --hosted github,azure-devops

# Azure DevOps: read the threads of at most N newest merged pull requests per repository for
# time to first review and the self-merge share (one request each; default 50; 0 skips both)
codescan scan PATH --output OUT --hosted azure-devops --hosted-review-threads 0

# Azure DevOps: choose the pipeline and policy groups collected once per project (default all;
# each needs its own read scope, and one the token lacks is reported as not collected)
codescan scan PATH --output OUT --hosted azure-devops --hosted-signals branch-policies,pipelines
codescan scan PATH --output OUT --hosted azure-devops --hosted-signals none

# Add AI interpretation through the signed-in Claude Code CLI (opt-in; sends file paths,
# measured values and commit subjects, but no source text)
codescan scan PATH --output OUT --llm claude-cli [--llm-model sonnet]

# Or call the Anthropic Messages API directly with ANTHROPIC_API_KEY (api.anthropic.com);
# --llm-model needs a full model id here (default claude-sonnet-5-5)
codescan scan PATH --output OUT --llm anthropic-api [--llm-model claude-sonnet-5-5]

# Also let the model see bounded, credential-masked source excerpts (separate opt-in,
# requires --llm; enables security triage and code-aware summaries)
codescan scan PATH --output OUT --llm claude-cli --llm-excerpts   # or --llm anthropic-api

# Leave out the Git working-practice insights
codescan scan PATH --output OUT --no-insights

# Change the thresholds behind grades and signals
codescan scan PATH --output OUT --thresholds my-thresholds.json
```

`--minimal` also omits the Git working-practice insights. The brief and module map are still
produced because they read only files already in scope.

## What is collected and what leaves the machine

| Feature | Default | Reads | Sent off the machine | Stored in results |
|---|---|---|---|---|
| Brief and grades | on | existing scan results | nothing | grades, ordered actions |
| Git working-practice insights | on (off with `--minimal` or `--no-insights`) | local `git log`, refs and tags | nothing | counts, shares and durations only |
| Module map | on | import statements in source files | nothing | module names, relative paths, counts |
| Pull requests and issues | off (`--hosted github`) | GitHub GraphQL API | owner/repository name and a read token (`GITHUB_TOKEN`, `GH_TOKEN` or the `gh` login) to `api.github.com` | counts and durations only |
| Pull requests and work items | off (`--hosted azure-devops`) | Azure DevOps REST API 7.1: pull-request list, pull-request threads (capped), WIQL query and work-items batch | organization, project and repository names, pull-request ids, a work-item query naming the project and excluded types, and a credential (`ADO_TOKEN` personal access token as Basic auth, or an `az account get-access-token` Microsoft Entra token as Bearer) to `dev.azure.com` | counts and durations only |
| Pipeline and policy evidence | with `--hosted azure-devops` (narrow with `--hosted-signals`) | Azure DevOps branch policies, pipeline definitions and runs, Analytics OData, test runs, approvals and run timelines (sampled), Advanced Security enablement and alerts | the credential plus repository, pipeline and run ids and fixed queries to `dev.azure.com`; OData queries naming Microsoft pipeline, task and test fields, Microsoft deploy task names and a start date to `analytics.dev.azure.com`; repository ids to `advsec.dev.azure.com` | counts, shares, durations, dates and Microsoft task names only |
| AI review | off (`--llm claude-cli` or `--llm anthropic-api`) | file names, measured values and commit subjects; no source text | relative file paths, module names, sizes, dependency edges, measured values and up to 200 recent commit subjects, to the model provider: Anthropic through the signed-in `claude` CLI, or `api.anthropic.com` with `ANTHROPIC_API_KEY` (never reported; stored only if you save it in CodeScan's owner-only `.env`) | model text, labelled AI-written; `files_excerpted` is 0 |
| AI review with excerpts | off (`--llm claude-cli --llm-excerpts` or `--llm anthropic-api --llm-excerpts`) | the above plus bounded source excerpts | the above plus excerpts from a few dozen files, with likely credentials masked | model text, labelled AI-written |

Author e-mail addresses are used in memory to count accounts and concentration. No name, e-mail,
login, branch name, tag name, commit subject, pull-request title or issue title is written to any
report artifact. GitHub and Azure DevOps Services are collected for pull requests and issues,
each only when selected. A repository on a provider that was not selected is reported as
unavailable with the reason "Not requested"; repositories on other hosts (GitLab, Bitbucket,
on-premises Azure DevOps Server) are reported as unavailable with the reason. The stored `hosted`
block lists the selected `providers`, a `provider`, `status` and `reason` per repository, and a
`data_transfer` sentence naming each host actually contacted. When two or more repositories on
one provider return data, a `combined` block pools their records (Azure DevOps work items counted
once per project) and the brief reads that instead of the single busiest repository.

Azure DevOps account ids from `createdBy`, reviewers and thread comments are compared
in memory to tell the author from reviewers and are then discarded. The API returns display
names, e-mail addresses and pull-request titles in the same responses; none of them is stored.
The personal access token needs Code (Read) and Work Items (Read). Without `ADO_TOKEN`, CodeScan
asks the signed-in Azure CLI for a token (`az account get-access-token --resource
499b84ac-1321-427f-aa17-267ca6975798`, the resource id from Microsoft's "Use Microsoft Entra
tokens" page). Tokens are only placed in the request header and are never logged or written to a
report. CodeScan stores a token only when you save it, in its owner-only credentials file outside
the scanned project (see [Saving the token or key](../README.md#saving-the-token-or-key-in-the-env-file)).

Without `--llm-excerpts` no source text is sent. Commit subjects are not source code but are still
sent, and can contain names or ticket text. The stored `llm` block records `excerpts_sent`, a
`data_transfer` sentence for the mode used and a `task_status` per task (`completed`, `partial`,
`failed`, `no_input` for "nothing to analyse", `skipped_needs_excerpts`), so a skipped step is
never mistaken for "no issues found".

Before an excerpt is sent to a model, values that look like credentials and long opaque literals
are masked. This is pattern-based and cannot guarantee that nothing sensitive is included, so
do not use `--llm-excerpts` on code you may not share with the provider. The `claude` CLI runs with tools
disabled, without user or project settings, from an empty directory. Model replies are parsed as
JSON, reduced to expected fields, length-limited and HTML-escaped. Replies are cached under
`~/.cache/codescan/llm` (or `XDG_CACHE_HOME`) by prompt hash, so an unchanged scan makes no new
request. In a nested scan the model runs once, on the overall report.

## Azure DevOps setup guide

Short steps are in the README section
[Azure DevOps (ADO) repositories](../README.md#azure-devops-ado-repositories). This section has the
details. Sources: Microsoft Learn,
[Use personal access tokens](https://learn.microsoft.com/en-us/azure/devops/organizations/accounts/use-personal-access-tokens-to-authenticate?view=azure-devops),
[Use Microsoft Entra tokens with the Azure CLI](https://learn.microsoft.com/en-us/azure/devops/cli/entra-tokens),
[Azure CLI sign-in](https://learn.microsoft.com/en-us/cli/azure/authenticate-azure-cli-interactively)
and the install guides for
[macOS](https://learn.microsoft.com/en-us/cli/azure/install-azure-cli-macos),
[Windows](https://learn.microsoft.com/en-us/cli/azure/install-azure-cli-windows) and
[Linux](https://learn.microsoft.com/en-us/cli/azure/install-azure-cli-linux).

### Endpoints called and scopes needed

All calls use REST API 7.1 against `https://dev.azure.com/{organization}`. Each is read-only; the
WIQL query is a `POST` that does not change work items.

| Call | Purpose | Scope named on Microsoft's reference page |
|---|---|---|
| `GET {project}/_apis/git/repositories/{repo}/pullrequests` ([reference](https://learn.microsoft.com/en-us/rest/api/azure/devops/git/pull-requests/get-pull-requests?view=azure-devops-rest-7.1)) | pull-request list, newest 1,000 | `vso.code` |
| `GET .../pullRequests/{id}/threads` ([reference](https://learn.microsoft.com/en-us/rest/api/azure/devops/git/pull-request-threads/list?view=azure-devops-rest-7.1)) | time to first review and who completed the pull request | `vso.code` (the page also lists `vso.threads_full`, which includes write access and is not needed) |
| `POST {project}/_apis/wit/wiql` ([reference](https://learn.microsoft.com/en-us/rest/api/azure/devops/wit/wiql/query-by-wiql?view=azure-devops-rest-7.1)) | ids of the newest 1,000 work items | `vso.work` |
| `POST {project}/_apis/wit/workitemsbatch` ([reference](https://learn.microsoft.com/en-us/rest/api/azure/devops/wit/work-items/get-work-items-batch?view=azure-devops-rest-7.1)) | work-item fields in batches | `vso.work` |

In the PAT scope list choose **Custom defined** and tick the required scopes below. The optional
scopes are your choice. Build, Analytics, Test Management and Advanced Security feed the
[pipeline and policy evidence](#pipeline-and-policy-evidence-optional-scopes); a scope you leave
out is reported as not collected and nothing is graded from it. The other optional scopes change
nothing in today's reports. The guided flow prints the required scopes and the three recommended
optional ones, and points to the README for the rest.

<!-- ado-pat-scopes:start (generated from ADO_PAT_SCOPES in src/codescan/integrations/azure_token.py) -->
| Scope | Identifier | Tier | What CodeScan learns, or could learn | Needs | Used by CodeScan today |
|---|---|---|---|---|---|
| **Code (Read)** | `vso.code` | Required | pull requests, their comment threads, repository metadata and branch policies (whether each default branch requires a build or a reviewer; also used to check the token) | read access to the repositories | yes |
| **Work Items (Read)** | `vso.work` | Required | work-item types, dates and comment counts through a WIQL query and batch read | project member | yes |
| **Build (Read)** | `vso.build` | Recommended optional | which pipelines exist and when each last ran, recent run outcomes when Analytics is not granted, pending approvals and approval-gate waits from a sample of run timelines (counts, dates and durations only) | build read permission | yes |
| **Analytics (Read)** | `vso.analytics` | Recommended optional | default-branch run outcomes kept after Build retention deletes them (failed share, time from a failure to the next success), deploy-task runs as a cadence estimate, and test totals when Test Management is not granted | View Analytics permission and Basic access; the pipeline and test data sets are preview API versions | yes |
| **Test Management (Read)** | `vso.test` | Recommended optional | pipeline-published test totals and pass share per pipeline, including pipelines whose successful runs carry failing tests (never test names) | Test Plans licence only to author plans and suites; pipeline-published results were readable without one (seen live on 2026-12-17) | yes |
| **Advanced Security (Read)** | `vso.advsec` | Optional | whether Advanced Security is enabled, and open alert counts by severity, state and type where it is (not enabled is reported as such, never as zero alerts) | GitHub Advanced Security for Azure DevOps (paid) and permission to view alerts; Microsoft flags this scope as high privilege | yes |
| **Release (Read)** | `vso.release` | Optional | deployment frequency and success rate, only where classic release pipelines are used | classic release pipelines in use | no; CodeScan does not use it yet |
| **Project and Team (Read)** | `vso.project` | Optional | team count and project visibility | project member | no; CodeScan does not use it yet |
| **Packaging (Read)** | `vso.packaging` | Optional | internal package feeds and their upstream sources | feed reader role | no; CodeScan does not use it yet |
| **Wiki (Read)** | `vso.wiki` | Optional | whether a project or code wiki exists | read access to the wiki | no; CodeScan does not use it yet |
| **Agent Pools (Read)** | `vso.agentpools` | Optional | whether builds use Microsoft-hosted or self-hosted agents | agent pool read access | no; CodeScan does not use it yet |
<!-- ado-pat-scopes:end -->

Microsoft's REST and OAuth pages name the identifiers (`vso.*`) above. They do not spell out the
PAT picker's labels, so every label above, the new optional rows included, follows the OAuth
scope table's wording and may differ slightly in your portal; the identifiers are the reliable key.
Where a licence or role is noted, Microsoft's pages leave some details unverified (for example
whether pipeline-published test results need a Test Plans licence).

Not needed, do not tick: Pull Request Threads (vso.threads_full): Code (Read) already reads threads and that scope adds write access. Do not tick Audit Log (vso.auditlog): admin-only and identity-heavy, and CodeScan does not use it. CodeScan never needs a Read & write, Manage or Full access option.

### Token hygiene

- Prefer a PAT limited to one organization with the shortest practical expiry. Microsoft states
  that global PATs (valid for all accessible organizations) are being retired; its page gives two
  dates (1 December 2026 and 27 January 2027), so create an organization-scoped one.
- Microsoft recommends Microsoft Entra tokens over PATs where a tool supports them. That is the
  Azure CLI path in the README.
- A PAT is sent as an HTTP Basic header with an empty user name. CodeScan never logs it and never
  accepts it as a command-line argument. It is stored only if you save it, in the CodeScan config
  directory's `.env` (owner-only; `codescan credentials remove ADO_TOKEN` removes it), never in the
  scanned project, reports, run journals or support packages.
- Revoke: user settings > **Personal access tokens** > select the token > **Revoke**.
- Tenant administrators can restrict global and full-scoped PATs, set a maximum PAT lifetime and
  control automatic revocation of leaked PATs (Organization settings > Microsoft Entra), and
  organization owners can restrict PAT creation (Organization settings > Policies). Microsoft's
  page names these areas but the exact policy names were not verified here.

### Azure CLI path

`az login` signs in. Add `--use-device-code` when no browser can open, or `--tenant` with a tenant
id or `.onmicrosoft.com` domain to pick a tenant. CodeScan then runs, with a 20-second timeout:

```shell
az account get-access-token --resource 499b84ac-1321-427f-aa17-267ca6975798 --query accessToken -o tsv
```

and sends the result as `Authorization: Bearer`. Microsoft describes this as using the Azure
DevOps application id, not a resource URI. The `azure-devops` CLI extension (`az devops`) is not
used, and Microsoft's page for this command does not call for it. Entra tokens last about an
hour. The Azure DevOps organization must be connected to the Microsoft Entra tenant, and the
signed-in account must have access to the project. **Precedence:** a non-empty `ADO_TOKEN` is used
first (Basic), taken from the environment, else CodeScan's saved credentials file, else a `.env` in
the launch folder (never one inside the scanned project); only when none is set does CodeScan look
for `az` on `PATH` (Bearer).

### Guided flow

Select the **hosted-flow** section in `codescan start` (or a launcher). CodeScan adds Repository
activity if needed, looks at the `origin` remotes and offers only the providers it finds. For Azure
DevOps without a token and without an Azure CLI sign-in it prints the PAT steps (organization
`ORG` only, Custom defined scopes **Code (Read)** and **Work Items (Read)**, shortest expiry, the
Microsoft guide link and the `az login` alternative), then asks:

```text
Paste the Azure DevOps token (input hidden), or press Enter to skip:
```

The token is checked with one `GET {project}/_apis/git/repositories/{repo}` (Code (Read)). HTTP 401,
403, 404 or a sign-in page count as rejected and the prompt repeats; a network error, 429 or 5xx
is "could not check" and the token is kept. An accepted or unchecked token is saved to the `.env`
file. A saved token that is rejected, before or during the scan, is reported as invalid or expired
and a new one is offered; the old value is replaced only when a new one is accepted.

### What is collected and what is not

| Item | Result |
|---|---|
| Pull-request count, cycle time, open age, independent review | measured |
| Self-merged without review | measured on the pull requests whose threads were read (at most `--hosted-review-threads` newest merged per repository) |
| Time to first review | heuristic, the first non-zero vote or comment by someone other than the author, from the same threads |
| Pull-request size | not available (the API has no line counts); shown as "N/A - ADO does not report lines changed per PR." |
| Work items | stand in for issues: type, dates, comment count only; no titles, bodies or names stored |

Sent to `dev.azure.com`: organization, project and repository names, pull-request ids, a
work-item query naming the project, and the credential. No source code is sent. The pipeline and
policy evidence below sends more, to two more hosts.

### Pipeline and policy evidence (optional scopes)

Git history and pull requests cannot show whether merges are gated, whether CI really runs, or
whether failing tests fail anything. With `--hosted azure-devops`, CodeScan also collects six
signal groups, once per Azure DevOps project (`codescan.insights.ado_pipelines`). Repositories in
different projects are collected separately and never pooled; project-wide numbers are labelled
"project 1", "project 2" and so on, never by name. `--hosted-signals` picks the groups (`all`, the
default; `none`; or a comma list), so a token with extra scopes does not force extra calls.

| Group (`--hosted-signals`) | Scope | Calls (all `GET`) | Stored | In the brief |
|---|---|---|---|---|
| `branch-policies` | Code (Read), already required | `git/repositories` (shared), `policy/configurations` (`x-ms-continuationtoken` pages) | per scanned repository: does an enabled, blocking Build policy or Minimum number of reviewers policy cover the default branch, and the approver count; project counts | Delivery signal on merge gates; Merge gates tile |
| `pipelines` | Build (Read); Analytics (Read) adds history | `build/definitions?includeLatestBuilds=true`, one `build/definitions?repositoryId=` per repository with content, Analytics `PipelineRuns` (a `groupby` of each pipeline's last run plus one year of rows with the run's branch) and `Pipelines` (YAML or classic) | definitions, enabled and disabled, last-run buckets (30/90/365 days, never), default-branch runs, failed and canceled shares, failure-to-next-success time, runs per month, pull-request runs, runs over 24 hours | Delivery signals on CI coverage, silent pipelines, default-branch health and recovery; CI pipelines and Default branch health tiles; a note on the static "Build and test automation" finding |
| `tests` | Test Management (Read), else Analytics (Read) | `test/runs?includeRunDetails=true` (paged); without Test Management, Analytics `TestResultsDaily` totals | per pipeline (unnamed): results, not passed, results in successful runs; totals, pass share, last publish date, monthly shares | Testing signal "Failing tests do not fail the pipeline"; Published test results tile |
| `approvals` | Build (Read) | `pipelines/approvals?state=pending` (7.1-preview.1), `build/builds` (one page, shared), `build/builds/{id}/timeline` for the latest run of up to 10 pipelines | pending count and ages; `Checkpoint.Approval` waits in the sample | Delivery signal on approval waits; Deployment approvals tile |
| `deploys` | Analytics (Read) | Analytics `PipelineRunActivityResults` filtered to succeeded Microsoft deploy tasks (for example `AzureWebApp`, `AzureFunctionApp`, `HelmDeploy`) | runs and distinct days with a deploy in 30/90/365 days; task-name counts | Deploy cadence (estimate) tile only |
| `advanced-security` | Advanced Security (Read) | `advsec.dev.azure.com/.../management/enablement`, then `alert/repositories/{id}/alerts` only where enabled | enabled or not enabled per scanned repository; open alerts by severity, state and type | Security signal only when enabled; Advanced Security tile |

Endpoints, field names and quirks come from a read-only probe of a live organization on
2026-12-17. On the probed project (19 repositories, 10 scanned) the groups made about 40 requests
in about 10 seconds: 1 repository list, 1 policy page, 23 for pipelines (19 of them per-repository
definition lookups), 2 for tests, 11 for approvals, 1 for deploys and 1 for Advanced Security. The
pull-request and work-item flow made 181 more. The report records the requests per group, the hosts
contacted and the time taken under `hosted.azure_devops`.

**Reduced in memory, never stored:** pipeline, definition, branch, repository (other than the
scanned paths), test-run and test names, people and approvers, policy display names, path filters,
variable names and values, timeline step names, alert titles and file paths, and repository or
pipeline ids. Logs, test results by name, file contents and coverage files are never requested.

**Scopes and degradation.** A 401 or 403 with an empty body looks the same for a missing scope and
for a bad token. A refusal is therefore reported as a missing optional scope only after a Code
(Read) call has succeeded with the same credential in this run; the report then names the scope
("Grant Analytics (Read) to collect it") and the other groups continue. If nothing has succeeded,
the reason says the scope and an invalid token cannot be told apart. A group that was not collected
is stored as `unavailable` with its reason, listed under "What this scan did not measure", and
never graded or shown as zero.

- Without Analytics (Read), pipeline runs come from the Build API, which keeps runs for its
  retention period (10 days by default, 30 at most) and a few per branch for longer. Failures go
  too: on the probed project 4 of 6 failed runs were gone. The report labels this "recent runs
  only", gives no pass rate, and grades no default-branch health. Last-run dates still use the
  newest run the Build API keeps per pipeline (`includeLatestBuilds`), because Analytics history
  itself may be shorter than a pipeline's life (it began in June 2026 on the probed project).
- Without Test Management (Read), test totals come from Analytics; whether failing tests ran in
  green runs is then not judged.
- Advanced Security "not enabled" (HTTP 400 `AdvSecNotEnabledException`, or `advSecEnabled:
  false`) is its own state, never "0 alerts"; no security grade is given for it.
- On HTTP 429 or a `Retry-After` header, collection stops and the remaining groups are reported as
  stopped (`partial`). One transient failure (timeout or 5xx) is retried once; per-repository and
  per-run lookups skip a failed item and stop after two failures.

**How it is graded.** Share-of-repositories signals use the scanned Azure DevOps repositories in
which the local scan found source files, and show that denominator ("1 of 10 scanned Azure DevOps
repositories with code"). Project-wide counts use repositories with a default branch and at least
`ado_policies.min_repository_kb` (50 KB) in Azure DevOps, so empty or near-empty repositories do
not dilute them. Thresholds are review prompts, listed in the report and in
[GRADING_CRITERIA.md](GRADING_CRITERIA.md): `ado_policies.*`, `ado_pipelines.*`, `ado_tests.*` and
`ado_approvals.*` in `src/codescan/data/insight-thresholds-v1.json`.

**Limits.** Merge gates are configuration, not proof that a check ran on each merge. Silent
pipelines are a heuristic: some are retired on purpose. Run durations include approval waits (51
of 151 probed runs took over 24 hours), so CodeScan reports gate waits, not build speed. Deploy
cadence is an estimate from Microsoft task names: script deploys are invisible and the target
environment is unknown. A pipeline's own repository decides which branch is its default branch.
Not built: joining pull-request validation runs to pull requests (the probed organization had
none), coverage trend, flaky tests, classic release pipelines, feeds, wikis and agent pools.
GitHub repositories show this evidence as not collected (parity is open work), which says nothing
about their setup.

Accepted remotes: `https://[user@]dev.azure.com/ORG/PROJECT/_git/REPO`,
`https://ORG.visualstudio.com/[DefaultCollection/]PROJECT/_git/REPO` and
`git@ssh.dev.azure.com:v3/ORG/PROJECT/REPO`.

### Troubleshooting

| Message in the report | Meaning and fix |
|---|---|
| `No Azure DevOps credential: set ADO_TOKEN ... or sign in with the Azure CLI.` | Neither `ADO_TOKEN` nor a working `az` login was found. Export the token in the same shell, save it with `codescan credentials set ADO_TOKEN`, or run `az login` and the `az account get-access-token` check above. |
| `Azure DevOps denied access; check the credential's Code (Read) and Work Items (Read) scopes.` | HTTP 401 or 403: wrong or expired token, a scope missing, the PAT is for a different organization, or the account cannot see the project. |
| `Azure DevOps project or repository was not found or is not accessible.` | HTTP 404: the remote names a project or repository the credential cannot see; check the `origin` URL spelling. |
| `Azure DevOps returned a non-JSON response; the credential may be invalid or expired.` | Azure DevOps answered with its sign-in page. Create a new PAT or run `az login` again. |
| `Azure DevOps rate limit was reached` / `asked CodeScan to slow down` | The result is `partial`; only the newest records were collected. Re-run later or lower `--hosted-review-threads`. |
| `Not requested; add --hosted azure-devops to collect it.` | The remote is Azure DevOps but the flag was not given. |
| `The azure-devops remote address is not in a supported form.` | Use one of the accepted remote forms above. Azure DevOps Server is not accepted. |
| `Not collected: the credential does not grant Analytics (Read) ...` (or Build, Test Management, Advanced Security) | Code (Read) worked but that optional scope is missing. Add it to the token, or leave it out and accept the gap; `--hosted-signals` stops CodeScan from asking. |
| `... cannot be told apart from an invalid or expired token.` | Nothing had succeeded with the credential yet; fix the token first. |
| `Analytics (Read) was not granted; pipeline runs come from the Build API only (recent runs).` | No long-window pass rate; grant Analytics (Read) and the View Analytics permission. |

### Older standalone commands

`codescan integrate azure-devops-git ORGANIZATION PROJECT REPOSITORY`,
`codescan integrate azure-boards ORGANIZATION PROJECT` and
`codescan integrate azure-devops-tfvc ORGANIZATION PROJECT [--host URL]` (each with `--output FILE`
and optional `--since`/`--until`) read the same `ADO_TOKEN`. They need **Code (Read)** for the Git
and TFVC commands and **Work Items (Read)** for Azure Boards. They do not use the Azure CLI
fallback. See [INTEGRATIONS.md](INTEGRATIONS.md).

### Verification status

Run against a live Azure DevOps Services organization on 2026-12-17 (Agile process; ten nested
repositories in one project, about 250 pull requests and 250 work items), with every number below
cross-checked by separate scripts against the raw API responses:

- Pull-request list: three repositories returned everything in one page; a `$top=10` / `$skip`
  probe confirmed paging; rows came newest first by descending id. The list has no `closedBy` (only
  a single-pull-request read has it) and no group reviewers appeared, so the group-vote rule is
  still unexercised.
- Threads: every vote is a system `VoteUpdate` thread with a timestamp and the voter as comment
  author, and completion is a `StatusUpdate` thread whose author matched `closedBy` on every pull
  request compared. No pull request in the sampled repositories had a text comment; reviewer, ref
  and auto-complete updates came from a service identity (`s2s.` descriptor).
- Work items: WIQL plus `workitemsbatch` matched an independent count; `ClosedDate` was set exactly
  in the `Closed` state, and Resolved bugs and stories carried no `ClosedDate`.
- Errors: a wrong token was redirected (302) to a sign-in page answered with 203 and HTML; a token
  used on another organization got 401; a missing repository or project got 404 JSON. The
  credential check returned `accepted` for the real token and `rejected` for a dummy one.
- Load: one scan made 181 requests (11 pull-request lists, 1 WIQL, 2 batches, 167 thread reads);
  the hosted collection took about 28 seconds of a 63 to 70 second scan. Only `X-RateLimit-Cost` appeared; there was no 429 and no
  `Retry-After`. One run hit a single transient 503 on a thread read.

Not exercised live: more than 100 pull requests in one repository, group reviewers, text review
comments, bot comments, a repository the token can see in the list but cannot read, the Azure CLI
token path, Scrum, Basic and CMMI process templates, and throttling.

Pipeline and policy evidence, verified live on 2026-12-17 against the same project (aggregates
compared with the earlier read-only probe): 17 definitions on 8 repositories, all YAML, 16 enabled;
of those, 9 ran in the last 90 days, 6 did not and 1 never ran. Analytics held 151 runs, 113 on
default branches (2 failed, 3 canceled; each failure was followed by a success within an hour).
6 pipelines published 6,831 test results (17% not passed) and one of them ran green while 60% of
its 1,934 results did not pass. A build policy gated 1 of 19 default branches, a repository under
50 KB, so 0 of the 16 repositories with content and 1 of the 10 scanned repositories with code
required a build; none required a reviewer. Advanced Security was off for all 19 repositories. Four
approvals were pending (the probe had seen five earlier that day). A transport override that
refused Analytics, Test Management and Advanced Security gave the documented fallbacks and named
each scope. Not exercised live: pull-request validation runs, classic pipelines, Advanced Security
alerts, a project-level default-branch policy, more than one project, and throttling.

## Working-practice signals from Git

| Signal | How it is measured | What it suggests |
|---|---|---|
| How changes land | share of mainline commits that are merges or reference a pull request | branch-and-merge, squash, or direct-to-main workflow |
| Feature branch lifetime | first branch commit to mainline merge, per merge commit | short: continuous integration in small steps; long tail: big-batch integration |
| Unmerged and stale branches | refs not merged into `HEAD`, by age | abandoned work, weak branch hygiene |
| Working rhythm | active weeks, longest gap, weekend and after-hours share (author-local time) | sustained team, side project, or crunch |
| Commit size | median and 90th-percentile changed lines | reviewability of changes |
| Fixes versus new work | commit-subject convention, then keywords | rework load; revert rate points to failures found after merge |
| Tests change with code | share of source commits that also touch a test file | whether testing is part of normal work |
| AI-assisted commits | allowlisted AI `Co-authored-by` trailers | how much review discipline matters |
| Who does the work | accounts needed for half of commits, recent activity, share of lines from inactive accounts | single-person dependency, inherited code |
| Release cadence | spacing of tags | whether releases are marked and regular |
| Change hotspots | commits in the last year times the worst function decision score in the file | where the next defect is most likely |
| Single-author modules | one account made 80% or more of a module's line changes | knowledge concentration by area |
| Hidden coupling | files in different modules that change together with no import link | duplicated logic or an implicit contract |

With `--hosted github`: pull-request cycle time, time to first review, share with an independent
review, share self-merged without review, size, linked issues, open age; issue resolution time,
backlog age, stale share, and bug/feature mix from labels.

With `--hosted azure-devops` the same reducers run on normalized Azure DevOps records:

| Metric | Azure DevOps | Source and caveat |
|---|---|---|
| Opened, merged, abandoned, open age, cycle time | measured | pull-request list: `completed` counts as merged, `abandoned` as closed without merge, `closedDate - creationDate` as cycle time |
| Independent review share | measured | a non-zero final vote (approve, approve with suggestions, wait for author, reject) from an individual reviewer other than the author, from the pull-request list. Group reviewers are skipped because member votes roll up into them. A vote later reset to zero is not counted |
| Self-merged without review | measured on a sample | the list has no `closedBy`, so the completer is read from the `StatusUpdate` (`Completed`) thread of each pull request whose threads were read; self-merged means that account is the author and no independent vote exists. The share's denominator is `self_merged_measured`. With `--hosted-review-threads 0` it is unavailable, never 0% |
| Time to first review | partial, heuristic | earliest event before completion by someone other than the author: a non-zero vote (`VoteUpdate` system thread) or a `text` comment from a non-service identity, from the threads of at most `--hosted-review-threads` newest merged pull requests. When more merged pull requests exist than the limit, the repository is `partial`. One failed thread read is skipped; three stop the reads |
| Pull-request size and the large pull-request signal | unavailable | the API has no line counts. Stored as `null` with a reason under `pull_requests.unavailable`, never as zero; the size tile reads "N/A - ADO does not report lines changed per PR." and the large pull-request signal cannot fire |
| Linked issues, bot-authored count | unavailable | not collected; stored as `null` with a reason |
| Work-item resolution, backlog age, stale share, reply share | measured | WIQL ids (newest 1,000 by creation date, excluding the `Removed` state and test-management and review-request types) then `workitemsbatch` with only type, created, changed, closed date and comment count. Closed means `Microsoft.VSTS.Common.ClosedDate` is set, which happens in the `Closed` state; a `Resolved` item not yet closed counts as open |
| Bug/feature mix | measured | from the work-item type name, not labels: Bug is a bug; User Story, Product Backlog Item, Requirement, Feature and Epic are features; other types (in the Agile process, Task and Issue) are other. Work items are project-wide, so repositories in one project share them |

Azure DevOps collection reads at most 1,000 pull requests (10 pages of 100) and 1,000 work items.
On HTTP 429, or a `Retry-After` header on a successful response, it stops and reports `partial`
instead of waiting. Accepted remotes are `https://[user@]dev.azure.com/ORG/PROJECT/_git/REPO`,
`https://ORG.visualstudio.com/[DefaultCollection/]PROJECT/_git/REPO` and
`git@ssh.dev.azure.com:v3/ORG/PROJECT/REPO`. The legacy `vs-ssh.visualstudio.com` SSH form, the
`/ORG/_git/REPO` short form and Azure DevOps Server are not accepted.

Squash-merged and rebased branches leave no lifetime in Git, so hosted pull-request data is the
only source for that signal in those workflows.

## Module map

Source files are grouped into directory modules. The largest module is split into its child
folders repeatedly until about 40 modules exist, so detail goes where the code is. Modules are
connected when a file in one imports a file in another. Imports are resolved for Rust (`use`,
`crate::`, `super::`, workspace crates), Python, JavaScript/TypeScript (relative, `@/`, workspace
packages), C#, Java/Kotlin/Scala, PHP and Go. Resolved call sites from the existing code map are
added where available.

The map is layered: modules nothing depends on are at the top and shared foundations at the
bottom. Modules in a dependency cycle have a red outline. Red arrows are the lightest set of
dependencies that run against the main direction; removing them would break the cycles. This is a
greedy suggestion, not a proven minimum. Select a module to see what it uses and what uses it.

Dynamic imports, dependency injection, reflection and network calls are not visible, so a missing
edge does not prove independence.

## Where an LLM adds to the deterministic result

The model always supplements deterministic output; it never replaces a measured value.

| Step | Deterministic today | Added with `--llm` | Without `--llm-excerpts` | Status |
|---|---|---|---|---|
| Module map | directory name, size, imports | one-sentence purpose, architectural role and main concern per module | runs from module id, file names, sizes and dependency edges; purposes are inferred from names and marked lower confidence | implemented |
| Complex functions | decision score, length, nesting | what the function does, why it is risky, a first refactoring step and effort | runs from path, line, score, length and nesting only; advice is generic to the measurements and does not say what the function does | implemented |
| Security candidates | pattern match and line | triage: likely real, likely benign, needs review, with a reason | skipped and recorded as `skipped_needs_excerpts`; the report says how to enable it | implemented |
| Commit history | subject keywords | work-type classification and themes of recent work | runs as normal (commit subjects are sent) | implemented |
| Executive brief | templated verdict | headline, summary, questions to ask, 30/90-day plan | runs as normal, from measured facts only | implemented |
| Module boundaries | directories | propose boundaries by responsibility, and name the service or domain | needs excerpts | idea |
| Hidden coupling | co-change counts | explain what the two files share (duplicated logic, schema, flag) | needs excerpts | idea |
| Dependency cycles | cut-candidate edges | propose which type or function to move, and where | needs excerpts | idea |
| Tests | test-path clues | judge whether tests assert behaviour or only execute code | needs excerpts | idea |
| Documentation | entry-point presence | check that setup and architecture documents match the code | needs excerpts | idea |
| Issues and pull requests | counts and durations | cluster issue themes, summarize review quality (needs titles and bodies sent) | needs excerpts | idea |
| Data layer | field-name clues | identify personal or regulated data and where it flows | needs excerpts | idea |

## Path to A

Every area graded below A, and the overall grade when it is below A, says what would have to
change to reach A. Open an area tile in the scorecard to see each signal below best practice, its
current state and the A-level target.

- Signals from rated metrics use the metric's level-5 criterion as the target, the same text
  shown in the metric's criteria in the full assessment.
- Signals inferred from Git history, pull requests or the module map use a target written from
  the configured thresholds, for example "At least 90% of merged pull requests have a review from
  someone other than the author".
- An area with no evidence says what must be measured before it can be graded.
- The overall target restates the roll-up rule and lists the areas to raise, marking those that
  hold the overall grade down on their own.

The same data is in `results.json` under `insights.brief.areas[].to_reach_a` (`status`,
`measure`, and `steps` with `title`, `current`, `grade`, `basis` and `target`) and
`insights.brief.overall.to_reach_a`. It is `null` for an area already at A.

## Thresholds

Every number that turns a measurement into a grade, signal or tile colour is listed in
`src/codescan/data/insight-thresholds-v1.json`, with an id, default, unit, plain-language
description and the grade, signal or tile it drives. The grade roll-up parameters are included.
Collection limits (commit caps, time-outs, response sizes) are not thresholds and are not
configurable here.

[GRADING_CRITERIA.md](GRADING_CRITERIA.md) states what an A to E grade means for every metric and
language and for each derived signal. It is generated from the code and thresholds catalog.

To see the values used for a report, open **Thresholds used in this report** at the end of
`report.html`, or read `insights.thresholds` in `results.json`. Each entry has `id`, `value`,
`default`, `modified`, `unit`, `description` and `drives`; `overrides_applied` says whether any
value was changed.

To change values, write a JSON object of ids and values and pass it with `--thresholds`:

```json
{
  "review.independent_share_best": 0.8,
  "branches.long_tail_p90_days": 14,
  "history.recent_days": 180
}
```

Shares are fractions (0.8 means 80%). Unknown ids, wrong types, whole-number thresholds given a
fraction, non-finite numbers, out-of-range values and out-of-order tiers (for example a "low"
review share above the "best" one) are rejected before the scan starts, and nothing is written.
Error messages name the threshold but never repeat the file's contents. Changed values are
flagged in the report with their defaults. Text that quotes a threshold, such as "no commit for
more than 90 days", uses the configured value. A few `results.json` field names still carry the
default number (`over_1000_lines_share`, `unmerged_over_90_days`, `over_500_lines_share`,
`active_last_90_days`) for compatibility; their values follow the configured threshold.

## Limits

- Grades are a heuristic roll-up for orientation. Each area takes its worst graded signal; the
  overall grade is the average of graded areas, held to within two steps of the weakest (by
  default; see [Thresholds](#thresholds)).
- Thresholds (for example, 20% independent review, 21-day branch tail) are review prompts chosen
  for readability, not industry benchmarks. Change them with `--thresholds`.
- Git signals describe history reachable from `HEAD` in this clone. Deleted branches, force-pushed
  history and work that never reached the clone are invisible. Author aliases are not merged.
- Work-type, weekend and after-hours shares come from subjects and timestamps. They do not measure
  effort, hours or quality, and they are not a view of any individual.
- Model output can be wrong and sees only short excerpts. Treat it as a prompt for review.
- Azure DevOps collection was checked against one live organization on 2026-12-17 (see
  [Verification status](#verification-status)); group reviewers, text and bot review comments,
  more than 100 pull requests per repository, non-Agile processes and throttling were not
  exercised. The pull-request list was observed newest first; the API reference does not state an
  order.
- Azure DevOps pipeline and policy evidence was checked against one project with no
  pull-request validation runs, no classic pipelines and Advanced Security off; its thresholds
  (`ado_*`) are review prompts that have not been validated against a benchmark of other
  organizations. See [Pipeline and policy evidence](#pipeline-and-policy-evidence-optional-scopes).
