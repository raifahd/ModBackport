import os
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
from time import monotonic, sleep
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

from botocore.exceptions import ClientError
import httpx
from sqlalchemy import func, select, update

from candidate_fixture import MANIFEST as CANDIDATE_MANIFEST, RESOURCE, candidate_zip
from fixtures import FORGE, archive, header
from modbackport import storage
from modbackport.config import PUBLIC_ORIGIN, UPLOAD_LIMIT
from modbackport.db import Session, now
from modbackport.errors import ApiError
from modbackport.inspections import intake
from modbackport.models import Job, LoginSession, Outbox, Report, Upload
from processor.dispatcher import clean_expired, dispatch_pending, recover
from processor.tasks import app, claim, update_job
from verify_candidate import verify_candidate

URL = os.getenv("API_TEST_URL", "http://api:8000") + "/v1/"


class Workflow(unittest.TestCase):
    def client(self):
        client = httpx.Client(base_url=URL, headers={"Origin": PUBLIC_ORIGIN}, timeout=20)
        self.addCleanup(client.close)
        return client

    def register(self, client):
        credentials = {"email": f"{uuid4().hex}@example.com", "password": "correct long password"}
        response = client.post("auth/register", json=credentials)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertNotIn("password", response.json())
        return UUID(response.json()["id"]), credentials

    def submit(self, client, data=None, project="testmod"):
        result = client.post("inspections", data={"project": project}, files={"jar": ("fixture.jar", archive() if data is None else data)})
        self.assertEqual(result.status_code, 202, result.text)
        return result.json()

    def wait(self, client, job_id):
        deadline = monotonic() + 70
        while monotonic() < deadline:
            response = client.get(f"inspections/{job_id}")
            self.assertEqual(response.status_code, 200, response.text)
            job = response.json()
            if job["status"] in ("failed", "completed"):
                return job
            sleep(1)
        self.fail("Inspection did not reach a terminal state")

    def test_real_workflow_and_owner_authorization(self):
        owner, outsider = self.client(), self.client()
        _, credentials = self.register(owner)
        self.register(outsider)
        self.assertEqual(owner.post("auth/logout").status_code, 204)
        self.assertEqual(owner.get("account").status_code, 401)
        self.assertEqual(owner.post("auth/login", json=credentials).status_code, 200)
        created = self.submit(owner)
        job_id, upload_id = created["id"], created["upload_id"]
        for endpoint in (f"inspections/{job_id}", f"inspections/{job_id}/events", f"inspections/{job_id}/report"):
            self.assertEqual(outsider.get(endpoint).status_code, 404)
        self.assertEqual(outsider.delete(f"uploads/{upload_id}").status_code, 404)
        self.assertEqual(self.wait(owner, job_id)["status"], "completed")
        report = owner.get(f"inspections/{job_id}/report").json()
        self.assertEqual(report["metadata"]["loader"], "forge")
        self.assertEqual(report["verification"], {"build": "not_run", "game_test": "not_run"})
        self.assertEqual(report["official_release_lookup"]["match_method"], "user_selected")
        self.assertEqual(report["official_release_lookup"]["versions"][0]["channel"], "release")
        codes = [event["code"] for event in owner.get(f"inspections/{job_id}/events").json()]
        self.assertEqual(codes[0], "queued")
        self.assertEqual(codes[-1], "report_ready")
        app.send_task("modbackport.inspect", args=[job_id, 1], retry=False)
        app.send_task("modbackport.inspect", args=[job_id, 1], retry=False)
        sleep(2)
        duplicate_events = [event["code"] for event in owner.get(f"inspections/{job_id}/events").json()]
        self.assertEqual(duplicate_events, codes)
        self.assertEqual(owner.delete(f"uploads/{upload_id}").status_code, 202)
        self.assertEqual(owner.get(f"inspections/{job_id}/report").status_code, 404)

    def test_modpack_lookup_requires_an_account_and_same_origin(self):
        client = self.client()
        path = "modrinth/modpack-files"
        digest = "a" * 128
        self.assertEqual(client.post(path, json={"hashes": [digest]}).status_code, 401)
        self.register(client)
        self.assertEqual(client.post(path, json={"hashes": [digest]}, headers={"Origin": "https://other.example"}).status_code, 403)
        self.assertEqual(client.post(path, json={"hashes": ["bad"]}).status_code, 422)
        self.assertEqual(client.post(path, content=b" " * 11000).status_code, 413)
        checked = client.post(path, json={"hashes": [digest]})
        self.assertEqual(checked.status_code, 200, checked.text)
        self.assertEqual(checked.json()[digest]["status"], "found")

    def test_report_explains_newer_forge_target_blockers(self):
        client = self.client()
        self.register(client)
        metadata = (
            FORGE.replace(b"[1.17.1,1.18)", b"[1.20.1,1.21)")
            .replace(b"[37,)", b"[47.4.0,)")
            + b'\n[[dependencies.testmod]]\nmodId = "faunaengine"\nmandatory = true\nversionRange = "[1.3,)"\n'
        )
        data = archive({"META-INF/mods.toml": metadata, "Mod.class": header(61)})
        created = self.submit(client, data, project="")
        job_id = created["id"]
        self.assertEqual(self.wait(client, job_id)["status"], "completed")
        response = client.get(f"inspections/{job_id}/report")
        self.assertEqual(response.status_code, 200, response.text)
        report = response.json()
        findings = {finding["code"]: finding for finding in report["findings"]}
        expected = {"minecraft_target_excluded", "forge_target_excluded", "java_class_version"}
        self.assertEqual({code for code, finding in findings.items() if finding["severity"] == "error"}, expected)
        self.assertEqual(findings["required_mods"]["evidence"], ["faunaengine [1.3,)"])
        self.assertEqual(report["metadata"]["java_target_headers"], {
            "above_target_count": 1, "examples": [{"path": "Mod.class", "major": 61}],
        })
        self.assertEqual(report["official_release_lookup"]["reason"], "project_not_specified")

    @unittest.skipUnless(os.getenv("SOURCE_ANALYSIS_ENABLED", "").lower() == "true", "source parser is disabled")
    def test_private_source_zip_workflow(self):
        owner, outsider = self.client(), self.client()
        self.register(owner)
        self.register(outsider)
        line = b"class Probe { void check(MinecraftForge forge) { forge.modbackportMissingInstanceProbe(); } }"
        fixture = archive({
            "src/main/java/Probe.java": b"import net.minecraftforge.common.MinecraftForge;\n" + line,
            "src/main/resources/META-INF/mods.toml": b"""
modLoader = "javafml"
loaderVersion = "[47,)"
license = "MIT"
[[dependencies.probe]]
modId = "minecraft"
versionRange = "[1.20.1]"
mandatory = true
[[dependencies.probe]]
modId = "librarymod"
versionRange = "[2,)"
mandatory = true
[[dependencies.probe]]
modId = "librarymod"
versionRange = "(,4)"
mandatory = true
[[dependencies.probe]]
modId = "optionalmod"
versionRange = "[10,)"
mandatory = false
""",
        })
        response = owner.post("inspections", data={"project": "testmod"}, files={"jar": ("mod-source.zip", fixture, "application/zip")})
        self.assertEqual(response.status_code, 202, response.text)
        job_id = response.json()["id"]
        self.assertEqual(self.wait(owner, job_id)["status"], "completed")
        self.assertEqual(outsider.get(f"inspections/{job_id}/report").status_code, 404)
        report = owner.get(f"inspections/{job_id}/report").json()
        analysis = report["source_analysis"]
        self.assertEqual(analysis["parsedFiles"], 1)
        self.assertIn({
            "file": "src/main/java/Probe.java",
            "line": 2,
            "column": line.index(b"modbackportMissingInstanceProbe") + 1,
            "code": "target_instance_method_missing",
            "symbol": "net.minecraftforge.common.MinecraftForge.modbackportMissingInstanceProbe",
        }, analysis["findings"])
        blockers = [finding["symbol"] for finding in analysis["findings"] if finding["code"] == "source_target_excluded"]
        self.assertEqual(len(blockers), 2)
        self.assertTrue(any("Minecraft" in message for message in blockers))
        self.assertTrue(any("JavaFML" in message for message in blockers))
        self.assertTrue(any(finding["code"] == "source_dependency_needs_release" and "librarymod" in finding["symbol"]
                            for finding in analysis["findings"]))
        self.assertEqual(report["official_release_lookup"]["match_method"], "user_selected")
        self.assertEqual(report["official_release_lookup"]["status"], "found")
        self.assertEqual(report["verification"], {"build": "not_run", "game_test": "not_run"})

        self.assertEqual(report["forge_dependencies"], [{"mod_id": "librarymod", "ranges": ["[2,)", "(,4)"]}])
        endpoint = f"inspections/{job_id}/dependencies/librarymod"
        result = owner.get(endpoint, params={"project": "library-project"})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["release"]["status"], "found")
        self.assertEqual(result.json()["release"]["match_method"], "user_selected")
        self.assertEqual(result.json()["range_matches"], {
            "matching": "matches", "excluded": "excluded", "too-new": "excluded", "unknown": "unknown",
        })
        self.assertEqual(outsider.get(endpoint, params={"project": "library-project"}).status_code, 404)
        self.assertEqual(owner.get(endpoint.replace("librarymod", "optionalmod"), params={"project": "library-project"}).status_code, 404)
        empty = owner.get(endpoint, params={"project": "other"})
        self.assertEqual(empty.json()["release"]["status"], "not_found_on_modrinth")
        self.assertEqual(empty.json()["range_matches"], {})
        self.assertEqual(owner.get(endpoint, params={"project": "unavailable"}).status_code, 503)

    @unittest.skipUnless(os.getenv("SOURCE_COMPILE_ENABLED", "").lower() == "true", "source compiler is disabled")
    def test_private_source_java_compile_check(self):
        owner = self.client()
        self.register(owner)
        prefix = b"import net.minecraftforge.common.MinecraftForge; class Probe { void check(MinecraftForge forge) { "
        cases = ((b"forge.toString();", "passed"), (b"forge.modbackportMissingMember();", "failed"))
        for statement, expected in cases:
            with self.subTest(status=expected):
                fixture = archive({
                    "project/src/main/java/Probe.java": prefix + statement + b" } }",
                    "project/src/test/java/Ignored.java": b"this is not compilable",
                    "project/build.gradle": b"throw new RuntimeException('should never be invoked')",
                })
                response = owner.post("inspections", data={"compile_check": "true"}, files={
                    "jar": ("mod-source.zip", fixture, "application/zip"),
                })
                self.assertEqual(response.status_code, 202, response.text)
                job_id = response.json()["id"]
                self.assertEqual(self.wait(owner, job_id)["status"], "completed")
                report = owner.get(f"inspections/{job_id}/report").json()
                check = report["compile_check"]
                self.assertEqual(check["status"], expected, check)
                self.assertEqual(check["files"], 1)
                self.assertEqual(report["verification"], {"build": "not_run", "game_test": "not_run"})
                if expected == "failed":
                    self.assertEqual(check["diagnostics"][0]["file"], "project/src/main/java/Probe.java")
                    self.assertIn("modbackportMissingMember", check["diagnostics"][0]["message"])

    @unittest.skipUnless(os.getenv("SOURCE_BUILD_ENABLED", "").lower() == "true", "candidate builder is disabled")
    def test_private_candidate_build_and_download(self):
        owner, outsider, anonymous = self.client(), self.client(), self.client()
        self.register(owner)
        self.register(outsider)
        files = {"jar": ("reviewed.zip", candidate_zip(), "application/zip")}
        for project, expected in (("testmod", "found"), ("unavailable", "unavailable"), ("other", "not_found_on_modrinth")):
            with self.subTest(project=project):
                response = owner.post("inspections", data={"project": project, "build_reviewed": "true"}, files=files)
                self.assertEqual(response.status_code, 202, response.text)
                created = response.json()
                job_id = created["id"]
                endpoint = f"inspections/{job_id}/candidate"
                test_endpoint = f"inspections/{job_id}/game-test"
                update_test = {"candidate_sha256": "0" * 64, "status": "passed"}
                self.assertEqual(self.wait(owner, job_id)["status"], "completed")
                report = owner.get(f"inspections/{job_id}/report").json()
                self.assertEqual(report["official_release_lookup"]["status"], expected)
                self.assertEqual(report["verification"]["game_test"], "not_run")
                if project != "other":
                    self.assertEqual(report["verification"]["build"], "not_run")
                    self.assertTrue(report["build_detail"])
                    self.assertIsNone(report["candidate"])
                    self.assertEqual(owner.get(endpoint).status_code, 404)
                    self.assertEqual(owner.post(test_endpoint, json=update_test).status_code, 404)
                    continue
                self.assertEqual(report["verification"]["build"], "passed", report.get("build_detail"))
                self.assertEqual(outsider.get(endpoint).status_code, 404)
                self.assertEqual(anonymous.get(endpoint).status_code, 401)
                download = owner.get(endpoint)
                self.assertEqual(download.status_code, 200)
                self.assertEqual(download.headers["content-type"], "application/java-archive")
                self.assertIn("attachment", download.headers["content-disposition"])
                self.assertEqual(download.headers["cache-control"], "no-store")
                verify_candidate(download.content)
                self.assertEqual(report["candidate"]["sha256"], sha256(download.content).hexdigest())
                self.assertEqual(report["candidate"]["size"], len(download.content))
                self.assertEqual(owner.post(test_endpoint, json=update_test).status_code, 409)
                update_test["candidate_sha256"] = report["candidate"]["sha256"]
                self.assertEqual(outsider.post(test_endpoint, json=update_test).status_code, 404)
                self.assertEqual(anonymous.post(test_endpoint, json=update_test).status_code, 401)
                self.assertEqual(owner.post(test_endpoint, json=update_test, headers={"Origin": "https://other.example"}).status_code, 403)
                saved = owner.post(test_endpoint, json=update_test)
                self.assertEqual(saved.status_code, 200, saved.text)
                self.assertEqual(saved.json()["verification"], {"build": "passed", "game_test": "passed"})
                self.assertEqual(saved.json()["candidate"], report["candidate"])
                self.assertIsNotNone(saved.json()["game_test_recorded_at"])
                self.assertEqual(owner.get(f"inspections/{job_id}/report").json(), saved.json())
                self.assertEqual(owner.post(test_endpoint, json=update_test).json(), saved.json())
                update_test["status"] = "failed"
                self.assertEqual(owner.post(test_endpoint, json=update_test).json()["verification"]["game_test"], "failed")
                update_test["status"] = "not_run"
                cleared = owner.post(test_endpoint, json=update_test)
                self.assertEqual(cleared.json()["verification"]["game_test"], "not_run")
                self.assertIsNone(cleared.json()["game_test_recorded_at"])
                self.assertEqual(owner.delete(f"uploads/{created['upload_id']}").status_code, 202)
                self.assertEqual(owner.get(endpoint).status_code, 404)
                self.assertEqual(owner.post(test_endpoint, json=update_test).status_code, 404)
                key = storage.candidate_key(UUID(created["upload_id"]))
                deadline = monotonic() + 10
                while monotonic() < deadline:
                    clean_expired()
                    try:
                        storage.client().head_object(Bucket=storage.BUCKET, Key=key)
                    except ClientError as removed:
                        self.assertEqual(removed.response["ResponseMetadata"]["HTTPStatusCode"], 404)
                        break
                    sleep(0.2)
                else:
                    self.fail("Candidate remained in private storage after deletion")

        manifest = CANDIDATE_MANIFEST + b"""
[[dependencies.candidateprobe]]
modId = "library_beta"
mandatory = true
versionRange = "[1,)"
[[dependencies.candidateprobe]]
modId = "library_alpha"
mandatory = true
versionRange = "[2,)"
"""
        response = owner.post(
            "inspections", data={"project": "other", "build_reviewed": "true"},
            files={"jar": ("needs-dependencies.zip", candidate_zip(manifest=manifest), "application/zip")},
        )
        self.assertEqual(response.status_code, 202, response.text)
        job_id = response.json()["id"]
        self.assertEqual(self.wait(owner, job_id)["status"], "completed")
        report = owner.get(f"inspections/{job_id}/report").json()
        self.assertEqual(report["verification"], {"build": "not_run", "game_test": "not_run"})
        self.assertIn("(library_alpha, library_beta)", report["build_detail"])
        self.assertEqual(owner.get(f"inspections/{job_id}/candidate").status_code, 404)

    @unittest.skipUnless(Path("/tmp/adaptation-fixture.jar").is_file(), "requires the adaptation fixture")
    def test_automatic_jar_backport_and_private_tested_reuse(self):
        owner, outsider = self.client(), self.client()
        self.register(owner)
        self.register(outsider)
        fixture = Path("/tmp/adaptation-fixture.jar").read_bytes()

        def start(client, project=None):
            form = {"automatic_backport": "true"}
            if project:
                form["project"] = project
            upload = client.post("inspections", data=form, files={"jar": ("adaptation.jar", fixture)})
            self.assertEqual(upload.status_code, 202, upload.text)
            job = upload.json()["id"]
            self.assertEqual(self.wait(client, job)["status"], "completed")
            return f"inspections/{job}"

        original = start(owner)
        report = owner.get(f"{original}/report").json()
        self.assertEqual(report["verification"], {"build": "passed", "game_test": "not_run"}, report.get("build_detail"))
        self.assertEqual(len(report["adapted_source"]["changes"]), 9)
        self.assertEqual(owner.get(f"{original}/source/adapted").status_code, 200)
        self.assertEqual(outsider.get(f"{original}/source/adapted").status_code, 404)
        candidate = owner.get(f"{original}/candidate")
        self.assertEqual(candidate.status_code, 200)
        digest = sha256(candidate.content).hexdigest()
        self.assertEqual(report["candidate"]["sha256"], digest)
        self.assertEqual(outsider.get(f"{original}/candidate").status_code, 404)

        game_test = owner.post(f"{original}/game-test", json={"status": "passed", "candidate_sha256": digest})
        self.assertEqual(game_test.status_code, 200, game_test.text)
        repeated = start(owner)
        reused = owner.get(f"{repeated}/report").json()
        self.assertEqual(reused["verification"], {"build": "passed", "game_test": "passed"})
        self.assertEqual(owner.get(f"{repeated}/candidate").content, candidate.content)
        self.assertIsNone(reused["recovered_source"])
        self.assertEqual(outsider.get(f"{repeated}/candidate").status_code, 404)

        isolated = outsider.get(f"{start(outsider)}/report").json()
        self.assertEqual(isolated["verification"], {"build": "passed", "game_test": "not_run"})
        self.assertIsNotNone(isolated["recovered_source"])

        release = owner.get(f"{start(owner, 'testmod')}/report").json()
        self.assertEqual(release["official_release_lookup"]["status"], "found")
        self.assertIsNone(release["candidate"])

    @unittest.skipUnless(Path("/tmp/adaptation-fixture.jar").is_file(), "requires the adaptation fixture")
    def test_private_source_adaptation_from_one_jar(self):
        owner, outsider = self.client(), self.client()
        self.register(owner)
        self.register(outsider)
        fixture = Path("/tmp/adaptation-fixture.jar").read_bytes()
        created = owner.post("inspections", data={"recovery_approved": "true", "project": "other"},
                             files={"jar": ("adaptation.jar", fixture)})
        self.assertEqual(created.status_code, 202, created.text)
        first = created.json()["id"]
        self.assertEqual(self.wait(owner, first)["status"], "completed")
        analysis = owner.post(f"inspections/{first}/recovered-source/analysis")
        self.assertEqual(analysis.status_code, 202, analysis.text)
        original = analysis.json()["id"]
        self.assertEqual(self.wait(owner, original)["status"], "completed")
        report = owner.get(f"inspections/{original}/report").json()
        review = {"reviewed": True, "source_sha256": report["input_evidence"]["sha256"]}
        path = f"inspections/{original}/source/adapt"
        self.assertEqual(outsider.post(path, json=review).status_code, 404)
        self.assertEqual(owner.post(path, json={**review, "reviewed": False}).status_code, 422)
        self.assertEqual(owner.post(path, json={**review, "source_sha256": "0" * 64}).status_code, 409)
        changed = owner.post(path, json=review)
        self.assertEqual(changed.status_code, 202, changed.text)
        changed_id = changed.json()["id"]
        self.assertEqual(self.wait(owner, changed_id)["status"], "completed")
        result = owner.get(f"inspections/{changed_id}/report").json()
        adapted = result["adapted_source"]
        self.assertIsNotNone(adapted, result.get("adaptation_detail"))
        self.assertEqual([change["method"] for change in adapted["changes"]],
                         ["registerKeyMappings", "empty", "literal", "translatable", "tryBuild", "fromNamespaceAndPath",
                          "targetJavaFml", "targetMinecraft", "targetForge"])
        artifact = f"inspections/{changed_id}/source/adapted"
        self.assertEqual(outsider.get(artifact).status_code, 404)
        downloaded = owner.get(artifact)
        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(sha256(downloaded.content).hexdigest(), adapted["sha256"])
        build = f"inspections/{changed_id}/source/build"
        self.assertEqual(owner.post(build, json=review).status_code, 409)
        built = owner.post(build, json={**review, "source_sha256": adapted["sha256"]})
        self.assertEqual(built.status_code, 202, built.text)
        build_id = built.json()["id"]
        self.assertEqual(self.wait(owner, build_id)["status"], "completed")
        build_report = owner.get(f"inspections/{build_id}/report").json()
        self.assertEqual(build_report["verification"], {"build": "passed", "game_test": "not_run"}, build_report.get("build_detail"))
        self.assertEqual(owner.get(f"inspections/{build_id}/candidate").status_code, 200)
        self.assertEqual(owner.delete(f"uploads/{changed.json()['upload_id']}").status_code, 202)
        self.assertEqual(owner.get(artifact).status_code, 404)
        self.assertEqual(owner.get(f"inspections/{original}/source").status_code, 200)

    @unittest.skipUnless(os.getenv("SOURCE_RECOVERY_ENABLED", "").lower() == "true", "source recovery is disabled")
    def test_private_jar_source_recovery(self):
        owner, outsider = self.client(), self.client()
        self.register(owner)
        self.register(outsider)
        fixture = Path("/tmp/recovery-fixture.jar").read_bytes()
        for project in ("testmod", "other"):
            with self.subTest(project=project):
                created = owner.post("inspections", data={"recovery_approved": "true", "project": project},
                                     files={"jar": ("reviewed.jar", fixture)})
                self.assertEqual(created.status_code, 202, created.text)
                job = created.json()
                inspection = f"inspections/{job['id']}"
                self.assertEqual(self.wait(owner, job["id"])["status"], "completed")
                report = owner.get(f"{inspection}/report").json()
                endpoint = f"{inspection}/recovered-source"
                analysis_endpoint = f"{endpoint}/analysis"
                self.assertIsNotNone(report["recovery_detail"])
                self.assertEqual(report["verification"], {"build": "not_run", "game_test": "not_run"})
                self.assertEqual(outsider.get(endpoint).status_code, 404)
                self.assertEqual(outsider.post(analysis_endpoint).status_code, 404)
                result = owner.get(endpoint)
                if project == "testmod":
                    self.assertEqual(result.status_code, 404)
                    self.assertEqual(owner.post(analysis_endpoint).status_code, 404)
                    self.assertIsNone(report["recovered_source"])
                    self.assertNotIn("recovering_source", [event["code"] for event in owner.get(f"{inspection}/events").json()])
                    continue
                self.assertEqual(result.status_code, 200, result.text if result.status_code != 200 else "")
                self.assertEqual(result.headers["content-type"], "application/zip")
                self.assertEqual(result.headers["cache-control"], "no-store")
                self.assertEqual(report["recovered_source"], {
                    "sha256": sha256(result.content).hexdigest(), "size": len(result.content),
                })
                with ZipFile(BytesIO(result.content)) as recovered:
                    self.assertIn(b"class CandidateProbe", recovered.read("src/main/java/example/CandidateProbe.java"))
                    self.assertIn("src/main/resources/META-INF/mods.toml", recovered.namelist())
                    self.assertEqual(recovered.read("src/main/resources/assets/candidateprobe/test.txt"), RESOURCE)
                self.assertEqual(owner.post(analysis_endpoint, headers={"Origin": "https://other.example"}).status_code, 403)
                analysis = owner.post(analysis_endpoint)
                self.assertEqual(analysis.status_code, 202, analysis.text)
                source_job = analysis.json()
                self.assertNotEqual(source_job["upload_id"], job["upload_id"])
                source_inspection = f"inspections/{source_job['id']}"
                source_path = f"{source_inspection}/report"
                self.assertEqual(self.wait(owner, source_job["id"])["status"], "completed")
                self.assertEqual(outsider.get(source_path).status_code, 404)
                source = owner.get(source_path).json()
                self.assertIn("source_analysis", source)
                self.assertEqual(source["input_evidence"]["sha256"], report["recovered_source"]["sha256"])
                self.assertEqual(source["input_evidence"]["filename"], "reviewed-recovered-source.zip")
                self.assertEqual(source["official_release_lookup"]["status"], "not_found_on_modrinth")
                self.assertEqual(source["verification"], {"build": "not_run", "game_test": "not_run"})
                source_zip = owner.get(f"{source_inspection}/source")
                self.assertEqual(source_zip.status_code, 200)
                self.assertEqual(source_zip.content, result.content)
                self.assertEqual(outsider.get(f"{source_inspection}/source").status_code, 404)
                if os.getenv("SOURCE_BUILD_ENABLED", "").lower() == "true":
                    build_path = f"{source_inspection}/source/build"
                    reviewed = {"reviewed": True, "source_sha256": source["input_evidence"]["sha256"]}
                    self.assertEqual(outsider.post(build_path, json=reviewed).status_code, 404)
                    self.assertEqual(owner.post(build_path, json=reviewed, headers={"Origin": "https://other.example"}).status_code, 403)
                    self.assertEqual(owner.post(build_path, json={**reviewed, "reviewed": False}).status_code, 422)
                    self.assertEqual(owner.post(build_path, json={**reviewed, "source_sha256": "0" * 64}).status_code, 409)
                    queued = owner.post(build_path, json=reviewed)
                    self.assertEqual(queued.status_code, 202, queued.text)
                    build_job = queued.json()
                    build_id = build_job["id"]
                    self.assertNotEqual(build_job["upload_id"], source_job["upload_id"])
                    self.assertEqual(self.wait(owner, build_id)["status"], "completed")
                    build_report = owner.get(f"inspections/{build_id}/report").json()
                    self.assertEqual(build_report["verification"], {"build": "passed", "game_test": "not_run"}, build_report.get("build_detail"))
                    self.assertEqual(build_report["input_evidence"]["sha256"], reviewed["source_sha256"])
                    self.assertEqual(owner.get(source_path).json()["verification"], {"build": "not_run", "game_test": "not_run"})
                    candidate_path = f"inspections/{build_id}/candidate"
                    self.assertEqual(outsider.get(candidate_path).status_code, 404)
                    candidate = owner.get(candidate_path)
                    self.assertEqual(candidate.status_code, 200)
                    self.assertEqual(sha256(candidate.content).hexdigest(), build_report["candidate"]["sha256"])
                    with ZipFile(BytesIO(candidate.content)) as jar:
                        self.assertIn(b"candidateprobe", jar.read("example/CandidateProbe.class"))
                        self.assertEqual(jar.read("assets/candidateprobe/test.txt"), RESOURCE)
                    self.assertEqual(owner.delete(f"uploads/{build_job['upload_id']}").status_code, 202)
                self.assertEqual(owner.delete(f"uploads/{job['upload_id']}").status_code, 202)
                self.assertEqual(owner.get(endpoint).status_code, 404)
                self.assertEqual(owner.post(analysis_endpoint).status_code, 404)
                self.assertEqual(owner.get(source_path).status_code, 200)
                self.assertEqual(owner.delete(f"uploads/{source_job['upload_id']}").status_code, 202)
                self.assertEqual(owner.get(source_path).status_code, 404)
                key = storage.recovery_key(UUID(job["upload_id"]))
                deadline = monotonic() + 10
                while monotonic() < deadline:
                    clean_expired()
                    try:
                        storage.client().head_object(Bucket=storage.BUCKET, Key=key)
                    except ClientError as removed:
                        self.assertEqual(removed.response["ResponseMetadata"]["HTTPStatusCode"], 404)
                        break
                    sleep(0.2)
                else:
                    self.fail("Recovered source remained in private storage after deletion")

    def test_expired_session_bad_credentials_and_origin(self):
        owner = self.client()
        uid, credentials = self.register(owner)
        with Session.begin() as db:
            db.execute(update(LoginSession).where(LoginSession.user_id == uid).values(expires_at=now() - timedelta(seconds=5)))
        self.assertEqual(owner.get("account").status_code, 401)
        self.assertEqual(owner.post("auth/login", headers={"Origin": "https://other.example"}, json=credentials).status_code, 403)
        result = owner.post("auth/login", json={**credentials, "password": "a wrong long password"})
        self.assertEqual(result.status_code, 401)
        self.assertEqual(set(result.json()), {"code", "message", "request_id"})

    def test_size_invalid_signature_and_malformed_zip(self):
        client = self.client()
        self.register(client)
        self.assertEqual(client.post("inspections", files={"jar": ("large.jar", b"PK\x03\x04" + bytes(UPLOAD_LIMIT))}).status_code, 413)
        self.assertEqual(client.post("inspections", files={"jar": ("invalid.jar", b"plain text")}).status_code, 415)
        created = self.submit(client, archive()[:-20])
        failed = self.wait(client, created["id"])
        self.assertEqual((failed["status"], failed["error_code"]), ("failed", "invalid_archive"))

    def test_storage_and_database_failures_do_not_enqueue(self):
        client = self.client()
        owner, _ = self.register(client)
        with patch.object(storage, "BUCKET", "does-not-exist-inspection-test"):
            with self.assertRaises(ApiError) as caught:
                intake(owner, "sample.jar", BytesIO(archive()), None, False)
        self.assertEqual(caught.exception.code, "storage_unavailable")
        with patch("modbackport.inspections.event", side_effect=RuntimeError("test transaction failure")):
            with self.assertRaisesRegex(RuntimeError, "test transaction failure"):
                intake(owner, "sample.jar", BytesIO(archive()), None, False)
        with Session() as db:
            rows = db.scalars(select(Upload).where(Upload.owner_id == owner)).all()
            self.assertEqual([row.state for row in rows], ["staged", "staged"])
            self.assertEqual(db.scalar(select(func.count()).select_from(Job).where(Job.owner_id == owner)), 0)
            self.assertEqual(db.scalar(select(func.count()).select_from(Outbox).join(Job).where(Job.owner_id == owner)), 0)

    def test_duplicate_delivery_crash_and_fencing(self):
        client = self.client()
        owner, _ = self.register(client)
        upload_id = uuid4()
        with Session.begin() as db:
            db.add(Upload(id=upload_id, owner_id=owner, filename="leased.jar", object_key=str(upload_id), size=3, sha256="0" * 64, state="ready", expires_at=now() + timedelta(hours=1)))
            db.flush()
            job = Job(owner_id=owner, upload_id=upload_id)
            db.add(job)
            db.flush()
            job_id = job.id
        self.assertIsNotNone(claim(job_id, 1))
        self.assertIsNone(claim(job_id, 1))
        with Session.begin() as db:
            db.execute(update(Job).where(Job.id == job_id).values(lease_until=now() - timedelta(seconds=1)))
        self.assertFalse(update_job(job_id, 1, upload_id, invalid="stale_attempt"))
        recover()
        with Session.begin() as db:
            row = db.get(Job, job_id)
            self.assertEqual(row.status, "retrying")
            db.execute(update(Outbox).where(Outbox.job_id == job_id).values(next_attempt=now() + timedelta(hours=1)))
        self.assertIsNone(claim(job_id, 1))
        self.assertIsNotNone(claim(job_id, 2))
        self.assertFalse(update_job(job_id, 1, upload_id, invalid="stale_attempt"))
        self.assertTrue(update_job(job_id, 2, upload_id, invalid="test_terminal"))
        with Session() as db:
            self.assertEqual(db.get(Job, job_id).error_code, "test_terminal")
            self.assertIsNone(db.get(Report, job_id))

    def test_dispatch_retry_keeps_job_and_outbox_durable(self):
        client = self.client()
        owner, _ = self.register(client)
        upload_id = uuid4()
        with Session.begin() as db:
            db.add(Upload(id=upload_id, owner_id=owner, filename="queued.jar", object_key=str(upload_id), size=3, sha256="0" * 64, state="ready", expires_at=now() + timedelta(hours=1)))
            db.flush()
            job = Job(owner_id=owner, upload_id=upload_id)
            db.add(job)
            db.flush()
            job_id = job.id
            row = Outbox(job_id=job_id, next_attempt=now() - timedelta(hours=1))
            db.add(row)
            db.flush()
            outbox_id = row.id
            with patch.object(app, "send_task", side_effect=ConnectionError("simulated broker interruption")):
                dispatch_pending(db)
        with Session() as db:
            state = db.get(Outbox, outbox_id)
            self.assertEqual(state.attempts, 1)
            self.assertIsNone(state.sent_at)
            self.assertGreater(state.next_attempt, now() - timedelta(seconds=3))
            self.assertEqual(db.get(Job, job_id).status, "queued")
