# Development

The architecture is approved. Update [PROJECT_STATUS.md](PROJECT_STATUS.md) as each item lands and record the command or observation that verified it.

## Milestone one

| Workstream | Acceptance criteria |
| --- | --- |
| Repository and local stack | Provide Docker Compose, service Dockerfiles, migrations, dependency lockfiles and an `.env.example` with credential names and safe development defaults. Start the web app, API, PostgreSQL, Redis, private object storage and worker from a clean checkout. |
| Accounts and website | Build a responsive public home, registration, sign-in and dashboard with keyboard navigation, labelled forms and accessible job-state announcements. Explain the 1.17.1 Forge target and current inspection coverage. Verify that unauthenticated users and other accounts cannot access private uploads or results. |
| Upload and processing | Accept bounded, private JAR uploads and show real upload, queue, inspection, retry and failure states. Demonstrate end-to-end processing through PostgreSQL, Redis and object storage, including broker downtime and redelivery. |
| Modrinth lookup | Support explicit project lookup and consent-based hash identification. Use the fixed Forge and 1.17.1 filters. Test stable, prerelease, no match, unknown identity, throttle and upstream failure cases. |
| JAR inspector and report | Inspect supported metadata and class headers from known fixtures. Show any required Minecraft or Forge range that excludes the target, dependencies, licence evidence and gaps alongside the existing-release result. Expose sanitized job events and explicit build and game-test outcomes of `not_run`. |
| Target toolchain | Pin the JDK 16 and Forge MDK inputs and verify compilation of a trusted fixture. Keep that smoke test outside the public inspection workflow. |
| Release verification | Verify the stack from a clean checkout, run API and worker unit tests, run integration tests against Compose services and exercise the dashboard with browser tests at desktop and mobile sizes. Include ownership isolation, queue failure recovery, invalid archive limits and keyboard navigation. |

Set up local integration with fixture JARs and a deterministic mock Modrinth service. Make the live Modrinth smoke check separate so CI remains independent of upstream availability. Environment settings will cover the public origin, database and broker URLs, storage endpoint and credentials, session lifetime, Modrinth user agent, upload and parser limits, and retention periods.

## Verification commands

Run the parser and launcher unit tests using the standard library.

```sh
PYTHONPATH=services/worker:tests python3 -m unittest discover -s tests/unit -v
```

The integration profile uses an independent Compose project and a deterministic Modrinth service. Stop the ordinary stack first to free port 3000.

```sh
docker compose -p modbackport-test -f compose.yaml -f infra/compose/test.yaml --profile image-only build parser-image
docker compose -p modbackport-test -f compose.yaml -f infra/compose/test.yaml up --build --wait
docker compose -p modbackport-test -f compose.yaml -f infra/compose/test.yaml --profile test run --rm integration
docker compose -p modbackport-test -f compose.yaml -f infra/compose/test.yaml --profile test run --rm --entrypoint python integration -m unittest discover -s /tests/unit -p check_modrinth.py -v
PYTHONPATH=tests python3 -c "from pathlib import Path; from fixtures import archive; Path('/tmp/modbackport-test.jar').write_bytes(archive())"
cd apps/web
npm install
npx playwright install chromium
npm run typecheck
npm run test:e2e
```

The browser suite exercises the same live stack at desktop and mobile sizes. For an isolated test run, remove retained test project data only when you intend to discard it. From the repository root, run `docker compose -p modbackport-test -f compose.yaml -f infra/compose/test.yaml down` to stop the test services.

For a live Modrinth smoke check, use “Check releases” on the dashboard with the ordinary local stack and a known project. The browser and automated integration tests use the mock service. Run the trusted Forge build separately as documented in [the Forge fixture instructions](infra/forge/README.md).

## Contracts and dependencies

Export the FastAPI OpenAPI document from the running service and regenerate the frontend types from the repository root.

```sh
docker compose exec -T api python /app/contracts/export_openapi.py > packages/contracts/openapi.json
npm --prefix apps/web run contracts
```

Direct npm and Python dependencies are version-pinned. Generate and verify the transitive lockfiles with registry access. For development, the web Dockerfile uses `npm ci` when a lockfile is present.


## Later milestones

1. **Source and API analysis.** Accept source in a private workspace, resolve licence and dependency evidence, and compare ASM and JavaParser findings against the target API index.
2. **Reviewed patches and builds.** Produce source diffs with evidence, require review and compile in a disposable Java 16 ForgeGradle worker. Gate backports on an existing official release check and a recorded licence review.
3. **Runtime verification.** Run applicable isolated server and client smoke tests against built artefacts and record explicit outcomes. Evaluate experimental decompilation separately after licence and security review.
