# Project status

## 2026-12-09 · Architecture review

| Area | Status | Evidence |
| --- | --- | --- |
| Workspace and layout | Prepared | No existing ModBackport directory found in the workspace scan. Created the service directory layout under `/home/fahd/ModBackport`. |
| Architecture, schema and API | Proposed for review | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Milestone one and test plan | Proposed for review | [DEVELOPMENT.md](DEVELOPMENT.md) |
| Threat model and privacy | Proposed for review | [SECURITY.md](SECURITY.md) |
| Forge target toolchain | Documented baseline | Official Forge documentation confirms Java 16 and lists `1.17.1-37.1.1` as recommended. Exact image pins and a trusted fixture build are pending. |
| Website, accounts, uploads, worker, lookup, inspector and reports | Pending | Application implementation and verification follow architecture review. |
| Backport execution, patch generation and decompilation | Future | Outside milestone one. |

Next step is review of the service boundaries, database design, lookup privacy defaults and milestone one acceptance criteria.

## Milestone one implementation

- Audited the verified root and read all five project documents. The service directories were empty and Git had not been initialized. Ran `git init -b main`.
- Stage A added the Compose topology, Python image and settings, storage adapter, database models and initial Alembic migration. `docker compose config --quiet` and Python compile checks passed. Compose startup verification is pending Docker daemon access.
- Stage B added FastAPI account routes, Argon2id, opaque revocable sessions, Redis throttling, origin checks and typed errors. Python compile checks passed. Live authentication awaits the integration environment.
- Attempted `docker compose up --build --wait`. The Docker daemon socket returned permission denied. This session also cannot resolve PyPI or Forge Maven.
- Stages C–F added bounded intake and private S3 writes, durable outbox delivery, fenced worker updates, expiry cleanup, the isolated parser and launcher, Modrinth lookup and report models. Python compile checks and Compose configuration validation passed. Runtime checks are tracked below.
- Stage G added the responsive Next.js site under `apps/web`, including real account forms, dashboard, release lookup, upload, progress, report, deletion and sign-out. The same-origin route handler streams uploads and forwards session cookies.
- Added the versioned Pydantic report models and frontend type snapshot. The snapshot was generated from the Python model declarations in this session. The standard OpenAPI export and TypeScript generator are wired and still need a run against live FastAPI.
- Added deterministic Modrinth fixtures, real-service workflow and fault tests, and Playwright desktop and mobile workflows. Files are under `tests` and `apps/web/e2e`.
- Added the separate trusted Forge fixture and checksum-guarded preparation in `infra/forge`. Source documentation confirms the MDK SHA-1, the Java 16 baseline and the Gradle 7.2 distribution checksums. The fixture pins Temurin 16.0.2+7, ForgeGradle 5.1.77, Forge 37.1.1 and Mojang 1.17.1 mappings.

### Verification results

| Workstream | Command or check | Result |
| --- | --- | --- |
| Stage A | `docker compose config --quiet` and equivalent with the test override and profile | Passed for both configurations. |
| Stages A–F | `python3 -m compileall -q services packages tests` | Passed. |
| Stage D | `PYTHONPATH=services/worker:tests python3 -m unittest discover -s tests/unit -v` | 11 tests passed. This covers archive fixtures, the parser CLI protocol and launcher pipe bounds. The container isolation controls still need a Docker run. |
| Stage E | `python3 -m unittest check_modrinth -v` with the project paths on `PYTHONPATH` | Blocked by missing `httpx`. |
| Stage G | Strict TypeScript check of the application source with locally available React and Node declarations and temporary Next.js module declarations | Passed. The full Next.js build and generated framework type check are pending dependency installation. |
| Stage G | `npm --prefix apps/web install --package-lock-only --ignore-scripts` with limited retries | Blocked by npm registry DNS resolution and an incomplete offline cache. The npm and Python transitive lockfiles remain pending. |
| Stage G | `npm --prefix apps/web run test:e2e` | Blocked by missing Playwright dependencies. |
| Docker integration | `docker compose up --build --wait`, parser image build and test profile integration run | Docker daemon returned permission denied. The full register-to-report workflow, real-service fault tests and sandbox deployment checks remain unverified. |
| Forge toolchain | `sh -n infra/forge/prepare.sh` | Passed. Forge Maven DNS failed during MDK download and Docker access blocked `docker build --platform linux/amd64 -t modbackport-forge-smoke infra/forge`. Inspecting the downloaded MDK, locking transitive dependencies and compiling the fixture remain pending. |

Milestone one is in implementation and verification. The public release acceptance criteria remain open until the stack, browser workflows, isolation and trusted Forge build pass in an environment with daemon and registry access.

## 2026-12-09 · Report findings follow-up

- A user ran Book of Dragons 1.4.2 through the dashboard and shared the completed job log and structured report. The report showed class format 61 and the required Minecraft, Forge and FAUNA Engine ranges. This confirms one user-observed upload-to-report run. The release lookup was skipped because no project was supplied.
- Added numeric hard Maven range checks for required Minecraft and Forge declarations in `services/worker/processor/version_ranges.py` and `reporting.py`. The dashboard now shows detected blockers at the top and explains skipped Modrinth checks in `apps/web/components/report.tsx`. Reports stored before this change keep their original findings.
- `PYTHONPATH=services/worker:tests python3 -m unittest discover -s tests/unit -v` passed all 14 tests. This includes the exclusion ranges from the user’s report, inclusive and exclusive endpoints, disjoint ranges, and unsupported declarations. `python3 -m compileall -q services packages tests` and `docker compose config --quiet` passed.
- Added integration coverage for a synthetic JAR with the same kinds of requirements and a browser assertion that a report with no known blocker still labels runtime compatibility unverified. Docker daemon access remains denied in this session. The new integration and browser checks are pending.
- The updated frontend report passed the limited TypeScript check with local React and Node declarations and temporary Next.js module declarations. Test Compose configuration validation passed. Running the integration profile still returned Docker socket permission denied.

## 2026-12-09 · Java class-file evidence

- The sandbox parser now chooses the appropriate entry for each class under standard Java 16 multi-release JAR lookup. It no longer counts a newer base entry when Java 16 would choose an eligible replacement. It counts the selected files with newer class formats and includes up to 20 example paths in the private report. Older reports still render without this optional evidence.
- Updated the report model, frontend types and Java details in the dashboard. A local OpenJDK `JarFile` check configured to use Java 16 lookup selected the same fixture entries as the parser.
- All 17 local unit tests passed using `PYTHONPATH=services/worker:tests python3 -m unittest discover -s tests/unit`. Python compilation, both Compose configurations, and the limited frontend TypeScript check passed. The Docker integration run still returned permission denied. Browser and Forge build verification are pending.

## 2026-12-09 · GitHub verification

- Confirmed the initial commit is on `main` and the branch tracks `origin/main`.
- Added `.github/workflows/verify.yml` to run the parser tests, real Compose API checks, mock Modrinth tests, desktop and mobile browser tests, and generated contract checks on GitHub. The workflow includes a separately selectable trusted Forge 1.17.1 fixture build and attaches resolved dependency lists from passing runs.
- Parsed the workflow YAML, checked every workflow shell step with `bash -n`, validated the test Compose configuration and ran `git diff --check`. All passed. The 17 local unit tests passed again.
- The new workflow is local. The first hosted run is pending publication of the workflow. Local Docker access is still denied, and hosted checks and the Forge fixture are still unverified.

## 2026-12-09 · Browser setup recovery

- The user observed the first GitHub run reach browser setup and stop showing progress after the Chromium download reached 100%.
- Updated `.github/workflows/verify.yml` to run desktop and mobile tests in the prebuilt Playwright 1.56.1 image, which includes the browser and its system libraries. Dependency installation, image pull, and the browser test now have separate five-minute limits. A newer push cancels an older run of the same workflow on the branch.
- Workflow YAML parsing, shell syntax checks, the Playwright package/image version comparison, and `git diff --check` passed. The replacement workflow has not run on GitHub yet.

## 2026-12-09 · Hosted website verification passed

- The user confirmed a green GitHub Actions run after the browser setup fix. The local branch tracks `origin/main` at `207a689`, the prebuilt Playwright image change. A green run of the inspection job covers the Compose setup, private upload and report checks, generated API types, and desktop and mobile browser tests.
- The separately triggered Forge fixture build and collecting the generated dependency locks remain pending confirmation.

## 2026-12-09 · Hosted Forge fixture build passed

- The user reported success after running the optional Forge smoke workflow. This verifies the trusted fixture build with the pinned Java 16 and Forge 1.17.1 toolchain, as reported by the user. No uploaded mod was part of that check.
- A `gh run list` attempt still could not connect to GitHub from this session. The dependency lists and generated API contracts from the successful run have not yet been collected into the repository.

## 2026-12-09 · Dependency locks and API contracts imported

- Imported the four files from the user's successful GitHub run. The npm lock matches the web manifest and records 143 package entries. The Python lock includes 49 pinned packages and agrees with all direct requirements. The committed OpenAPI snapshot and generated website types come from that run.
- Updated the web image to use `npm ci` and the Python image to use the resolved constraints. GitHub checks now detect differences in regenerated contracts and installed Python versions. The original ZIP remains local and is excluded from Git and Docker builds.
- All 17 local unit tests, the npm offline install dry run, compile checks, Compose configuration validation, workflow shell checks, and `git diff --check` passed. Docker image rebuild was blocked by local Docker socket permissions. The lock-backed build still needs a GitHub run after these changes are pushed.

## 2026-12-09 · Hosted build with locked dependencies passed

- The user confirmed a green run after pushing the lockfiles and generated types. The local `main` tracks `origin/main` at `9d937ff`, the dependency lock and OpenAPI commit.
- Milestone one’s inspection workflow has passed the hosted checks with the saved app dependencies, and the separate trusted Java 16 / Forge 1.17.1 build has passed. A full lock of the Forge fixture’s transitive Gradle dependencies remains outstanding. No uploaded mod was compiled or game-tested.
- The next development milestone is source analysis against the Forge 1.17.1 target. It will identify source locations and API references that need review before any patching.

## 2026-12-09 · Milestone two source analysis started

- Added a standalone Java analyzer under `services/source-analysis`. ASM records type names from the trusted Forge 1.17.1 development classpath. JavaParser reports missing explicit Minecraft and Forge type names with source file, line and column. Malformed files are reported separately. The dashboard does not yet accept source uploads.
- Extended the trusted Forge fixture to export its exact compile classpath. GitHub now runs synthetic source analysis tests on ordinary pushes and checks the real Forge index when the optional Forge job is selected.
- Compiled with `javac --release 16` on the local JDK using matching cached JavaParser, ASM and Gson versions. Both source analysis fixture tests and all 17 inspection unit tests passed. Maven packaging is pending a CI run because Maven is unavailable locally and the updated Docker smoke build returned socket permission denied.
- Source analysis covers named types. Method and field analysis, private source intake, and compilation or gameplay testing of uploaded mods remain pending.

## 2026-12-09 · Maven rate-limit recovery

- The first hosted source-analysis job reported HTTP 429 from Maven Central while resolving the resources plugin, before compilation or tests.
- The workflow now caches Maven downloads, waits 30 then 60 seconds before retrying a 429, and stops immediately for other failures. The optional Forge job uses the analyzer already built and tested in the same run.
- Locally verified workflow YAML and shell syntax. A simulated Maven command verified recovery, immediate failure for a compilation error, and the three-attempt limit. Both source analyzer fixture tests passed again after compiling with `javac --release 16`. Hosted verification of the updated workflow is pending.

## 2026-12-09 · Hosted source analyzer checks passed

- The user confirmed that the GitHub run succeeded after the Maven retry and cache change. The ordinary workflow packages the Java analyzer and verifies its file and line findings on sample source.
- The optional Forge job now builds the real target index and scans the trusted fixture with that same analyzer. A successful run of the updated optional job has not yet been reported.

## 2026-12-09 · Source analyzer verified against Forge 1.17.1

- The user confirmed that the updated optional Forge job succeeded. The job built the trusted fixture on Java 16, generated the type index from its actual Forge 37.1.1 development classpath, and used the same CI-tested analyzer to scan the fixture source.
- This confirms the real target-index workflow for the trusted fixture. Milestone two remains in development. Private source uploads, method and field checks, and builds or game tests of uploaded mods are still pending.

## 2026-12-09 · Static method and field checks added

- The analyzer now records static methods and fields from the trusted Forge classes. It reports file and line findings when a static import, a clearly named static field or nested type, or a static method with the given argument count is missing. If a required parent type is outside the index, the analyzer skips the uncertain finding.
- Existing type-only indexes still work. Rebuild the index to enable member checks. The optional Forge job now verifies that `MinecraftForge.EVENT_BUS` is recognized and an intentionally absent static method is reported.
- Compiled locally with `javac --release 16`. All four source-analysis tests and 17 inspection tests passed, as did workflow syntax, Compose configuration and `git diff --check`. The updated real Forge test is pending a hosted run.
- Source uploads through the dashboard, instance calls, argument type matching, patch generation, and builds of uploaded mods remain pending.

## 2026-12-09 · Instance method and field checks added

- The user confirmed both hosted jobs passed for the static-member changes, including the real Forge 1.17.1 probe.
- The analyzer now also checks calls and fields accessed through explicitly typed parameters, casts, and direct constructions. It considers inherited entries, variable-length arguments and methods inherited from Java's `Object`. It skips unresolved parent types and receivers that require more type inference.
- The Java 16 fixture generates the new index format using its own `Object` class. Older indexes can still be read at their original coverage level. Added a real Forge probe containing an inherited instance method and an intentionally absent instance method.
- The analyzer compiled locally with `javac --release 16`. All five source-analysis tests and 17 inspection tests passed. Workflow syntax and `git diff --check` passed. The updated hosted Forge probe remains to be run. Private source uploads and patch generation remain pending.

## 2026-12-09 · Source ZIP support

- The user reported that both hosted checks passed for instance method and field analysis.
- The standalone analyzer now accepts a source ZIP or a directory. It reads Java entries in place, keeps their relative paths in the report, and skips build files and nested archives. It rejects unsafe or duplicate paths and bounds archive size, source expansion, and entry count.
- The real Forge job’s source probe now uses a ZIP. The new ZIP path passed the local analyzer tests, including directory/ZIP report equivalence, traversal and duplicate path rejection, compression limits, byte limits, and entry limits. All eight source-analysis tests and 17 JAR inspection tests passed. Workflow syntax, Python compilation, Compose configuration, and `git diff --check` passed.
- Private website source uploads are still pending. Hosted verification for this slice can be batched with the next substantial source upload change.

## 2026-12-09 · Private source upload workflow

- The dashboard and existing private queue can now handle a source ZIP when `SOURCE_ANALYSIS_ENABLED=true`. Source ZIPs get a separate file-and-line report. They keep the same owner, expiry and deletion rules as JAR jobs and are excluded from Modrinth lookups.
- The dedicated launcher starts a fixed networkless source parser image with a trusted Forge 1.17.1 index. The container receives ZIP bytes on stdin and uses only a size-limited temporary filesystem. Source analysis remains off by default until the parser image is built. Setup is documented in `services/source-analysis/README.md`.
- The optional Forge job now includes a live source upload and cross-account access test. The report contract and frontend types were updated, with hosted regeneration and parity checks pending. All nine local source tests and 18 inspection and launcher tests passed. Python compilation, limited frontend TypeScript checking, Compose configuration and workflow syntax checks passed. The session cannot access the Docker daemon, so the full source upload has not run here.

## 2026-12-09 · Local variables and inherited API checks

- The user confirmed both hosted checks passed for the private source upload milestone, including the real Forge upload and report access test.
- The source analyzer now follows typed local variables, loop declarations, and simple `var` assignments from constructors, casts, or known variables. It respects block scope and declaration order. It skips unresolved return types and scopes where a receiver's binding is uncertain.
- The target index now reads inherited class and interface members from available libraries on the trusted development classpath and Java toolchain. It retains the classpath order and only reports missing members for Minecraft or Forge source references.
- The analyzer compiled locally with `javac --release 16`. All 10 source analysis tests and 18 inspection tests passed. Workflow syntax and Git whitespace checks passed. Updated hosted verification can be batched with the next major change.

## 2026-12-09 · Source dependency and licence evidence

- Source analysis now includes required and optional dependency declarations, version text, and declared licences from Forge and NeoForge manifest files. It also lists licence file paths without reading their contents. The dashboard shows these details above the code findings.
- The isolated analyzer reads at most 16 bounded manifests and caps the metadata findings. Invalid metadata is reported separately so readable Java source can still be analyzed. The report does not infer licence permissions or claim that dependencies are compatible.
- Compiled with `javac --release 16` and the pinned local dependencies. All 11 source tests and 18 inspection tests passed. The manifest regression test passed again after the final change to ignore licence file bodies. The limited frontend TypeScript and Git whitespace checks passed.
- Remaining work toward a playable port includes checking dependency compatibility, reviewed source changes, building an uploaded project in isolation, and actual in-game testing.

## 2026-12-09 · Backport checklist, reviewed revisions, and Java compilation

- Source reports now detect Forge, NeoForge, Fabric and Quilt manifests, distinguish multi-loader projects, flag supported Forge ranges that exclude the target, and list required dependencies that still need a target release. A source ZIP can run a Modrinth release check only with a user-supplied public project identifier. Source contents and file hashes stay private.
- The dashboard exports a checklist and compares two private source reports by path and finding. The comparison accounts for moved lines, duplicate findings and limited report coverage. The local patch preview creates a standard Git diff from an original and revised ZIP, with bounds and without applying edits.
- Added an opt-in Java 16 compile check against the trusted Forge 37.1.1 development classpath. A separate disposable compiler disables annotation processors and uploaded build scripts, discards generated classes, and stores file-and-line diagnostics. A passing compile check is separate from an installable mod build. The app skips unsupported or mixed loader projects and the compiler skips archives with several main source sets.
- Four source formats and mixed-loader fixtures were exercised. All 14 Java source tests, 24 Python unit tests, and 3 browser-logic unit tests passed locally. Tests cover compiler success and errors, disabled annotation processing, patch applicability with `git apply --check`, and comparison uncertainty. Verified limited frontend TypeScript, Python compilation, workflow shell and YAML, and Compose configuration. Added real-service and browser coverage to the optional Forge workflow. Local Docker access is denied, so the full hosted workflow and regenerated contract parity await the next batched run.
- Assisted code edits, dependency installation under policy, automatic patch approval tracking, installable ForgeGradle builds from uploaded sources, and isolated gameplay tests remain pending.

## 2026-12-09 · Reviewed Forge candidate builds

- Added an opt-in build request for a reviewed source ZIP. The owner confirms permission, required licence notices, and the official-release check. When a Modrinth project is supplied, the worker checks it before starting the build and reports a blocker if it finds a target release or the lookup fails.
- The trusted Forge fixture exports its Java 16 compile classpath, runtime mappings and ForgeGradle remapper. The disposable build image stages a single Java module, compiles with annotation processing disabled, packages the Forge metadata and resources, and remaps the JAR. It ignores uploaded build scripts. Unsupported project layouts, metadata and required dependencies get a reason in the report.
- Wired the private download path behind `SOURCE_BUILD_ENABLED`, which defaults to off. A passing build records the candidate size and SHA-256. Download access is tied to the source upload's owner and expiry. Game testing remains a separate status.
- Local checks so far passed for 28 Python unit tests, 14 source analyzer tests, four website logic tests, TypeScript, a Next.js production build using Webpack, Compose configuration and workflow syntax. Seven ordinary Compose integration tests, three mock Modrinth tests, and the standard desktop and mobile browser workflows passed using the local stack. The optional source and candidate tests were skipped in that run. The OpenAPI snapshot and website types were regenerated with the installed backend and website dependencies.
- The Temurin 16.0.2+7, Gradle 7.2 and Forge 37.1.1 MDK archives matched the pinned checksums. The trusted Gradle fixture passed its build, remap and toolchain export using those inputs.
- The network-isolated builder passed its standalone fixture test. Its output contained the remapped Minecraft method, Java 16 bytecode, Forge metadata, a resource and the licence. Uploaded scripts designed to fail were ignored. A Java error and a missing licence declaration each returned a blocker without a JAR. No game test has been run.
- The live API checks passed with the real Forge source parser and candidate builder. They confirmed that an official target release or unavailable lookup stops the build, only the owner can download the candidate, the download matches the recorded SHA-256, and deleting the upload removes the stored JAR. The candidate download passed in desktop and mobile Chromium with the build marked passed and the game test marked not run.
- The optional GitHub Forge job now runs the candidate fixture and private download checks. Its updated hosted run, deployment isolation checks and an actual Minecraft game test remain pending. The feature stays off by default.

## 2026-12-09 · Candidate client smoke test and pack metadata

- The user opened a new world with the original Candidate Probe JAR on Minecraft 1.17.1, Forge 37.1.1 and Microsoft Java 16.0.1 in an existing OptiFine profile with other mods and resource packs. The local log confirms Forge discovered the JAR and the integrated server started. The client smoke test passed with warnings. A clean Forge profile and multiplayer were not tested.
- The original candidate triggered a missing root `pack.mcmeta` warning. The builder now adds default Minecraft 1.17.1 pack metadata when a source ZIP omits it and preserves supplied metadata. The log also shows separate update-check and resource errors from the existing profile.
- All 28 Python unit tests, Python compilation, and Git whitespace checks passed. Rebuilt the candidate image and verified both metadata cases with the real offline Forge builder. The rebuilt fixture has not been started in Minecraft yet.
- The user confirmed Minecraft launched with the rebuilt fixture after the pack metadata fix. The original fixture also passed the new-world smoke test. The rebuilt fixture's world loading and a clean-profile run remain unverified.

## 2026-12-09 · Owner-reported candidate game tests

- The rebuilt fixture passed the client world-start smoke test in the user's existing Forge 37.1.1 profile. The local log confirms Forge discovered the rebuilt JAR, the integrated Minecraft 1.17.1 server started, and spawn preparation completed. The log contains no missing `pack.mcmeta` warning for the rebuilt JAR.
- Added a private dashboard control for saving or correcting the owner's Minecraft test result. The API requires the SHA-256 of the candidate the owner tested. The report and checklist carry the separate game-test outcome and its recorded time. The fixture's smoke test does not set results for other candidates.
- Passed 28 Python unit tests, five checklist and comparison tests, TypeScript, the production website build with Webpack, live contract parity and two Forge API integration tests. The latter covered owner access, origin checks, stale hashes, saving, correcting and clearing a result, and deletion. Desktop and mobile Chromium both downloaded a candidate, saved a result, and showed it after a reload. Automated isolated game tests remain open.

## 2026-12-09 · Required Forge mod release checks

- New private source reports list the required Forge mod IDs and version ranges read from the ZIP. An owner can choose a public Modrinth project for a required mod and compare its Forge 1.17.1 listing versions against all recorded numeric Maven ranges. Results show matches, exclusions and versions that need manual review. The selected listing and its version text are evidence for reviewing the JAR. Installing dependencies in the builder remains open.
- Reanalyze source ZIPs from older reports to populate the new dependency list. Only the public project identifier and the fixed target filters are sent to Modrinth.
- Passed 28 Python unit tests, TypeScript, the Webpack production build, Compose validation, workflow syntax and live contract parity. Both real Forge API integration tests and all three mock Modrinth tests passed. Desktop and mobile Chromium verified dependency release checks alongside candidate downloads and recorded game-test results. The preceding push at `74e3e1c` passed the normal hosted verification workflow.

## 2026-12-09 · Book of Dragons feasibility check

- Modrinth's Forge 1.17.1 version query returned zero releases for [Book of Dragons](https://modrinth.com/mod/book-of-dragons) and [FAUNA Engine](https://modrinth.com/mod/fauna-engine). Both authors' CurseForge listings show Minecraft 1.20.1 and 1.21.1 as the published versions.
- Inspected the user's Book of Dragons 1.4.2 JAR as archive data. It declares Minecraft `[1.20.1,1.21)`, Forge `[47.4.0,)` and required FAUNA Engine `[1.3,)`. The inspector found 327 class files above Java 16's limit. The official [1.4.2 release](https://modrinth.com/mod/book-of-dragons/version/1.4.2-1.20.1) is for Forge 1.20.1, and Modrinth lists FAUNA Engine as required.
- Both public listings use All Rights Reserved and provide no source repository URL on Modrinth. A backport needs authorized source for Book of Dragons and an authorized FAUNA Engine port or replacement. No build or game test was performed for either mod.

## 2026-12-09 · Authorized JAR source recovery and first FAUNA port changes

- The user confirmed author approval to backport both Book of Dragons and FAUNA Engine. Added a local, opt-in recovery command using checksum-pinned Vineflower in a disposable network-isolated Docker container. It produces a private source review ZIP and preserves Forge metadata and available licence notices. The private work area is excluded from Git and Docker build contexts.
- Recovered Book of Dragons 1.4.2 from the user's JAR and FAUNA Engine 1.3 from the checksum-verified official Forge release. Built private worktrees with Java, assets and data. Resolved compiled Minecraft member names using verified Minecraft 1.20.1 and Forge mapping inputs. No recovered source, assets, JARs or mappings were added to Git.
- All 235 named Book of Dragons files parsed in the Forge 1.17.1 analysis, which returned 745 findings. Book of Dragons references FAUNA Engine from 158 Java files. FAUNA declares no required external mods besides Minecraft and Forge. Both have access transformers. FAUNA also has mixins and a refmap that need review for 1.17.1.
- Repaired one recovered FAUNA syntax error against the original bytecode. All 1,108 FAUNA files then parsed and the target analyzer returned 389 findings. The initial Java 16 compile check stopped on sealed interface declarations. The private FAUNA worktree now uses ordinary interfaces for those five declarations.
- All 30 Python unit tests, Python compilation, Compose configuration, workflow shell syntax and Git whitespace checks passed. Offline recovery of the trusted fixture preserved Java, Forge metadata and its licence notice. The command rejected an invocation without authorization. The optional hosted Forge job now exercises fixture recovery.
- The second offline FAUNA compile check moved past the sealed interfaces and stopped on missing target APIs and classes, including JOML. The compiler reported 100 errors at its configured cap. A loadable candidate and game test for either mod remain pending.

## 2026-12-09 · Dashboard source recovery and FAUNA compatibility work

- The dashboard can inspect an approved JAR, check for an official target release, and produce a private source review ZIP. Recovery recognizes Forge, NeoForge, Fabric, Quilt and legacy Forge manifests. An available target release or a failed requested lookup stops recovery. A dedicated offline launcher socket keeps ordinary inspection separate from decompilation.
- The API tested approval, official release gating, owner-only access, download integrity and deletion of the recovered ZIP. Desktop and mobile Chromium both recovered the trusted fixture through the dashboard and downloaded it. The code recovered from an upload still needs API porting and review before it can become a candidate build. The new dashboard option is off by default.
- Added a local isolated compile command for explicitly pinned libraries. Verified JOML against Minecraft 1.20.1's published library checksum and used it with pinned JetBrains annotations to diagnose FAUNA. The private worktrees include Forge 1.17.1 common-event and command callback adjustments, a Java 16 substitute for `HexFormat`, and the shift to `java.util.Random` in 33 FAUNA files and four Book of Dragons files.
- The isolated Forge 37.1.1 compile no longer shows missing JOML, annotation, command-context or `RandomSource` symbols in its reported diagnostics. It still reaches the 100-error cap with newer registry, rendering and other Minecraft APIs. The Java 16 smoke check confirmed the adapted FAUNA breath RNG preserves the original seeded sequence. No playable build was produced for either mod.
- Passed 33 Python unit tests, TypeScript, the Webpack production build, live API contract parity, three live API integration tests, both recovery browser flows, Compose validation, workflow shell syntax and Git whitespace checks. Recovered code, resources and private reports remain excluded from Git.

## 2026-12-09 · Analyze recovered source from the dashboard

- **Analyze recovered source** starts a private source report directly from an approved JAR’s recovery report. ModBackport verifies the ZIP against the stored SHA-256 and carries forward the selected public Modrinth project. The new inspection can be deleted separately and starts with build and game test both marked **not run**.
- The private FAUNA Engine and Book of Dragons worktrees now use the 1.17.1 registry fields and resource ID constructors wherever the pinned toolchain has equivalent APIs. Both mod entry points use the older Forge loader and missing-ID event signatures. A Java 16 check of those signatures passed against Forge 37.1.1. Migrated direct rendering rotations and kept the camera mixin for a separate review against the target renderer.
- The full isolated FAUNA Engine compile still reached the 100-error cap across 1,108 Java files. The new report shows fewer missing registry imports. Remaining blockers include tags, registry holders, damage sources, vibrations and rendering. Neither mod has a candidate JAR or a game-test result.
- Passed 33 Python unit tests, TypeScript, the Webpack production build, live OpenAPI contract parity, Compose validation and Git whitespace checks. Four live API tests covered recovery and private source intake, analysis, compile checks and a small Forge candidate build and download. Desktop and mobile Chromium both recovered, downloaded and analyzed the fixture ZIP. The local non-root compiler also read its pinned libraries successfully when launched with a restrictive host file mask.

## 2026-12-09 · Local candidate builds and Forge 37 registry and tag APIs

- Added a local command that builds a private candidate from a reviewed source ZIP with the same pinned builder as the dashboard. It checks the review flag, uses the disposable offline container, saves the JAR with owner-only access and prints its SHA-256. The command leaves the game test pending. See [the local build instructions](services/source-analysis/README.md#build-a-reviewed-forge-candidate-locally).
- Updated the private FAUNA Engine registry adapter for the Forge 37 deferred registry API and migrated item, block and entity tag lookups to the 1.17.1 tag collections. Book of Dragons now uses those lookups for food, paint and book entries. A Java 16 compile of the registry adapter and lookup helpers passed against Forge 37.1.1.
- The isolated compile of all 1,108 FAUNA files still reaches the 100-error cap. Fewer diagnostics mention `TagKey` and registry holders. Biome and damage rules, rendering and the vibration listener still need porting. The Forge registry adapter now covers Forge-managed entries. Custom vanilla game events and Book of Dragons' creative tabs and structure processors still need their own registration paths. Both private mods still need a candidate and a game test.
- Passed 33 Python unit tests, Python compilation, Compose validation, live API contract parity and the live candidate build and download test. The offline fixture built through both local and dashboard launch paths. Its remapped Java 16 class, Forge manifest, resources and licence were verified. The local command required review and refused to overwrite an existing candidate.

## 2026-12-09 · Damage and resource-pack compatibility

- The dashboard and local candidate builder now list missing required Forge mods together. The report names up to eight unique mod IDs and counts any additional ones. Optional mods stay out of the blocker. The live API test verified that a ZIP declaring two required libraries shows both IDs and produces no candidate. The supported test mod still built and downloaded successfully. All 34 Python unit tests and Compose validation passed.
- Ported the damage calls in the private FAUNA Engine and Book of Dragons worktrees. A Java 16 probe verified FAUNA's bundled damage categories, part resistance and immunity. The 1.17.1 compatibility layer models the bundled damage categories in code. Custom damage-type tags from modern data packs still need a separate port.
- Adapted the genetics resource-pack loader to the Forge 37.1.1 API. A second Java 16 probe opened a directory pack, a ZIP pack and the built-in genetics pack.
- The isolated compile of 1,109 FAUNA files still reached 100 errors. The reported diagnostics no longer include the newer damage types, explosion enum or resource-pack supplier types. Biome and registry holders, vibrations and client rendering remain blockers. Neither mod has a candidate JAR or a game-test result.

## 2026-12-09 · Modpack release finder

- Added **Check a Modrinth modpack** to the dashboard. It reads the index of an `.mrpack` in the browser and checks up to 384 indexed mod JARs. Results identify listed Forge 1.17.1 versions, recognized mods with no listed target version, unidentified hashes, and entries requiring separate review. Only file hashes are sent for release lookup.
- Modrinth bulk lookups use batches of up to 64 hashes. The API checks authentication, request origin and size. Desktop and mobile Chromium verified the end-to-end flow against a deterministic Modrinth service. The live Modrinth bulk endpoint returned a Forge 1.17.1 version for a public JEI file.
- Passed 34 worker unit tests, four Modrinth tests, the live API authorization and limits test, TypeScript, and the Webpack production build. CurseForge pack import, dependency solving, target pack export and runtime verification remain open.

## 2026-12-09 · Build from a reviewed source report

- A supported Forge JAR can now go from one upload through authorized recovery, source analysis, review and candidate download. The source report offers the exact ZIP for review and a **Build reviewed ZIP** action. The build request checks the owner, request origin, review confirmation and ZIP digest before queuing a separate build. The original ZIP stays available for review, and each inspection has its own expiry.
- The live API test recovered a trusted Forge JAR, analyzed its source and produced a private candidate without a second upload. It rejected a different account, an invalid origin, an unconfirmed review and a stale source digest. Build passed and game test remained **not run**. The separate candidate build and download regression test also passed.
- Desktop and mobile Chromium passed the recovery, analysis, review and JAR download flow from one upload. The 34 worker unit tests, TypeScript, the Webpack production build, API contract export and trusted fixture recovery passed.
- This path builds the reviewed source as supplied by recovery or source upload. Code that uses newer Minecraft or Forge APIs still needs a port. Automatic source adaptation, including the changes needed for Nemo’s Inventory Sorting, remains open.

## 2026-12-09 · First automatic source adaptation

- The local source analyzer can now write a review ZIP that replaces supported literal calls to newer Minecraft `ResourceLocation` factories with the 1.17.1 constructors. It reports the changed files and lines, keeps the original ZIP intact and preserves the licence notices and resources. Applying the rule to a private copy of the earlier FAUNA Engine source proposed eight edits in eight files.
- The trusted test fixture contains a newer Minecraft API reference and no bundled API stubs. After recovery the Forge 37.1.1 Java 16 build failed on the original source. After adaptation the same offline builder produced a candidate JAR. The test checked its Java 16 class, Forge manifest and licence notice. Game test remains **not run**.
- Passed all 16 source-tool tests, 34 worker unit tests and the offline recovery-to-build fixture. The optional Forge workflow now includes this fixture. Dashboard adaptation, additional API rules and the changes needed by Nemo’s Inventory Sorting remain open.

## 2026-12-09 · Dashboard source adaptation

- A completed source report can now request the supported automatic changes. The dashboard shows changed files and lines from the isolated parser, lets the owner download the adapted source ZIP, and builds that exact reviewed ZIP without a second upload. The original source stays private and available for review.
- The live API test loaded the newer-call fixture from one JAR upload, applied the supported rewrite and built a Java 16 candidate. The API rejected a different owner, a missing review confirmation, a stale original digest and an attempt to build the adapted inspection with the original ZIP digest. The original remained available after deleting the adapted inspection.
- The builder recorded **passed** and game test stayed **not run**. The current rule set covers selected Minecraft resource ID calls. Automatic adaptation for the remaining APIs in Nemo’s Inventory Sorting is still open.
- Desktop and mobile Chromium passed the one-upload adaptation and build flow. The 16 source-tool tests, 34 worker unit tests, API recovery regression, TypeScript and the production frontend build passed. The updated local dashboard returned HTTP 200 and its running API matched the checked-in contract.

## 2026-12-09 · JAR-only dashboard entry point

- **Start backport** requests private source recovery from one mod JAR. Modrinth identification is optional. The recovery and automatic adaptation actions use the owner's standing authorization, and the candidate build still asks the owner to review the exact source and check the publisher's releases and licence notices.
- The local dashboard and API were rebuilt from the production Dockerfiles. Four desktop and mobile Chromium tests passed using trusted JAR fixtures with no Modrinth project and no source ZIP upload. Candidate builds passed. Minecraft gameplay was not tested.

## 2026-12-09 · Preserve game resources from the uploaded JAR

- Source recovery carries `assets/` and `data/` into the recovered ZIP, excluding nested ZIPs, JARs and classes. The builder packages these resources with the adapted Java. Files retain their original bytes and still need review for 1.17.1 format compatibility.
- All 34 worker unit tests passed. The offline adaptation fixture kept its original translation and item-tag files in the rebuilt candidate. The private API test verified an asset in both the recovered ZIP and the downloaded candidate. Gameplay was not tested.

## 2026-12-09 · Retarget Forge metadata from a single JAR

- Source adaptation proposes line-by-line edits for literal numeric JavaFML, Minecraft and Forge requirements that specify a newer version. The reviewed copy targets JavaFML 37, Minecraft 1.17.1 and Forge 37.1.1. Compatible requirements, ambiguous ranges and third-party dependency requirements stay as written.
- The offline fixture started as a Minecraft 1.20.1 / Forge 47 JAR. The build stopped on the original manifest and passed after the manifest and Java adaptation, with original resources retained. All 17 source-tool tests and 34 worker unit tests passed. Gameplay was not tested.
- Desktop and mobile Chromium passed the JAR-only dashboard flow with all four edits visible before the candidate build. The updated local production build and generated API contract checks passed.

## 2026-12-09 · Nemo’s Inventory Sorting JAR check

- The local JAR matched the owner's dashboard fingerprint. Recovery succeeded and the adaptation rewrote the three target declarations. An isolated Java 16 compile check of 56 recovered files reached its 100-error cap. Missing target APIs include `GuiGraphics`, `Tooltip`, `RegisterKeyMappingsEvent` and `PathPackResources`.
- Nemo declares three client Mixins and bundles MixinExtras through Forge Jar-in-Jar. Recovery now preserves its Mixin configuration, refmap, registration manifest and Jar-in-Jar metadata as private review evidence. The rebuilt candidate container reported both unsupported build requirements and returned no JAR. The live dashboard now flags manifest-declared Mixins in recovered reports.
- All 36 worker unit tests and the production dashboard build passed.

## Private Nemo backport candidate

- Recovered the source from the owner's single JAR and ported the inventory UI to Forge 37.1.1 client events. The private build uses the recovered sorting logic and game assets. The dashboard's automatic adaptation rules do not carry out this custom port.
- The first build loaded in Minecraft 1.17.1 and reached a disposable world. Opening the inventory exposed a Gson 2.8.0 error when reading Java records. The game session was stopped at the owner's request. The revised Java 16 JAR built successfully, and an offline probe verified that Gson 2.8.0 reads both component and locked-slot settings. Testing the revised JAR in Minecraft is reserved for the owner.

## 2026-12-10 · One-click JAR backports

- The owner confirmed the revised Nemo candidate worked in Minecraft. The live dashboard now offers it on the original Nemo report and on the owner's repeat upload of the same original JAR. The repeat job completed and its candidate SHA-256 matched the owner-tested artifact. This reuse is scoped to the account and active private reports.
- **Start backport** now runs recovery, supported rewrites and the candidate build in a single job. The report includes the source outputs and build result. The build remains limited to supported Forge Java archives and uses the existing sandbox. A blocked job shows its reason. A checked existing target release takes priority over building.
- The API regression passed for a single-JAR build, tested reuse, isolation across accounts and an existing target release. The manually reviewed source flow also passed.
- Both one-click browser cases passed on desktop and mobile Chromium. The local production dashboard returned HTTP 200. No game was started during this change.

## 2026-12-10 · Automatic Forge client API adaptations

- The automatic source stage recognizes selected Minecraft text factories, valid literal resource ID factories and simple Forge keybinding handlers. It rewrites them to the Forge 1.17.1 APIs before the build and lists each rule and source line on the upload report.
- JAR recovery now retains bundled resource-pack files and service registrations for interfaces supplied by the mod. The offline fixture uses a modern Forge keybinding listener and Minecraft text calls. Recovery and adaptation produced a Java 16 candidate from that fixture.
- The original Nemo JAR exercises the keybinding and text rules and retains its optional resource pack and service registrations. Nemo's full client-screen port still relies on the private candidate the owner tested. No Minecraft session ran during this work.
- All 18 source-tool tests and 36 worker unit tests passed. Desktop and mobile Chromium each uploaded the modern fixture once, displayed nine changes, and reached a downloadable candidate without another action to start the build.
