# CloudFormation pack

Uses PyYAML 6.0.4 (MIT) to compose inert YAML/JSON nodes and requires a Resources mapping. Core detection uses explicit CloudFormation paths or root Resources plus version/resource-type evidence. Known CloudFormation intrinsic tags (Ref/Sub/GetAtt/Join/If and the documented allowed set) remain opaque, never evaluated. JSON must be strict; duplicates, aliases/cycles, merge instructions and unknown/unsafe tags are rejected. No AWS calls, transforms, macros, deploys, user-data commands or target tools run.

Metrics: documents = nonempty mapping documents; resources = entries in Resources. Commands are N/A; user-data is not shell-parsed. Dependency/reference graph analysis is explicitly unsupported, not a zero count. Intrinsics, conditions, nested stacks, template schemas and effective deployed resources are unresolved.

`SEC-CLOUDFORMATION-PUBLIC-INGRESS-001` reviews literal all-address CidrIp/CidrIpv6 values on AWS::EC2::SecurityGroupIngress properties or AWS::EC2::SecurityGroup ingress entries. Intrinsic values are not treated as literal addresses. No reachability, ports, activation, actual policies or vulnerability is established.

References: [Template anatomy](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/template-anatomy.html), [intrinsic functions](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/intrinsic-function-reference.html), [security group rules](https://docs.aws.amazon.com/vpc/latest/userguide/security-group-rules.html).

All fixtures are CodeSpyglass-authored synthetic examples. Output contains numeric counts, stable rule IDs and line locations, never configuration values, commands, addresses, source excerpts or object names. Source paths can still be sensitive. No target tools, project configuration, constructors, external resources or templates execute. Counts are declarations/references in the supplied files, not deployed resources, operational effectiveness, dependency resolution, successful builds or security certification.

The `infrastructure-static-v1` capability profile marks all four callable complexity metrics **not applicable**. Parser failures/templates/unsupported source are partial with null supported measurements. Completed zero means a supported syntax pattern was measured and absent; unsupported/N/A values remain null. Resource, command and dependency counts must be interpreted by their pack's declared scope, not added into a universal quality score.
