import { test, expect } from "@playwright/test";

test.describe("Journey 2: Area Analysis & Recommendations", () => {
  test("navigates to Area Analysis view and renders drawing tools", async ({ page }) => {
    await page.goto("/");

    // 1. Navigate to Area Analysis tab
    await page.getByRole("button", { name: "Area Analysis" }).click();

    // 2. Verify Map container is visible in polygon delineation mode
    await expect(page.locator(".leaflet-container")).toBeVisible({ timeout: 10000 });

    // 3. Verify Layer Controls for Summer 2026 Authoritative Composite
    await expect(page.getByText(/Summer 2026/i).first()).toBeVisible();
  });
});

