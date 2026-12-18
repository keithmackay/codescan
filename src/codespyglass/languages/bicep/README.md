# Bicep pack

Uses pinned MIT `tree-sitter-bicep` 1.1.0 for `.bicep`. No Bicep compilation, Azure calls, module downloads, deployment, external file functions or target commands execute. Syntax acceptance does not validate Azure resource types/API versions or effective deployment state. `.bicepparam` has no declared parser coverage.

Metrics: documents = one nonempty source; resources = parsed resource declarations, including existing references; dependencies = module declarations. These are source declarations/references, not unique deployed entities or a resolved dependency graph. Commands and callable complexity are N/A.

`SEC-BICEP-PUBLIC-SOURCE-001` reviews explicit all-address sourceAddressPrefix/sourceAddressPrefixes literals within declared Microsoft.Network resource bodies. This does not establish inbound allow rules, reachability, ports, activation, effective network controls or vulnerability. Only direct scalar/array string literals are checked; descendant literals inside calls, ternaries or object keys are excluded. Computed/interpolated values are not evaluated; custom/non-network resource properties are outside this rule.

References: [Bicep overview](https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/overview), [network security groups](https://learn.microsoft.com/en-us/azure/virtual-network/network-security-groups-overview), [grammar/license](https://github.com/tree-sitter-grammars/tree-sitter-bicep).

All fixtures are CodeSpyglass-authored synthetic examples. Output contains numeric counts, stable rule IDs and line locations, never configuration values, commands, addresses, source excerpts or object names. Source paths can still be sensitive. No target tools, project configuration, constructors, external resources or templates execute. Counts are declarations/references in the supplied files, not deployed resources, operational effectiveness, dependency resolution, successful builds or security certification.

The `infrastructure-static-v1` capability profile marks all four callable complexity metrics **not applicable**. Parser failures/templates/unsupported source are partial with null supported measurements. Completed zero means a supported syntax pattern was measured and absent; unsupported/N/A values remain null. Resource, command and dependency counts must be interpreted by their pack's declared scope, not added into a universal quality score.
