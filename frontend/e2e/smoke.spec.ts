import { expect, test } from "@playwright/test";

const heading = (page: import("@playwright/test").Page, name: string) =>
  page.getByRole("heading", { level: 1, name, exact: true });

const navLink = (page: import("@playwright/test").Page, name: string) =>
  page.getByRole("link", { name, exact: true });

test("app shell renders and routes are reachable", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Boletas Honorarios").first()).toBeVisible();
  await expect(heading(page, "Dashboard")).toBeVisible();

  await navLink(page, "Período").click();
  await expect(heading(page, "Período")).toBeVisible();

  await navLink(page, "Boletas").click();
  await expect(heading(page, "Boletas")).toBeVisible();

  await navLink(page, "Runs").click();
  await expect(heading(page, "Runs")).toBeVisible();

  await navLink(page, "Ajustes").click();
  await expect(heading(page, "Ajustes")).toBeVisible();
});

test("keyboard shortcuts do not crash UI", async ({ page }) => {
  await page.goto("/boletas");
  await expect(heading(page, "Boletas")).toBeVisible();

  await page.keyboard.press("Control+b");
  await page.keyboard.press("/");
  await page.keyboard.type("test");
  await page.keyboard.press("Escape");

  await expect(heading(page, "Boletas")).toBeVisible();
});
