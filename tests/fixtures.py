from io import BytesIO
from struct import pack
from zipfile import ZIP_DEFLATED, ZipFile

FORGE = b"""
modLoader = "javafml"
loaderVersion = "[37,)"
license = "MIT"
[[mods]]
modId = "testmod"
version = "1.0"
displayName = "Test Mod"
[[dependencies.testmod]]
modId = "minecraft"
mandatory = true
versionRange = "[1.17.1,1.18)"
side = "BOTH"
[[dependencies.testmod]]
modId = "forge"
mandatory = true
versionRange = "[37,)"
"""


def header(major: int) -> bytes:
    return pack(">IHHH", 0xCAFEBABE, 0, major, 1)


def archive(entries: dict[str, bytes] | None = None) -> bytes:
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as jar:
        for name, value in (entries if entries is not None else {"META-INF/mods.toml": FORGE, "Mod.class": header(60)}).items():
            jar.writestr(name, value)
    return output.getvalue()


def dependency_source_zip():
    return archive({
        "src/main/java/Probe.java": b"class Probe {}",
        "src/main/resources/META-INF/mods.toml": b"""
modLoader = "javafml"
loaderVersion = "[37,)"
license = "MIT"
[[dependencies.probe]]
modId = "librarymod"
versionRange = "[2,)"
mandatory = true
""",
    })
