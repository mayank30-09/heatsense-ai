import { test, expect } from "@playwright/test";

test.describe("Journey 1: Monitoring & 100m Grid Inspection", () => {
  test("loads executive dashboard and navigates to Heat Map view", async ({ page }) => {
    await page.goto("/");

    // 1. Verify Executive Hero Header
    await expect(page.getByRole("heading", { name: /Surat Municipal Corporation/i })).toBeVisible();

    // 2. Verify Primary KPIs on Dashboard
    await expect(page.getByText("Authoritative Grid Cells")).toBeVisible();
    await expect(page.getByText("Mean Heat Priority Score")).toBeVisible();
    await expect(page.getByText("Chronic Hotspots")).toBeVisible();

    // 3. Navigate to Heat Map via Primary Navigation or CTA
    const mapBtn = page.getByRole("button", { name: "Explore Interactive Heat Map" });
    if (await mapBtn.isVisible()) {
      await mapBtn.click();
    } else {
      await page.getByRole("button", { name: "Heat Map" }).click();
    }

    // 4. Verify Map View and Leaflet container are rendered
    await expect(page.locator(".leaflet-container")).toBeVisible({ timeout: 10000 });
  });
});

