# Developer identity workflow

The [developer activity dashboard and decoder guide](DEVELOPER_ACTIVITY.md)
covers nested repository charts, seed-free `--developer-pseudonyms`, the explicit
private CSV decoder, and verified or operator-mapped GitHub handles. Generic
numbers are specific to one report; do not reuse them as identities across scans.

## Scan with pseudonymous developer IDs

```shell
codespyglass scan /path/to/repository --output ./scan-output
codespyglass scan /path/to/repository --developer-mapping ./developer-map.json
codespyglass scan /path/to/repository --no-developer-tracking
```

Standard local scans include developer activity by default and prompt for a seed twice. Use a long, unique passphrase; it is not accepted as a CLI argument and is not written to disk. The scan includes developer activity grouped by stable `DEV-...` IDs, including commit and changed-file counts by UTC committer year. Names and emails are stored only in the encrypted `developer-identities.enc.json` artifact. Do not email that artifact and its seed together. Use `--no-developer-tracking` or `--minimal` to omit this analysis.

## Decrypt for authorized review

```shell
codespyglass decrypt-identities ./scan-output/developer-identities.enc.json > developers.csv
```

The command prompts for the seed and emits CSV to standard output, including an `activity_by_year` column containing a JSON object with yearly commit and changed-file totals. Protect the redirected CSV under the same access controls as the original names and emails. Decryption validates the authenticated ciphertext and reports a clear error for an incorrect seed or modified file.

Hosted integration outputs can use the same protection:

```shell
codespyglass integrate github owner/repository --output hosted/github.json --encrypt-developer-identities
codespyglass decrypt-identities hosted/github.identities.enc.json > hosted-developers.csv
```

The integration JSON contains seed-scoped IDs in reviewer/author fields. Its adjacent encrypted map stores the source names and provider label. Hosted identities are based on the provider's login or display name; CodeSpyglass does not infer that accounts from different services or local Git history belong to the same person.

IDs are stable for the same seed and exact author name/email pair. Git aliases are not merged automatically. Commit counts and changed-line counts describe repository activity; they are not measures of productivity, code quality, or employee performance.

## Explicit alias mapping

Use `--developer-mapping` only when you want to consolidate known author aliases. The JSON file maps exact normalized name/email pairs to a canonical pair; CodeSpyglass does not infer aliases. Example:

```json
{
  "format_version": 1,
  "mappings": [
    {
      "name": "A. Lovelace",
      "email": "ada.old@example.invalid",
      "canonical_name": "Ada Lovelace",
      "canonical_email": "ada@example.invalid"
    }
  ]
}
```

The pseudonymous ID is generated from the canonical pair and the seed. Original alias pairs are kept only in the encrypted identity map. If the mapping file is inside the scan root, CodeSpyglass excludes it from all file-based scan inputs and records that exclusion without disclosing the path. The decrypted CSV includes the aliases and yearly activity for authorized review.
