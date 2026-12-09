"""Classify source prerequisites without interpreting unsupported version syntax."""
from .version_ranges import includes_version

LOADER_NAMES = {"forge": "Forge", "fabric": "Fabric", "neoforge": "NeoForge", "quilt": "Quilt"}
PLATFORM_IDS = {"minecraft", "forge", "javafml", "java", "neoforge", "fabricloader", "quilt_loader"}


def loader_readiness(loaders: set[str]) -> tuple[str, str] | None:
    known = loaders & LOADER_NAMES.keys()
    if not known:
        return "source_loader_unknown", "No supported loader manifest could be read."
    if len(known) > 1:
        labels = ", ".join(LOADER_NAMES[loader] for loader in sorted(known))
        return "source_loader_multiple", f"{labels}. Identify the Forge source set before making changes."
    if "forge" not in known:
        label = LOADER_NAMES[next(iter(known))]
        return "source_loader_migration", f"{label} source needs a loader migration before it can run on Forge."
    return None


def assess_dependency(
    loader: str,
    identifier: str,
    constraint: str,
    *,
    required: bool,
    minecraft: str,
    forge: str,
) -> tuple[str, str] | None:
    if not required or loader != "forge":
        return None

    platform = {
        "minecraft": ("Minecraft", minecraft),
        "forge": ("Forge", forge),
        "javafml": ("JavaFML", forge.split(".", 1)[0]),
    }.get(identifier)
    if platform is not None:
        label, version = platform
        match = includes_version(constraint, version)
        if match is False:
            return "source_target_excluded", f"{label} {constraint} excludes the target {version}."
        if match is None:
            return "source_target_unresolved", f"{label} requirement {constraint or '(unspecified)'} needs review for {version}."
        return None
    if identifier not in PLATFORM_IDS:
        suffix = f" {constraint}" if constraint else ""
        return "source_dependency_needs_release", f"Check for a Forge {minecraft} version of {identifier}{suffix}."
    return None
