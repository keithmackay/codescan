# Helm static chart metadata pack

Uses PyYAML 6.0.4 (MIT) inert node composition for Chart.yaml and static chart YAML/JSON. Core detection recognizes chart filenames/paths and derives chart roots from inventoried Chart.yaml files. Arbitrary values.yaml files are not presumed Helm. Files containing unrendered `{{`, `{%` or `{#` template markers, including `templates/_*.tpl` define-block helpers, are `not_measured`: partial/unavailable, listed apart from real failures and never labelled malformed; no Helm template rendering, Go-template functions, lookup, plugins, chart downloads or target commands run.

Metrics: documents = static nonempty mapping documents; dependencies = Chart.yaml `dependencies` entries. Other chart files have dependency count N/A. Resources are N/A because the pack does not render or interpret a chart as deployed Kubernetes resources. Commands are N/A. Chart.lock resolution, templated dependency activation, effective values and generated manifests remain unsupported.

`SEC-HELM-HTTP-REPOSITORY-001` identifies literal Chart.yaml dependency repository URLs using cleartext `http://`, without emitting the URL. It does not establish a download, trust, provenance verification or deployment. A similarly named field in values.yaml does not trigger this chart rule.

References: [Helm charts](https://helm.sh/docs/topics/charts/), [PyYAML](https://pyyaml.org/wiki/PyYAMLDocumentation). Chart parsing does not certify any Helm release/version.

All fixtures are CodeSpyglass-authored synthetic examples. Output contains numeric counts, stable rule IDs and line locations, never configuration values, commands, addresses, source excerpts or object names. Source paths can still be sensitive. No target tools, project configuration, constructors, external resources or templates execute. Counts are declarations/references in the supplied files, not deployed resources, operational effectiveness, dependency resolution, successful builds or security certification.

The `infrastructure-static-v1` capability profile marks all four callable complexity metrics **not applicable**. Parser failures/templates/unsupported source are partial with null supported measurements. Completed zero means a supported syntax pattern was measured and absent; unsupported/N/A values remain null. Resource, command and dependency counts must be interpreted by their pack's declared scope, not added into a universal quality score.
