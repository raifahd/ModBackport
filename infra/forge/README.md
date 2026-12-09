# Trusted Forge smoke fixture

Run from the repository root.

```sh
docker build --platform linux/amd64 -t modbackport-forge-smoke infra/forge
```

The build downloads and checksums Temurin 16.0.2+7 for x86-64 and the official Forge 1.17.1-37.1.1 MDK. It prints the MDK wrapper and ForgeGradle declaration, checks for the official 1.17.1 mappings, and applies the published distribution checksum to the Gradle 7.2 wrapper. The fixture pins ForgeGradle 5.1.77. The fixture build requires access to the dependency repositories and runs outside the public inspection stack.

- [Forge release and MDK checksum](https://files.minecraftforge.net/net/minecraftforge/forge/index_1.17.1.html)
- [Gradle distribution checksums](https://gradle.org/release-checksums/)
- [Temurin JDK release](https://github.com/adoptium/temurin16-binaries/releases/tag/jdk-16.0.2%2B7)
- [Linux x64 JDK checksum recorded by Buildroot](https://lists.buildroot.org/pipermail/buildroot/2021-September/308732.html)
- [ForgeGradle 5.1.77 coordinates](https://mvnrepository.com/artifact/net.minecraftforge.gradle/ForgeGradle/5.1.77)

The hosted smoke run downloaded the pinned inputs and built the trusted fixture. A full lock of Gradle's transitive dependencies remains open. See [PROJECT_STATUS.md](../../PROJECT_STATUS.md).

## Offline candidate builder

After building the trusted smoke image, build and test the candidate image from the repository root.

```sh
docker build --platform linux/amd64 -f services/worker/CandidateBuilder.Dockerfile -t modbackport-candidate-builder:local .
SOURCE_ANALYSIS_ENABLED=true SOURCE_BUILD_ENABLED=true PYTHONPATH=services/worker:tests python3 tests/verify_candidate.py
```

The fixture exports the compile classpath, runtime mappings and SpecialSource tool used by ForgeGradle’s `reobfJar` task into the trusted image. The candidate image contains those inputs and Java 16. It compiles reviewed Java source with annotation processing disabled, packages the Forge manifest and resources, and remaps Minecraft references for runtime. The fixture check verifies the remapped reference, Forge metadata, Java 16 class version, resource and licence notice in the resulting JAR. It does not start Minecraft.

To enable dashboard builds in a verified development stack, prepare the [source parser image](../../services/source-analysis/README.md), set `SOURCE_ANALYSIS_ENABLED=true` and `SOURCE_BUILD_ENABLED=true`, and recreate the Compose services. The Java-only compile check is optional and uses its own image. Both builder images can coexist.

The initial builder accepts one conventional Java source set under `src/main/java` and `src/main/resources`, either at the root of the ZIP or inside a project folder. Include a literal Forge 37 manifest at `META-INF/mods.toml` and all required licence notices. The builder preserves the resources and root licence and notice files. It supplies Minecraft 1.17.1 pack metadata when the resources omit `pack.mcmeta`. Projects needing external required mods, bundled binaries, generated sources, custom manifests, access transformers, coremods, mixin setup or custom Gradle steps need more work before they can use this flow.
