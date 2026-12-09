import { randomUUID } from "node:crypto";
import { existsSync } from "node:fs";
import { expect, test } from "@playwright/test";

const fixtures = process.env.SOURCE_TEST_FIXTURE;

test("review, download and compare private source reports with compiler results", async ({ page }) => {
  test.skip(!fixtures, "requires the optional trusted Forge source worker");
  test.setTimeout(180_000);
  await page.goto("/register");
  await page.getByLabel("Email address").fill(`${randomUUID()}@example.com`);
  await page.getByLabel("Password").fill("a long browser test passphrase");
  await page.getByRole("button", { name: "Create account" }).click();

  async function upload(name: string) {
    await page.getByLabel("Analyze Java source").check();
    await page.getByLabel("Java source ZIP").setInputFiles(`${fixtures}/${name}.zip`);
    await page.getByLabel("Also check Java compilation against Forge 1.17.1.").check();
    await page.getByRole("button", { name: "Analyze source", exact: true }).click();
    const report = page.getByRole("article")
      .filter({ has: page.getByRole("heading", { name: "Source analysis report" }) })
      .filter({ hasText: `${name}.zip` });
    await expect(report).toBeVisible({ timeout: 80_000 });
    await expect(report.getByRole("heading", { name: "Java compile check" })).toBeVisible();
  }

  await upload("before");
  await expect(page.getByText("Failed", { exact: true })).toBeVisible();
  await expect(page.getByText(/Method or argument count unavailable/)).toBeVisible();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Download checklist" }).click(),
  ]);
  expect(download.suggestedFilename()).toBe("modbackport-1.17.1-checklist.txt");

  await upload("after");
  await expect(page.getByText("Passed", { exact: true })).toBeVisible();
  await page.getByLabel("Earlier source report").selectOption({ index: 1 });
  await page.getByRole("button", { name: "Compare reports" }).click();
  await expect(page.getByText(/1 no longer reported/)).toBeVisible();
  await expect(page.getByText(/Java compile check: failed → passed/)).toBeVisible();
});

test("download a reviewed candidate and record a manual game test", async ({ page }) => {
  test.skip(!fixtures || process.env.SOURCE_BUILD_ENABLED !== "true", "requires the optional candidate builder");
  test.setTimeout(120_000);
  await page.goto("/register");
  await page.getByLabel("Email address").fill(`${randomUUID()}@example.com`);
  await page.getByLabel("Password").fill("a long browser test passphrase");
  await page.getByRole("button", { name: "Create account" }).click();

  await page.getByLabel("Analyze Java source").check();
  await page.getByLabel("Java source ZIP").setInputFiles(`${fixtures}/candidate.zip`);
  await page.getByLabel("Modrinth project").fill("other");
  await page.getByLabel(/I reviewed this ZIP/).check();
  await page.getByRole("button", { name: "Build candidate" }).click();

  await expect(page.getByText(/Build passed/)).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText("Game test not run", { exact: true })).toBeVisible();
  const downloadReady = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download candidate JAR" }).click();
  const download = await downloadReady;
  expect(download.suggestedFilename()).toBe("modbackport-forge-1.17.1-candidate.jar");
  expect(await download.failure()).toBeNull();

  await page.getByLabel("Your Minecraft test result").selectOption("passed");
  await page.getByRole("button", { name: "Save game test" }).click();
  await expect(page.getByText("Game test passed", { exact: true })).toBeVisible();
  await expect(page.getByText(/Reported by you on/)).toBeVisible();
  await page.reload();
  await expect(page.getByText("Game test passed", { exact: true })).toBeVisible();
  await expect(page.getByText(/Build passed/)).toBeVisible();
});

test("compare listed dependency releases with the source requirement", async ({ page }) => {
  test.skip(!fixtures, "requires the optional trusted Forge source worker");
  await page.goto("/register");
  await page.getByLabel("Email address").fill(`${randomUUID()}@example.com`);
  await page.getByLabel("Password").fill("a long browser test passphrase");
  await page.getByRole("button", { name: "Create account" }).click();

  await page.getByLabel("Analyze Java source").check();
  await page.getByLabel("Java source ZIP").setInputFiles(`${fixtures}/dependency.zip`);
  await page.getByRole("button", { name: "Analyze source", exact: true }).click();

  await expect(page.getByLabel("Required mod ID")).toHaveValue("librarymod", { timeout: 60_000 });
  await page.getByLabel("Dependency’s Modrinth project").fill("library-project");
  await page.getByRole("button", { name: "Check dependency releases" }).click();
  await expect(page.getByText("Listed version matches the declared ranges")).toHaveCount(2);
  await expect(page.getByText("Listed version is outside a declared range")).toBeVisible();
  await expect(page.getByText("Version range needs review")).toBeVisible();
  await expect(page.getByRole("link", { name: "2.5", exact: true })).toHaveCount(0);
});

test("recover, analyze, and build from one approved JAR upload", async ({ page }) => {
  test.skip(!fixtures || process.env.SOURCE_RECOVERY_ENABLED !== "true", "requires optional source recovery");
  await page.goto("/register");
  await page.getByLabel("Email address").fill(`${randomUUID()}@example.com`);
  await page.getByLabel("Password").fill("a long browser test passphrase");
  await page.getByRole("button", { name: "Create account" }).click();

  await page.getByLabel("Mod JAR").setInputFiles(`${fixtures}/recovery.jar`);
  await page.getByLabel("Modrinth project", { exact: false }).fill("other");
  await page.getByLabel(/I have permission to recover source/).check();
  await page.getByRole("button", { name: "Inspect and recover source" }).click();

  const link = page.getByRole("link", { name: "Download recovered source ZIP" });
  await expect(link).toBeVisible({ timeout: 65_000 });
  const downloadReady = page.waitForEvent("download");
  await link.click();
  const download = await downloadReady;
  expect(download.suggestedFilename()).toBe("modbackport-recovered-source.zip");
  expect(await download.failure()).toBeNull();
  await expect(page.getByText("Not run", { exact: true })).toHaveCount(2);
  await page.getByRole("button", { name: "Analyze recovered source" }).click();
  await expect(page.getByRole("heading", { name: "Source analysis report" })).toBeVisible({ timeout: 65_000 });
  await expect(page.getByRole("heading", { name: "recovery-recovered-source.zip" })).toBeVisible();
  await expect(page.getByText("not run", { exact: true })).toHaveCount(2);
  if (process.env.SOURCE_BUILD_ENABLED === "true") {
    await expect(page.getByRole("link", { name: "Download source ZIP for review" })).toBeVisible();
    const build = page.getByRole("button", { name: "Build reviewed ZIP" });
    await expect(build).toBeDisabled();
    await page.getByLabel(/I reviewed this ZIP, included required licence notices/).check();
    await build.click();
    const candidate = page.getByRole("link", { name: "Download candidate JAR" });
    await expect(candidate).toBeVisible({ timeout: 65_000 });
    const candidateDownload = page.waitForEvent("download");
    await candidate.click();
    const jar = await candidateDownload;
    expect(jar.suggestedFilename()).toBe("modbackport-forge-1.17.1-candidate.jar");
    expect(await jar.failure()).toBeNull();
    await expect(page.locator("p").filter({ hasText: /^Game test not run$/ })).toBeVisible();
  }
});

test("review automatic source changes and build from one JAR upload", async ({ page }) => {
  const fixture = `${fixtures}/adaptation.jar`;
  test.skip(!fixtures || !existsSync(fixture) || process.env.SOURCE_BUILD_ENABLED !== "true", "requires the Forge adaptation fixture");
  test.setTimeout(150_000);
  await page.goto("/register");
  await page.getByLabel("Email address").fill(`${randomUUID()}@example.com`);
  await page.getByLabel("Password").fill("a long browser test passphrase");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Mod JAR").setInputFiles(fixture);
  await page.getByLabel("Modrinth project", { exact: false }).fill("other");
  await page.getByLabel(/I have permission to recover source/).check();
  await page.getByRole("button", { name: "Inspect and recover source" }).click();
  const analyze = page.getByRole("button", { name: "Analyze recovered source" });
  await expect(analyze).toBeVisible({ timeout: 65_000 });
  await analyze.click();
  const adapt = page.getByRole("button", { name: "Apply supported source changes" });
  await expect(adapt).toBeDisabled({ timeout: 65_000 });
  await page.getByLabel(/I have permission to adapt this source/).check();
  await adapt.click();
  const adapted = page.getByRole("link", { name: "Download adapted source ZIP" });
  await expect(adapted).toBeVisible({ timeout: 65_000 });
  const nextDownload = page.waitForEvent("download");
  await adapted.click();
  expect((await nextDownload).suggestedFilename()).toBe("modbackport-adapted-source.zip");
  await expect(page.getByText("1 supported change", { exact: true })).toBeVisible();
  await page.getByLabel(/I reviewed this ZIP, included required licence notices/).check();
  await page.getByRole("button", { name: "Build reviewed ZIP" }).click();
  await expect(page.getByRole("link", { name: "Download candidate JAR" })).toBeVisible({ timeout: 65_000 });
  await expect(page.locator("p").filter({ hasText: /^Game test not run$/ })).toBeVisible();
});
