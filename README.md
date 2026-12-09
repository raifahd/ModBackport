# ModBackport

ModBackport helps Minecraft Java Edition mod authors evaluate a prospective backport to **Minecraft 1.17.1 Forge**. Milestone one provides private JAR inspections, declared dependency and licence evidence, Java class-version evidence, declared target blockers and a Modrinth search for an existing target release. Reports show build and game tests as `not_run`.

## Local development

Use Docker Engine and Docker Compose v2.20 or later with access to the Docker socket and the package and image registries. From the repository root on Linux, run:

```sh
cp .env.example .env
printf '\nDOCKER_SOCKET_GID=%s\n' "$(stat -c %g /var/run/docker.sock)" >> .env
docker compose --profile image-only build parser-image
docker compose up --build --wait
```

Open [http://localhost:3000](http://localhost:3000), register, and upload a mod JAR from the dashboard. Set `DOCKER_SOCKET` and `DOCKER_SOCKET_GID` to match your installation when using a different Unix socket. The local stack exposes the website on loopback and uses a private development storage bucket. Use `docker compose down` to stop while retaining data.

The GitHub test run started the stack from a clean checkout and passed the upload, privacy, and desktop and mobile browser checks using the checked-in dependency versions. See [PROJECT_STATUS.md](PROJECT_STATUS.md).

- [Architecture and API contracts](ARCHITECTURE.md)
- [Development and verification](DEVELOPMENT.md)
- [Security and privacy](SECURITY.md)
- [Forge smoke fixture](infra/forge/README.md)
- [Local source analyzer](services/source-analysis/README.md)
