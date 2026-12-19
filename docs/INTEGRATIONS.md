# Hosted integration capability matrix

Hosted collection is a separate, opt-in command. The local `codespyglass scan` path never contacts repository hosts, issue trackers, or uploads local artifacts. Current integration output is written to a separate JSON file so API failures cannot suppress the local report.

## Shared adapter contract

Adapters receive an explicit target and optional UTC collection window. Credentials come from a named environment variable or a future OS credential-store provider; they are never CLI arguments. Each result includes provider, target, status (`completed`, `partial`, `skipped`, or `failed`), declared capabilities, normalized evidence, and a sanitized message. Adapters are read-only and do not enumerate organizations or projects. Pagination, timeouts, page limits, and response-size limits must be bounded. Tokens, response bodies, and request headers must not enter logs, fixtures, or artifacts.

Every HTTPS request (adapters, hosted insights, the LLM commentary call, developer-identity lookups and native-tool downloads) verifies the server against the operating system's trust store through `codespyglass.network_tls`, not OpenSSL's bundled CA list, so a root certificate an enterprise TLS-inspection proxy installed in the system store is honoured. Certificate and hostname verification stay required. A certificate the system store does not trust is reported as a TLS certificate verification failure, separately from a timeout. A TLS handshake failure or connection reset on a read-only request (GET, or a GraphQL/WIQL query POST) is retried up to four attempts in all, with exponential backoff and jitter (about 1 s, 2 s, then 4 s, each capped) that never runs past the request's time limit; when every attempt fails, the reason says how many were made (for example "the TLS handshake with the server did not complete after 4 attempts"). Certificate failures, HTTP errors, timeouts and non-read-only POSTs are not retried. `tests/unit/test_outbound_tls.py` fails on any `urlopen` without `context=`, or opener without `https_handler()`.

Some providers return reviewer or author names. By default, those names appear in the separate integration JSON. To pseudonymize them, add `--encrypt-developer-identities` to any `codespyglass integrate` provider command. CodeSpyglass prompts for a seed, replaces hosted reviewer/author names with seed-scoped `DEV-...` IDs, and writes an adjacent `<output-stem>.identities.enc.json` file for authorized decryption with `codespyglass decrypt-identities`. Treat that encrypted map as sensitive and store it separately from the seed. A provider's login/display name is the identity source, so identities are not automatically merged across providers or with local Git identities.

## Product matrix

| Product | Repository management / source control | Issues / planning | Initial evidence | Status |
|---|---|---|---|---|
| GitHub | GitHub repositories and pull requests | GitHub Issues | PRs, review events/reviewer logins, issues | Implemented; explicit `owner/repository`, `GITHUB_TOKEN`, read-only API calls |
| GitLab | GitLab projects and merge requests | GitLab Issues | MRs, approvals/reviews, issues | Implemented; explicit project path, `GITLAB_TOKEN` with `read_api` scope, configurable HTTPS origin |
| Bitbucket Cloud | Bitbucket repositories and pull requests | Native issue tracker removed | PRs, reviewer states | Implemented for PRs; explicit workspace/repository and `BITBUCKET_TOKEN` |
| Azure DevOps Git | Azure Repos Git repositories and pull requests | Azure Boards work items | PRs/reviews | Implemented; explicit organization/project/repository, `ADO_TOKEN` with Code (read) scope |
| Azure DevOps TFVC / legacy TFS | TFVC source control and collection/project services | Azure Boards or legacy work items | Changeset IDs and timestamps | Implemented for Azure DevOps Services and Server API 7.1 (Server 2022.1+); older TFS REST API versions are not supported |
| Jira Cloud | Not a source-control host | Jira projects/issues | Issue type, state, created/updated timestamps | Implemented; explicit site/project key, `JIRA_EMAIL` and `JIRA_API_TOKEN` |
| GitHub Issues | GitHub project issue service | Issues | Issues, labels, state/activity | Covered by GitHub adapter |
| Azure Boards | Azure DevOps Boards | Work items | Work-item type, state, created/changed dates | Implemented as a distinct adapter using `ADO_TOKEN` with Work Items (read) scope |
| YouTrack | Not a source-control host | YouTrack projects/issues | Issue key, state, created/updated timestamps | Implemented; explicit site/project, `YOUTRACK_TOKEN` |
| Jira Data Center / Server | Not a source-control host | Jira projects/issues | Issues and activity | Not implemented; API/auth differs from Cloud |
| Jira Service Management | Not a source-control host | Service projects/requests | Request lifecycle when specifically selected | Deferred; separate from Jira Software issue capability |

This matrix treats the requested product options as overlapping products, not interchangeable repositories. GitHub Issues and Azure Boards may share an organization with source control, but their permissions and data surfaces remain distinct. Product-level coverage is not claimed until its adapter and tests are implemented. Bitbucket Cloud's native issue tracker API was removed in August 2026, so this provider now covers pull requests only.

## GitHub initial adapter

Example:

```shell
export GITHUB_TOKEN=... # use a fine-grained token scoped to the selected repository, read-only for Pull requests and Issues
codespyglass integrate github owner/repository --since 2026-01-01 --until 2026-12-31 --output hosted/github.json
```

The command requires one explicit repository and the environment token. It reads pull requests, their review events, and issues through GitHub's REST API. Pagination follows the API's `Link` header, capped at 20 pages with 100 records per page; each HTTP request times out after 15 seconds and response bodies are capped at 5 MiB. Records are filtered to the selected date window. Review logins, submitted states, and the latest review timestamp are retained; review comments and bodies are not fetched. No write or mutation endpoints are called. HTTP errors, inaccessible/deleted resources, rate limits, invalid responses, and truncated scans produce a partial result with a generic message; collected local analysis remains separate and usable.

Use a fine-grained token limited to the selected repository with read access to Pull requests and Issues. These are the permissions documented for the relevant read endpoints; do not grant write access. See GitHub's [fine-grained token permission matrix](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens), [pull request review endpoint](https://docs.github.com/en/rest/pulls/reviews), and [pagination guidance](https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api).

GitHub user logins returned by the host are present in this integration artifact to support reviewer distribution. Store and share it with the same care as the encrypted developer mapping or other personnel-level evidence. Token values and API error bodies are never written to it.

## GitLab initial adapter

```shell
export GITLAB_TOKEN=... # use a project access token with read_api scope, scoped to the selected project
codespyglass integrate gitlab group/subgroup/project --since 2026-01-01 --until 2026-12-31 --output hosted/gitlab.json
```

For GitLab Self-Managed or Dedicated, pass an HTTPS origin with `--host`. The adapter requests merge requests, merge request approval records, and project issues. It reads no source code and invokes only `GET` endpoints. Pagination follows same-origin `Link` URLs and is capped at 20 pages; request timeout and response-size limits match the GitHub adapter. Results include merge request and issue state/dates and approver usernames/timestamps. `read_api` grants API read access; it is broader than a per-endpoint fine-grained permission, so prefer a project access token scoped to only the selected project. Do not use GitLab's `api` scope, which grants read/write API access.

Consult GitLab's [REST API pagination documentation](https://docs.gitlab.com/api/rest/), [merge requests API](https://docs.gitlab.com/api/merge_requests/), [issues API](https://docs.gitlab.com/api/issues/), [merge request approvals API](https://docs.gitlab.com/api/merge_request_approvals/), and [token scope documentation](https://docs.gitlab.com/security/tokens/access_token_scopes/) when granting access.

## Azure DevOps Git initial adapter

```shell
export ADO_TOKEN=... # use a PAT scoped to Code (read) for the selected repository
codespyglass integrate azure-devops-git ORGANIZATION PROJECT REPOSITORY --since 2026-01-01 --until 2026-12-31 --output hosted/azure-devops-git.json
```

The adapter reads pull requests and reviewer votes from Azure Repos Git using REST API 7.1. It requires the organization, project, and repository separately and does not enumerate repositories. The PAT is sent only in an HTTP Authorization header; never pass it as a CLI argument. Microsoft's current guidance prefers Microsoft Entra tokens for supported tools; this initial adapter accepts an organization-scoped PAT as a one-time local integration credential, with the minimum Code (read) scope and shortest practical lifetime. Microsoft states global PATs stop working on December 1, 2026, so use organization-scoped tokens. Only read endpoints are called. Collection uses bounded `$skip`/`$top` pages, a 15-second request timeout, a 5 MiB response cap, and a 20-page maximum. Azure DevOps Git has no issue collection capability in this adapter; Azure Boards remains a separate provider. TFVC and legacy TFS are also separate and are not covered by Azure DevOps Git support.

The token is read from `ADO_TOKEN`. Setup steps for a PAT or the Azure CLI are in the [Azure DevOps setup guide](EXECUTIVE_BRIEF.md#azure-devops-setup-guide).

Use a least-privilege token with Code (read) permission for the selected repository. See Microsoft's [Get Pull Requests API](https://learn.microsoft.com/en-us/rest/api/azure/devops/git/pull-requests/get-pull-requests?view=azure-devops-rest-7.1), [Pull Request Reviewers API](https://learn.microsoft.com/en-us/rest/api/azure/devops/git/pull-request-reviewers/list?view=azure-devops-rest-7.1), and [PAT authentication guidance](https://learn.microsoft.com/en-us/azure/devops/organizations/accounts/use-personal-access-tokens-to-authenticate?view=vsts).

## Azure DevOps TFVC initial adapter

```shell
export ADO_TOKEN=... # use a token with Code (read) permission
codespyglass integrate azure-devops-tfvc ORGANIZATION PROJECT --since 2026-01-01 --until 2026-12-31 --output hosted/tfvc.json
# For Azure DevOps Server, pass its collection URL; use '-' for ORGANIZATION.
codespyglass integrate azure-devops-tfvc - PROJECT --host https://tfs.example.com/tfs/DefaultCollection --output hosted/tfvc.json
```

The adapter queries only TFVC changesets in the explicit project and retains their changeset IDs and timestamps. The API response can contain author identities and check-in comments; CodeSpyglass discards these fields and does not serialize them. It does not request changeset file lists or source file contents. UTC date bounds are sent to the API and applied again locally. Pagination is bounded to 20 pages of 100 records, with the same 15-second timeout and 5 MiB response cap used by the other adapters. No source files are downloaded.

This adapter uses REST API 7.1. It supports Azure DevOps Services and Azure DevOps Server 2022.1 or later; older Azure DevOps Server/TFS releases require earlier REST API versions and are not covered. For Server, `--host` is the HTTPS collection URL (for example, `/tfs/DefaultCollection`). Use a Code (read) credential, keep it in `ADO_TOKEN`, and do not grant write scopes. See Microsoft's [TFVC Changesets API](https://learn.microsoft.com/en-us/rest/api/azure/devops/tfvc/changesets/get-changesets?view=azure-devops-rest-7.1), [TFVC API permission scope](https://learn.microsoft.com/en-us/rest/api/azure/devops/tfvc/items/list?view=azure-devops-rest-7.1), and [REST API/server version mapping](https://learn.microsoft.com/en-us/rest/api/azure/devops/?view=azure-devops-rest-7.2).

## Azure Boards initial adapter

```shell
export ADO_TOKEN=... # use an organization-scoped token with Work Items (read) permission
codespyglass integrate azure-boards ORGANIZATION PROJECT --since 2026-01-01 --until 2026-12-31 --output hosted/azure-boards.json
```

Azure Boards is a separate Work Item Tracking adapter, not an extension of Azure Repos Git. It runs a fixed, read-only WIQL query scoped to the selected project and optional created-date window, then requests only work item ID, type, state, created date, and changed date. Titles, descriptions, comments, and assignee identities are omitted. WIQL is a `POST` query operation but does not modify work items; details are fetched only through `GET`. Results are capped at 1,000 work items and fetched in batches of 200, matching the API's batch limit. Timeout and response-size limits match other adapters. A reached cap or partial batch response yields a partial result.

Grant the minimum Work Items (read) scope; do not use write scopes. See Microsoft's [Query By WIQL API](https://learn.microsoft.com/en-us/rest/api/azure/devops/wit/wiql/query-by-wiql?view=azure-devops-rest-7.1), [Work Items List API](https://learn.microsoft.com/en-us/rest/api/azure/devops/wit/work-items/list?view=azure-devops-rest-7.1), and [PAT authentication guidance](https://learn.microsoft.com/en-us/azure/devops/organizations/accounts/use-personal-access-tokens-to-authenticate?view=vsts).

## Jira Cloud initial adapter

```shell
export JIRA_EMAIL=analyst@example.com
export JIRA_API_TOKEN=...
codespyglass integrate jira https://example.atlassian.net PROJECT --since 2026-01-01 --until 2026-12-31 --output hosted/jira.json
```

The adapter targets Jira Cloud only. It requires an explicit HTTPS site origin and project key, uses the enhanced JQL issue search endpoint with continuation-token pagination, and reads only issue key, type, status, created date, and updated date. Titles, descriptions, comments, and user identities are not requested. Results are capped at 20 pages of 100 issues, each response at 5 MiB, with a 15-second timeout. Jira Data Center/Server and Jira Service Management-specific request workflows are not included.

Jira Cloud search requires Browse Projects and permission to view each issue under issue-level security. For OAuth integrations, Atlassian documents `read:jira-work` as the recommended classic read scope. This local adapter uses Atlassian account email plus API token via HTTP Basic authentication; keep both in environment variables and do not pass them as arguments. See Atlassian's [enhanced JQL issue search](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-search/), [Basic auth guidance](https://developer.atlassian.com/cloud/jira/service-desk/basic-auth-for-rest-apis/), and [security guidance](https://developer.atlassian.com/cloud/jira/platform/security-overview/). For production or broadly distributed integrations, prefer a registered OAuth 2.0 app over collecting individual users' API tokens.

## Bitbucket Cloud initial adapter

```shell
export BITBUCKET_TOKEN=... # use a repository access token with read:pullrequest:bitbucket
codespyglass integrate bitbucket-cloud WORKSPACE REPOSITORY --since 2026-01-01 --until 2026-12-31 --output hosted/bitbucket.json
```

The adapter reads pull requests, reviewer nicknames, and approval state from one explicit Bitbucket Cloud workspace/repository pair. It uses the current Bearer API-token authentication, follows the API's `next` continuation URLs only on `api.bitbucket.org`, and applies 20-page, 100-item, 5 MiB response, and 15-second request limits. It requests a partial response containing only fields needed for the normalized evidence. The endpoint is read-only; no PR comments, approvals, merges, or issue mutations are performed. Data Center is not supported by this Cloud adapter.

Grant `read:pullrequest:bitbucket`; Atlassian documents that this scope allows viewing PRs and does not imply repository read access. This permission may also allow commenting, so the credential is not technically GET-only even though CodeSpyglass invokes only GET endpoints. Prefer a repository-scoped token, restrict its creation and storage to this integration, and do not reuse it for other tools. Atlassian removed Bitbucket Cloud's native issue-tracker endpoints on August 20, 2026; use the separate Jira Cloud adapter for issues. See the [pull request REST API](https://developer.atlassian.com/cloud/bitbucket/rest/api-group-pullrequests/), [API-token permissions](https://support.atlassian.com/bitbucket-cloud/docs/api-token-permissions/), [pagination guidance](https://developer.atlassian.com/cloud/bitbucket/rest/), and [Cloud REST API changelog](https://developer.atlassian.com/cloud/bitbucket/changelog/).

## YouTrack initial adapter

```shell
export YOUTRACK_TOKEN=... # use a permanent token with issue read access for the selected project
codespyglass integrate youtrack https://youtrack.example.com/youtrack PROJECT --since 2026-01-01 --until 2026-12-31 --output hosted/youtrack.json
```

Pass the YouTrack base URL, including a deployment path if present, and one explicit project short name. The adapter uses the REST `/api/issues` endpoint with Bearer authentication. It requests only issue key, created/updated timestamps, and the State custom field; summaries, descriptions, comments, and user identities are omitted. Created timestamps are Unix milliseconds and are filtered locally against the UTC window. Pagination uses `$top`/`$skip`, with 100 issues per page and a 20-page limit; request timeout and response-size caps match the other adapters. The collector makes GET requests only and writes a separate JSON artifact.

JetBrains recommends permanent tokens for REST API authorization; grant only the issue read permission necessary for the chosen project and keep the token in the environment rather than command arguments. See the [issues API](https://www.jetbrains.com/help/youtrack/devportal/resource-api-issues.html), [pagination guidance](https://www.jetbrains.com/help/youtrack/devportal/api-concept-pagination.html), [permanent token authentication](https://www.jetbrains.com/help/youtrack/devportal/authentication-with-permanent-token.html), and [API URL guidance](https://www.jetbrains.com/help/youtrack/devportal/api-url-and-endpoints.html).

## Future providers

Each added provider must document endpoint and permission scope, pagination/rate-limit behavior, normalized fields, identity handling, unavailable/deleted data behavior, and fixture provenance. Tests use synthetic responses with tokens and private project data removed. No provider uses live credentials in CI.
