from modcontracts.report import CompatibilityReport, Finding, InputEvidence, Lookup, Metadata, Target

from modcontracts.source_report import ForgeDependency, SourceAnalysis, SourceCompatibilityReport, SourceFinding, SourceScan

from .candidate_builder import MOD_ID
from .source_readiness import assess_dependency, loader_readiness
from .version_ranges import includes_version

LIMITATIONS = [
    "This report covers supported archive metadata and selected Java class-file headers.",
    "Numeric hard version ranges are checked for required Minecraft and Forge dependencies in Forge mods.toml. Other declarations and third-party dependencies need separate review.",
    "Class-file checks follow standard Java 16 JAR lookup rules. Minecraft and Forge API calls, class loading and gameplay remain unverified.",
    "Nested JARs and entries outside the supported inspection formats were skipped. Archive validation does not verify the contents of skipped entries.",
    "Release lookup covers the identified public Modrinth project.",
]


def build_report(input_evidence: InputEvidence, metadata: Metadata, lookup: Lookup) -> CompatibilityReport:
    target = Target()
    findings = []
    if metadata.loader == "forge" and any(path.casefold() == "meta-inf/mods.toml" for path in metadata.sources):
        declared_targets = {"minecraft": ("Minecraft", target.minecraft), "forge": ("Forge", target.forge)}
        for identifier, (label, version) in declared_targets.items():
            requirements = [
                requirement for requirement in metadata.dependencies
                if requirement.id == identifier and requirement.required is True and requirement.constraint
            ]
            excluded = []
            unknown = []
            for requirement in requirements:
                declaration = requirement.constraint
                if declaration is None:
                    continue
                result = includes_version(declaration, version)
                evidence = f"{requirement.owner} requires {identifier} {declaration}"
                if result is False:
                    excluded.append(evidence)
                elif result is None:
                    unknown.append(evidence)
            if excluded:
                findings.append(Finding(
                    code=f"{identifier}_target_excluded", severity="error",
                    message=f"The required {label} version range excludes {version}.", evidence=excluded,
                ))
            if unknown:
                findings.append(Finding(
                    code=f"{identifier}_range_unsupported", severity="info",
                    message=f"The inspection could not evaluate some required {label} version declarations.",
                    evidence=unknown,
                ))
    if metadata.loader != "forge":
        findings.append(Finding(
            code="loader_" + metadata.loader,
            severity="error" if metadata.loader in ("fabric", "neoforge") else "warning",
            message="The archive does not have unambiguous Forge loader evidence.",
            evidence=metadata.loader_markers or ["No supported loader markers found"],
        ))
    if metadata.java_evidence == "above_java_16":
        headers = metadata.java_target_headers
        evidence = [f"{headers.above_target_count} affected class files"] if headers is not None else []
        findings.append(Finding(
            code="java_class_version", severity="error",
            message="Java 16 cannot load some of the class files it would select from this JAR.",
            evidence=evidence,
        ))
    if metadata.malformed_class_headers:
        findings.append(Finding(code="class_header_invalid", severity="warning", message="Some class-file headers could not be read.", evidence=[str(metadata.malformed_class_headers)]))
    if metadata.skipped.get("invalid_metadata"):
        findings.append(Finding(code="metadata_invalid", severity="warning", message="Some metadata could not be parsed.", evidence=metadata.sources))
    if not metadata.minecraft_constraints:
        findings.append(Finding(code="minecraft_range_unknown", severity="warning", message="No supported Minecraft version declaration was found.", evidence=metadata.sources))
    required_mods = [
        f"{requirement.id} {requirement.constraint or '(version unspecified)'}"
        for requirement in metadata.dependencies
        if requirement.required is True and requirement.id not in ("minecraft", "forge", "neoforge", "fabricloader", "java")
    ]
    if required_mods:
        findings.append(Finding(
            code="required_mods", severity="info",
            message="Verify target-compatible versions of these required mods before attempting a backport.",
            evidence=list(dict.fromkeys(required_mods)),
        ))
    if not metadata.licences:
        findings.append(Finding(code="licence_unknown", severity="info", message="No licence declaration was found in the inspected metadata.", evidence=metadata.sources))
    if lookup.status == "found":
        stable = any(version.channel == "release" for version in lookup.versions)
        findings.append(Finding(code="target_release_found", severity="info", message="The Modrinth project lists a stable release for the target." if stable else "The Modrinth project lists prerelease builds for the target.", evidence=[version.id for version in lookup.versions]))
    limitations = LIMITATIONS.copy()
    if lookup.match_method == "user_selected":
        limitations.append("You selected this project. The release lookup does not verify that the uploaded file belongs to it.")
    return CompatibilityReport(input_evidence=input_evidence, target=target, metadata=metadata, official_release_lookup=lookup, findings=findings, limitations=limitations)



def build_source_report(
    input_evidence: InputEvidence, scan: SourceScan, release: Lookup | None,
) -> SourceCompatibilityReport:
    target = Target()
    assessed: list[SourceFinding] = []
    dependencies: dict[str, list[str]] = {}
    loaders = {finding.symbol for finding in scan.findings if finding.code == "source_loader_detected"}
    loader = loader_readiness(loaders)
    if loader is not None:
        code, message = loader
        assessed.append(SourceFinding(file="", line=1, column=1, code=code, symbol=message))
    for declaration in scan.declarations:
        result = assess_dependency(
            declaration.loader, declaration.id, declaration.constraint, required=declaration.required,
            minecraft=target.minecraft, forge=target.forge,
        )
        if result is not None:
            code, message = result
            if code == "source_dependency_needs_release" and MOD_ID.fullmatch(declaration.id):
                ranges = dependencies.setdefault(declaration.id, [])
                if declaration.constraint not in ranges:
                    ranges.append(declaration.constraint)
            # Keep each module/manifest's evidence separate, even when dependency names match.
            if declaration.owner:
                message = f"{declaration.owner}: {message}"
            assessed.append(SourceFinding(
                file=declaration.file, line=declaration.line, column=declaration.column, code=code, symbol=message,
            ))

    # Older parser images do not provide dependency declarations. Keep their original findings.
    analysis = SourceAnalysis.model_validate(scan.model_dump(exclude={"declarations"}))
    analysis = analysis.model_copy(update={
        "findings": (assessed + analysis.findings)[:1000],
        "findingCount": len(assessed) + analysis.findingCount,
    })
    return SourceCompatibilityReport(
        input_evidence=input_evidence,
        source_analysis=analysis,
        forge_dependencies=[ForgeDependency(mod_id=mod_id, ranges=ranges) for mod_id, ranges in sorted(dependencies.items())],
        official_release_lookup=release,
    )
