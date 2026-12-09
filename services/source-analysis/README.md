# Forge 1.17.1 source analysis

The command-line tool reads local Java source and reports missing Minecraft or Forge class names, method calls, and fields against the Forge 1.17.1 development classpath. Each finding includes a relative file name, a line and a column. Use source you are authorized to inspect. The dashboard accepts source ZIPs when the isolated source parser is installed and enabled.

## Build and run

From the repository root, use Maven and JDK 17 or newer to package the analyzer. The analyzer also runs on JDK 16. Build the trusted Forge fixture to resolve its development classpath, then ask the analyzer to build a local index from it.

```sh
mvn --batch-mode --file services/source-analysis/pom.xml package
python3 -m unittest discover -s tests/source_analysis -v
docker build --platform linux/amd64 -t modbackport-forge-smoke infra/forge
docker run --rm --network none \
  --volume "$PWD/services/source-analysis/target/source-analysis.jar:/source-analysis.jar:ro" \
  modbackport-forge-smoke sh -ec '
    java -jar /source-analysis.jar index /smoke/build/analysis-classpath.txt /tmp/types.txt
    cat /tmp/types.txt
  ' > /tmp/modbackport-forge-1.17.1-types.txt
```

Point the scanner at the main Java source directory of the mod, usually `src/main/java`, or give it a ZIP containing the source. The scan opens Java files inside the ZIP in place and reports their paths relative to the archive.

```sh
java -Xmx256m -jar services/source-analysis/target/source-analysis.jar scan \
  /tmp/modbackport-forge-1.17.1-types.txt /path/to/mod-source.zip
```

The scanner parses Java syntax through Java 21. It checks explicit imports, fully qualified type and annotation names, and selected method and field references. For object calls, it uses types from local declarations, parameters, casts, and direct constructions. It also follows simple `var` initializers from constructions, casts, or another known variable. Method checks use the method name and argument count, including variable-length argument lists. The scanner skips member checks when it cannot establish the type or when the target index lacks information about a parent type. It reports files it could not parse and includes up to 1,000 findings. The report also carries the total finding count. When Forge metadata is present, it shows declared dependencies and licences and lists licence file paths. It does not determine permission to modify or share the mod. A missing type means the name is absent from the index under Mojang's official names. Source using different names needs to be remapped first.

ZIP inputs are limited to 32 MiB and 12,000 entries. The scanner accepts up to 3,000 Java files, totaling at most 32 MiB when expanded, and skips individual Java files over 1 MiB. It rejects unsafe archive paths, duplicate paths, and excessive expansion. The website uses the same ZIP limits in its isolated source worker.

Inferred method return types, argument type matching, access permissions, wildcard imports, and third-party dependency checks remain outside this scan. Rebuild an older index with the Forge fixture’s Java 16 to enable the newer member checks. The scan never invokes an uploaded build script or executes the source. A clean report still needs a build and gameplay testing. GitHub can check the analyzer against the real Forge target through the optional Forge smoke run.

## Enable private source uploads

Run these commands from the project root after packaging the analyzer and building the trusted Forge image above.

```sh
sh infra/forge/build-source-parser.sh
docker compose --profile image-only build parser-image
SOURCE_ANALYSIS_ENABLED=true docker compose up --build --wait
```

Set `SOURCE_ANALYSIS_ENABLED=true` in your local `.env` to keep the setting for later starts. In the dashboard, select **Analyze Java source**, attach a **Java source ZIP**, and click **Analyze source**. The report stays with that private upload and is removed when you delete the upload. If you enter a Modrinth project ID or slug, the report includes a target release check. The ZIP, private source details and hash stay out of that lookup. The report also shows mismatched Forge version requirements, loaders that would need a migration, and required dependencies that still need a target release. Download the checklist for review or compare two completed source reports to see what changed.

## Opt-in Java compile check

Build the isolated compiler image using the same trusted Forge fixture. It copies that fixture’s Java 16 toolchain and development classpath without running the uploaded build scripts.

```sh
sh infra/forge/build-source-compiler.sh
SOURCE_ANALYSIS_ENABLED=true SOURCE_COMPILE_ENABLED=true docker compose up --build --wait
```

Select **Also check Java compilation** when you submit a source ZIP. The report shows compilation diagnostics from the selected Java files. The compiler disables annotation processing, produces no downloadable file, and deliberately omits the mod’s own build scripts and private dependencies. Projects with multiple main source directories need module-by-module checks. A successful result confirms Java compilation only.

## Make a reviewable patch from your edits

If you have an original source ZIP and your own revised source ZIP, use the local patch preview to turn supported source and loader-manifest changes into a standard Git patch. The command does not modify either ZIP. It omits build scripts, binaries and licence files.

```sh
PYTHONPATH=services/worker python3 -m processor.patch_preview original.zip revised.zip > review.patch
```

Review the patch in an editor. It can show Java, Kotlin and Scala text changes even though the source analyzer checks Java. Compilation and in-game testing are separate.

- [ForgeGradle development setup](https://docs.minecraftforge.net/en/fg-5.x/gettingstarted/)
- [JavaParser](https://github.com/javaparser/javaparser)
- [ASM](https://asm.ow2.io/)

## Recover source for private review

Use this local workflow when the author has authorized source recovery and the official release check found no target version. Build the pinned Vineflower image from the repository root.

```sh
docker build --platform linux/amd64 -f services/worker/SourceRecovery.Dockerfile -t modbackport-source-recovery:local .
mkdir -p .modbackport-private
PYTHONPATH=services/worker python3 -m processor.source_recovery --authorized /path/to/forge-mod.jar .modbackport-private/review.zip
```

The command runs in an offline disposable container. The review ZIP holds recovered Java, the original Forge manifest, pack metadata, available root licence notices, and the original files under `assets/`, `data/` and `resourcepacks/`. It keeps service registration files for interfaces declared in the original JAR. It also retains Mixin and Forge Jar-in-Jar configuration for review. Nested archives and uploaded build scripts stay in the original JAR. The candidate builder reports Mixin and Jar-in-Jar support as build blockers. Review reconstructed code, resolve the original game's member names and check whether resource formats need changes for 1.17.1. The normal source scanner can read the review ZIP. Keep it private and check permission separately before sharing a build.

The dashboard can run this recovery step when `SOURCE_RECOVERY_ENABLED=true` and the recovery image is available. Upload a JAR and choose **Start backport**. From the report, download the recovered source ZIP or choose **Analyze recovered source** when source analysis is enabled. Recovery recognizes Forge, NeoForge, Fabric, Quilt and legacy Forge manifests.

## Check a port with pinned local libraries

A local Java compile check can use additional approved JARs while the port is under review. Prepare the source parser and candidate builder images before running it. Supply each local library's SHA-256 from a trusted source.

```sh
PYTHONPATH=services/worker python3 -m processor.local_compile \
    --library "$LIBRARY_SHA256=/path/to/library.jar" \
    .modbackport-private/review.zip .modbackport-private/compile-report.json
```

The libraries are verified before staging. The isolated compiler receives the ZIP over stdin and disables annotation processing. This check writes a private report. Runtime packaging of additional dependencies is a separate build step.

## Adapt supported Minecraft resource IDs

With permission to change the source, run the analyzer on a source ZIP to create a new review ZIP and a list of changed calls.

```sh
java -jar services/source-analysis/target/source-analysis.jar adapt --authorized \
    .modbackport-private/source.zip .modbackport-private/adapted.zip
```

This pass replaces selected calls to Minecraft’s newer `ResourceLocation` and `Component` factories with their 1.17.1 constructors. It uses explicit imports or fully qualified names and preserves argument expressions, including nested text factory calls. The `tryBuild` rule applies to valid literal namespace and path pairs. It leaves invalid inputs and ambiguous references for review. It also ports simple Forge `RegisterKeyMappingsEvent` handlers to `FMLClientSetupEvent` and `ClientRegistry.registerKeyBinding`. Forms that use the newer event for anything besides registration stay for review. The command preserves the original ZIP and writes an adapted ZIP when a rule applies.

The same pass can retarget literal JavaFML, Minecraft and Forge version requirements in `mods.toml` when a simple numeric range requires a newer version. It sets those entries to the exact build target. Compatible ranges, other dependencies and ranges that need interpretation stay as written. These proposed metadata edits still require a compatible build and a game test.

In the dashboard, open a completed source report and choose **Apply supported source changes**. Review the changed lines and **Download adapted source ZIP**. With candidate builds enabled, use **Build reviewed ZIP** from that report to build the adapted copy.

## Build a reviewed Forge candidate locally

Prepare the trusted candidate builder image. Check the publisher’s official Minecraft 1.17.1 releases and confirm that you can build the reviewed source and that its required notices are included. Use a new output path in the private workspace.

```sh
PYTHONPATH=services/worker python3 -m processor.candidate_builder --reviewed \
    .modbackport-private/reviewed.zip .modbackport-private/candidate.jar
```

The command uses the dashboard’s offline builder. It accepts a supported single-module Forge source ZIP and prints the resulting JAR’s SHA-256. Projects with required external mods still need a dependency build setup. A successful build leaves the Minecraft game test pending.
