import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";
import { strToU8, zipSync } from "fflate";

test("checks the listed mods in a local Modrinth pack", async ({ page }) => {
  await page.goto("/register");
  await page.getByLabel("Email address").fill(`${randomUUID()}@example.com`);
  await page.getByLabel("Password").fill("a long browser test passphrase");
  await page.getByRole("button", { name: "Create account" }).click();
  const files = ["available", "needs-port", "unknown"].map((name, index) => ({
    path: `mods/${name}.jar`, hashes: { sha512: "abc"[index].repeat(128) },
  }));
  const data = zipSync({
    "modrinth.index.json": strToU8(JSON.stringify({ formatVersion: 1, game: "minecraft", files })),
    "overrides/config/probe.txt": strToU8("untouched"),
  });
  await page.getByLabel("Modrinth modpack (.mrpack)").setInputFiles({
    name: "fixture.mrpack", mimeType: "application/zip", buffer: Buffer.from(data),
  });
  const request = page.waitForRequest("**/api/v1/modrinth/modpack-files");
  await page.getByRole("button", { name: "Check pack releases" }).click();
  expect((await request).postDataJSON()).toEqual({ hashes: files.map(({ hashes }) => hashes.sha512) });
  await expect(page.getByText("1 of 3 indexed mods have a listed Forge 1.17.1 version.")).toBeVisible();
  await expect(page.getByRole("link", { name: "1.0-release (release)" })).toBeVisible();
  await expect(page.getByText(/No Forge 1.17.1 version listed on Modrinth/)).toBeVisible();
  await expect(page.getByText(/Modrinth could not identify this file/)).toBeVisible();
  await expect(page.getByText(/Overrides and files outside/)).toBeVisible();
});
