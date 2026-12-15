import { test, expect } from "@playwright/test";

test.describe("Journey 5: Assurance & Scientific Trust Center", () => {
  test("renders Trust Center and navigates across validation tabs", async ({ page }) => {
    await page.goto("/");

    // 1. Navigate to Validation / Trust tab
    await page.getByRole("button", { name: "Validation / Trust" }).click();

    // 2. Verify Trust Center Hero Header
    await expect(page.getByText("Model Validation & Scientific Trust Center")).toBeVisible();
    await expect(page.getByText("MODEL ESTIMATE")).toBeVisible();

    // 3. Verify all 5 tab buttons are present
    const tab1 = page.getByRole("button", { name: /1\. Spatial Holdout/i });
    const tab2 = page.getByRole("button", { name: /2\. Seasonal Performance/i });
    const tab3 = page.getByRole("button", { name: /3\. Hotspot Stratification/i });
    const tab4 = page.getByRole("button", { name: /4\. Sensor Provenance/i });
    const tab5 = page.getByRole("button", { name: /5\. HPI Sensitivity/i });

    await expect(tab1).toBeVisible();
    await expect(tab2).toBeVisible();
    await expect(tab3).toBeVisible();
    await expect(tab4).toBeVisible();
    await expect(tab5).toBeVisible();

    // 4. Test tab switching to Tab 2
    await tab2.click();
    await expect(page.locator("body")).toContainText(/Seasonal/i);

    // 5. Switch back to Tab 1 and verify spatial generalization disclosures
    await tab1.click();
    await expect(page.locator("body")).toContainText(/Spatial block holdout/i);
    await expect(page.locator("body")).toContainText(/14.89%/);
  });
});

