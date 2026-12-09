# Forge 1.17.1 source analysis

The command-line tool reads local Java source and reports missing Minecraft or Forge class names, method calls, and fields against the Forge 1.17.1 development classpath. Each finding includes a relative file name, a line and a column. Use source you are authorized to inspect. The public dashboard still accepts JAR inspections only.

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

The scanner parses Java syntax through Java 21. It checks explicit imports, fully qualified type and annotation names, and selected method and field references. For object calls, it uses the declared type of a method or constructor parameter, a cast, or a direct construction. Method checks use the method name and argument count, including variable-length argument lists. The scanner skips member checks when it cannot establish the type or when the target index lacks information about a parent type. It reports files it could not parse and includes up to 1,000 findings. The report also carries the total finding count. A missing type means the name is absent from the index under Mojang's official names. Source using different names needs to be remapped first.

ZIP inputs are limited to 32 MiB and 12,000 entries. The scanner accepts up to 3,000 Java files, totaling at most 32 MiB when expanded, and skips individual Java files over 1 MiB. It rejects unsafe archive paths, duplicate paths, and excessive expansion. Source ZIPs are read locally by the tool. The website upload flow remains a later step.

Local variable type resolution, inferred receiver types, argument type matching, access permissions, wildcard imports, and third-party dependency checks remain outside this scan. Rebuild an older index with the Forge fixture’s Java 16 to enable the newer member checks. The scan never invokes an uploaded build script or executes the source. A clean report still needs a build and gameplay testing. GitHub can check the analyzer against the real Forge target through the optional Forge smoke run.

- [ForgeGradle development setup](https://docs.minecraftforge.net/en/fg-5.x/gettingstarted/)
- [JavaParser](https://github.com/javaparser/javaparser)
- [ASM](https://asm.ow2.io/)
