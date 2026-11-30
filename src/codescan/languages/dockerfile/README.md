# Dockerfile pack

Uses pinned `tree-sitter-dockerfile` 0.2.0 (MIT) for conventional Dockerfile names and variants. It does not invoke Docker, BuildKit, build contexts, shell scripts, mounts, image pulls or registries. The pinned grammar may not understand newer instructions/extensions; unsupported/error-recovered source is partial, never guessed.

Files with no terminal newline receive a parser-only newline to accommodate the pinned grammar. Original source, byte offsets and instruction line numbers are preserved; malformed instructions still fail parsing.

Metrics: documents = one nonempty Dockerfile; commands = RUN/CMD/ENTRYPOINT instruction declarations (a multiline shell script remains one declaration); dependencies = FROM image references, including references to earlier stages without resolution. Infrastructure resource count is N/A: build stages are not cloud resource declarations. These counts do not describe successful commands, unique packages, resolved images or deployed workloads.

`SEC-DOCKERFILE-LATEST-001` detects explicit `:latest` FROM tags without a digest; it does not claim other tags are immutable or safe. `SEC-DOCKERFILE-ROOT-001` detects explicit USER root/UID 0 declarations, including build stages. Neither rule establishes the final selected runtime stage/user or a vulnerability. Inherited users, variables, external image metadata and actual container settings are unknown. Only rule IDs and instruction lines are emitted.

References: [Dockerfile reference](https://docs.docker.com/reference/dockerfile/), [grammar/license](https://github.com/camdencheek/tree-sitter-dockerfile).

All fixtures are CodeScan-authored synthetic examples. Output contains numeric counts, stable rule IDs and line locations, never configuration values, commands, addresses, source excerpts or object names. Source paths can still be sensitive. No target tools, project configuration, constructors, external resources or templates execute. Counts are declarations/references in the supplied files, not deployed resources, operational effectiveness, dependency resolution, successful builds or security certification.

The `infrastructure-static-v1` capability profile marks all four callable complexity metrics **not applicable**. Parser failures/templates/unsupported source are partial with null supported measurements. Completed zero means a supported syntax pattern was measured and absent; unsupported/N/A values remain null. Resource, command and dependency counts must be interpreted by their pack's declared scope, not added into a universal quality score.
