import { test, expect } from "@playwright/test";

test.describe("Journey 4: Scenario Lab Simulation", () => {
  test("renders Scenario Lab view with diminishing returns controls", async ({ page }) => {
    await page.goto("/");

    // 1. Navigate to Scenario Lab tab
    await page.getByRole("button", { name: "Scenario Lab" }).click();

    // 2. Verify Scenario Lab Header
    await expect(page.getByText(/Scenario Lab/i).first()).toBeVisible();

    // 3. Verify diminishing returns curve or planner authentication section exists
    await expect(page.locator("body")).toContainText(/Diminishing Returns/i);
  });
});

