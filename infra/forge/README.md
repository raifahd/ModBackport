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
