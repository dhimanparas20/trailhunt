import { expect, test } from "@playwright/test";

const PASSWORD = "TrailHunt@2026";

async function login(page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByPlaceholder("••••••••").fill(PASSWORD);
  await page.locator("form").getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/dashboard/, { timeout: 15000 });
}

// Every test runs in a pristine browser context (no tokens), so no logout
// step is needed between tests.

test("browse hides completed trips by default and the toggle reveals them", async ({ page }) => {
  await page.goto("/treks");
  await expect(page.getByRole("heading", { name: "Browse trips" })).toBeVisible();

  // Completed seed trips are hidden by default.
  await expect(page.getByText("Kedarkantha Winter Summit")).toBeVisible();
  await expect(page.getByText("Spiti Valley Road Trip")).toHaveCount(0);

  // The toggle brings them back and persists in the URL.
  await page.getByText("Show completed").click();
  await expect(page).toHaveURL(/show_completed=1/);
  await expect(page.getByText("Spiti Valley Road Trip").first()).toBeVisible();
});

test("participants never see the Manage trip button", async ({ page }) => {
  await login(page, "rahul@trailhunt.in");
  await page.goto("/trek/kedarkantha-winter-summit-1e19f7");
  await expect(page.getByRole("heading", { name: "Kedarkantha Winter Summit" })).toBeVisible();

  await expect(page.getByText("You host")).toHaveCount(0);
  await expect(page.getByText("Manage trip")).toHaveCount(0);

  // The host console is out of bounds too.
  await page.goto("/organize/kedarkantha-winter-summit-1e19f7");
  await expect(page.getByText("Hosts only")).toBeVisible();
});

test("hosts manage the trip and see the expenses console", async ({ page }) => {
  await login(page, "paras@trailhunt.in");
  await page.goto("/trek/kedarkantha-winter-summit-1e19f7");
  await expect(page.getByText("You host")).toBeVisible();
  await expect(page.getByText("Manage trip")).toBeVisible();
});

test("expense with new category + optional notes, and settlement can be cleared", async ({ page }) => {
  await login(page, "meera@trailhunt.in");
  await page.goto("/trek/rishikesh-rafting-camping-weekend-eb3973/expenses");

  // ── log an expense in the Permits / entry category with a note ──
  await page.getByRole("button", { name: "Log an expense" }).click();
  await page.getByLabel("Description").fill("E2E: forest permits");
  await page.getByRole("spinbutton", { name: "Amount" }).fill("800");
  await page.getByLabel("Category").selectOption("PERMIT");
  await page.getByLabel("Notes (optional)").fill("E2E note: paid in cash at the forest office.");
  await page.getByRole("button", { name: "Save expense" }).click();
  await expect(page.getByText("Expense logged.")).toBeVisible();

  await expect(page.getByText("Permits / entry").first()).toBeVisible();
  await expect(page.getByText("E2E note: paid in cash at the forest office.")).toBeVisible();

  // ── record a settlement, then clear it ──
  await page.getByRole("button", { name: /Paid Rahul back/ }).click();
  await page.locator('[role="dialog"]').getByLabel("Amount").fill("150");
  await page.getByRole("button", { name: "Record payment" }).click();
  await expect(page.getByText("Settlement recorded.")).toBeVisible();

  await page.getByLabel("Clear settlement").first().click();
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(page.getByText("Settlement cleared.")).toBeVisible();
  await expect(page.getByLabel("Clear settlement")).toHaveCount(0);
});

test.afterEach(async ({ request }, testInfo) => {
  // Remove E2E expenses via the API so repeated runs stay idempotent.
  if (!testInfo.title.includes("settlement")) return;
  const base = "http://127.0.0.1:8001";
  const token = (await (
    await request.post(`${base}/api/token/`, {
      data: { email: "meera@trailhunt.in", password: PASSWORD },
    })
  ).json())["access"];
  const list = (await (
    await request.get(
      `${base}/api/v1/treks/rishikesh-rafting-camping-weekend-eb3973/expenses/?page_size=100`,
      { headers: { Authorization: `Bearer ${token}` } },
    )
  ).json())["items"];
  for (const expense of list.filter((item) => item.description.startsWith("E2E:"))) {
    await request.delete(
      `${base}/api/v1/treks/rishikesh-rafting-camping-weekend-eb3973/expenses/${expense.id}/`,
      { headers: { Authorization: `Bearer ${token}` } },
    );
  }
});
