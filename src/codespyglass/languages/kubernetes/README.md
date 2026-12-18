# Kubernetes manifest pack

Uses PyYAML 6.0.4 (MIT) only to compose inert scalar/sequence/mapping nodes. Inputs require root `apiVersion` and `kind`; core detection uses those schema clues or explicit Kubernetes paths, not arbitrary YAML/JSON suffixes. Strict JSON rejects duplicate/non-finite values. YAML duplicates, aliases/cycles, merge instructions, unsafe/unknown tags, excessive depth and oversized input are unsupported. No kubectl, API server, admission controller, Kustomize, Helm or target code runs.

Metrics: documents = nonempty YAML/JSON documents; resources = objects with declared kind, with `kind: List` counted by its items; dependencies = declared `image` fields in recognized containers/initContainers/ephemeralContainers collections. Image versions, effective pod specs, pull policy and transitive images are not resolved. Commands are N/A: container commands are configuration values and are not shell-parsed.

`SEC-KUBERNETES-PRIVILEGED-001` recognizes an explicit boolean `securityContext.privileged: true` under declared container collections. A quoted string is not treated as a boolean. This does not establish activation, admission acceptance, actual privilege, workload necessity or vulnerability. Overlay/rendered state and cluster-wide policy are unavailable. This is structural source analysis, not full Kubernetes/OpenAPI schema validation.

References: [Kubernetes objects](https://kubernetes.io/docs/concepts/overview/working-with-objects/), [Pod Security Standards](https://kubernetes.io/docs/concepts/security/pod-security-standards/), [PyYAML](https://pyyaml.org/wiki/PyYAMLDocumentation).

All fixtures are CodeSpyglass-authored synthetic examples. Output contains numeric counts, stable rule IDs and line locations, never configuration values, commands, addresses, source excerpts or object names. Source paths can still be sensitive. No target tools, project configuration, constructors, external resources or templates execute. Counts are declarations/references in the supplied files, not deployed resources, operational effectiveness, dependency resolution, successful builds or security certification.

The `infrastructure-static-v1` capability profile marks all four callable complexity metrics **not applicable**. Parser failures/templates/unsupported source are partial with null supported measurements. Completed zero means a supported syntax pattern was measured and absent; unsupported/N/A values remain null. Resource, command and dependency counts must be interpreted by their pack's declared scope, not added into a universal quality score.
