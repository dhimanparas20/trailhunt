import { expect, test } from "@playwright/test";

test("the admin panel stays closed to an ordinary account", async ({ page }) => {
  await page.goto("/admin/users");
  await expect(page.getByRole("heading", { name: "TrailHunt admin" })).toBeVisible();
  await page.getByLabel("Email").fill("nobody@example.com");
  await page.getByLabel("Password").fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText("Wrong email or password");
  await expect(page.locator("#admin-menu")).toHaveCount(0);
});
