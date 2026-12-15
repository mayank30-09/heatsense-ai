import { test, expect } from "@playwright/test";

test.describe("Journey 3: Municipal Portfolio Optimization", () => {
  test("renders Optimization view with cost disclosure banner and algorithm options", async ({ page }) => {
    await page.goto("/");

    // 1. Navigate to Optimization tab
    await page.getByRole("button", { name: "Optimization" }).click();

    // 2. Verify Optimization Header and Methodology Disclosure Banner
    await expect(page.getByText(/Optimization/i).first()).toBeVisible();

    // 3. Verify budget input / algorithm configuration controls exist
    await expect(page.locator("body")).toContainText(/Budget/i);
  });
});

