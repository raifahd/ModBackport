# ModBackport

ModBackport helps Minecraft Java Edition mod authors evaluate a prospective backport to **Minecraft 1.17.1 Forge**. Milestone one provides private JAR inspections, declared dependency and licence evidence, Java class-version evidence, declared target blockers and a Modrinth search for an existing target release. Reports show build and game tests as `not_run`.

## Current coverage

| Input | What ModBackport can check |
| --- | --- |
| A built mod JAR | Loader metadata, declared dependencies, Java class versions, and an optional Modrinth release lookup. |
| A Forge Java source ZIP | Selected type, method and field references, dependency and licence evidence, and an optional Java compile check against Forge 1.17.1. |
| Fabric, Quilt, or NeoForge source metadata | Recognized loader evidence and a migration warning. Projects with several loaders get a prompt to identify the Forge source set. |
| Other languages, custom toolchains, or multiple modules | Some archive and declaration evidence may be available. Compilation checks have deliberately narrower coverage. |

With source recovery, analysis and candidate builds enabled, **Start backport** takes one mod JAR through recovery, supported changes and a candidate build. The same report shows the changes, a download when the build succeeds, or the blocker when it cannot finish. Uploading the identical original JAR can reuse a private candidate you marked as passed in Minecraft while its report is still available. Other mods may still need code changes, dependencies or build support that the automatic workflow does not provide.

Automatic changes include recognizable Forge version declarations, selected Minecraft resource ID and text calls, and straightforward Forge keybinding registration. The worker detects these patterns in the recovered code and uses the resulting source for the candidate build.

## Local development

Use Docker Engine and Docker Compose v2.20 or later with access to the Docker socket and the package and image registries. From the repository root on Linux, run:

```sh
cp .env.example .env
printf '\nDOCKER_SOCKET_GID=%s\n' "$(stat -c %g /var/run/docker.sock)" >> .env
docker compose --profile image-only build parser-image
docker compose up --build --wait
```

Open [http://localhost:3000](http://localhost:3000), register, and upload a mod JAR from the dashboard. Set `DOCKER_SOCKET` and `DOCKER_SOCKET_GID` to match your installation when using a different Unix socket. The local stack exposes the website on loopback and uses a private development storage bucket. Use `docker compose down` to stop while retaining data.

Use **Check a Modrinth modpack** to check the mod files listed in an `.mrpack` export against Forge 1.17.1. Open the listed releases to review individual mods. The check runs before pack assembly and a Minecraft game test.

The GitHub test run started the stack from a clean checkout and passed the upload, privacy, and desktop and mobile browser checks using the checked-in dependency versions. See [PROJECT_STATUS.md](PROJECT_STATUS.md).

- [Architecture and API contracts](ARCHITECTURE.md)
- [Development and verification](DEVELOPMENT.md)
- [Security and privacy](SECURITY.md)
- [Forge smoke fixture](infra/forge/README.md)
- [Local source analyzer](services/source-analysis/README.md)
