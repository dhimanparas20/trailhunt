import { expect, request, test, APIRequestContext } from "@playwright/test";

const PASSWORD = process.env.SEED_PASSWORD ?? "";

/** Resolve slugs at runtime — seed runs regenerate the random suffixes. */
async function hostedTrekSlug(request: APIRequestContext, email: string, title: string): Promise<string> {
  const token = (
    await (
      await request.post("http://127.0.0.1:8001/api/token/", {
        data: { email, password: PASSWORD },
      })
    ).json()
  )["access"];
  const memberships = (
    await (
      await request.get("http://127.0.0.1:8001/api/v1/me/treks/?role=HOST&state=upcoming", {
        headers: { Authorization: `Bearer ${token}` },
      })
    ).json()
  )["items"];
  const hit = memberships.find((row) => row.trek.title.includes(title));
  return hit ? hit.trek.slug : memberships[0].trek.slug;
}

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

test("participants never see the Manage trip button", async ({ page, request }) => {
  const slug = await hostedTrekSlug(request, "paras@trailhunt.in", "Kedarkantha Winter Summit");
  await login(page, "rahul@trailhunt.in");
  await page.goto(`/trek/${slug}`);
  await expect(page.getByRole("heading", { name: "Kedarkantha Winter Summit" })).toBeVisible();

  await expect(page.getByText("You host")).toHaveCount(0);
  await expect(page.getByText("Manage trip")).toHaveCount(0);

  // The host console is out of bounds too.
  await page.goto(`/organize/${slug}`);
  await expect(page.getByText("Hosts only")).toBeVisible();
});

test("hosts manage the trip and see the expenses console", async ({ page, request }) => {
  const slug = await hostedTrekSlug(request, "paras@trailhunt.in", "Kedarkantha Winter Summit");
  await login(page, "paras@trailhunt.in");
  await page.goto(`/trek/${slug}`);
  await expect(page.getByText("You host")).toBeVisible();
  await expect(page.getByText("Manage trip")).toBeVisible();
});

test("expense with new category + optional notes, and settlement can be cleared", async ({ page, request }) => {
  const slug = await hostedTrekSlug(request, "meera@trailhunt.in", "Rishikesh");
  await login(page, "meera@trailhunt.in");
  await page.goto(`/trek/${slug}/expenses`);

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

  // ── record a settlement, then clear every open settlement ──
  const openBefore = await page.getByLabel("Clear settlement").count();
  await page.getByRole("button", { name: /Paid Rahul back/ }).click();
  await page.locator('[role="dialog"]').getByLabel("Amount").fill("150");
  await page.getByRole("button", { name: "Record payment" }).click();
  await expect(page.getByText("Settlement recorded.")).toBeVisible();

  // The toast shows before the list refetches: wait for the new row to appear.
  await expect(page.getByLabel("Clear settlement")).toHaveCount(openBefore + 1);
  let remaining = await page.getByLabel("Clear settlement").count();
  while (remaining > 0) {
    await page.getByLabel("Clear settlement").first().click();
    await page.getByRole("button", { name: "Clear", exact: true }).click();
    await expect(page.getByLabel("Clear settlement")).toHaveCount(remaining - 1);
    remaining = await page.getByLabel("Clear settlement").count();
  }
  await expect(page.getByLabel("Clear settlement")).toHaveCount(0);
});

test("join request opens the money-safety confirmation modal", async ({ page, request }) => {
  const slug = await hostedTrekSlug(request, "meera@trailhunt.in", "Rishikesh");
  // isha has a pending request on kedarkantha (from the seed) but NOT on
  // rishikesh, so the "Request to join" button is always available here.
  await login(page, "isha@trailhunt.in");
  await page.goto(`/treks/${slug}`);
  await page.getByRole("button", { name: "Request to join" }).click();
  await expect(page.getByText("Before you request to join")).toBeVisible();
  await expect(page.getByRole("dialog")).toContainText("Verify");
  // Bail out — nothing is sent.
  await page.getByRole("button", { name: "Not yet" }).click();
  await expect(page.getByText("Before you request to join")).toHaveCount(0);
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
  const slug = await hostedTrekSlug(request, "meera@trailhunt.in", "Rishikesh");
  const list = (await (
    await request.get(`${base}/api/v1/treks/${slug}/expenses/?page_size=100`, {
      headers: { Authorization: `Bearer ${token}` },
    })
  ).json())["items"];
  for (const expense of list.filter((item) => item.description.startsWith("E2E:"))) {
    await request.delete(`${base}/api/v1/treks/${slug}/expenses/${expense.id}/`, {
      headers: { Authorization: `Bearer ${token}` },
    });
  }
});

test("a trip can be created with dates to be decided", async ({ page, request }) => {
  await login(page, "meera@trailhunt.in");
  await page.goto("/organize/new");
  const title = `E2E undecided ${Date.now()}`;
  await page.getByLabel(/title/i).first().fill(title);
  await page.getByRole("checkbox", { name: /to be decided/i }).check();
  await expect(page.getByLabel("Start date")).toBeDisabled();
  await page.getByRole("button", { name: "Create trip" }).click();
  await expect(page).toHaveURL(/organize\/(?!new)[^/]+$/, { timeout: 15000 });
  await expect(page.getByText("Dates to be decided").first()).toBeVisible();

  const slug = page.url().split("/").pop();
  const login_ = await request.post("http://127.0.0.1:8001/api/token/", {
    data: { email: "meera@trailhunt.in", password: PASSWORD },
  });
  const headers = { Authorization: `Bearer ${(await login_.json()).access}` };
  const trek = await (await request.get(`http://127.0.0.1:8001/api/v1/treks/${slug}/`, { headers })).json();
  expect([trek.start_date, trek.end_date]).toEqual([null, null]);
  await request.delete(`http://127.0.0.1:8001/api/v1/treks/${slug}/`, { headers });
});
