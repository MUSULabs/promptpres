import { test, expect } from "./helpers";
import { PASSWORD } from "./helpers";

// Account editing (preset avatar, name, password) against the login-required test API (default port 18371,
// moved by PROMPTPRES_TEST_PORT), the same server tests/auth-required.spec.ts uses. Non-GET calls from the
// test's request client carry the public Origin.
const LOGIN_ORIGIN = `http://127.0.0.1:${(Number(process.env.PROMPTPRES_TEST_PORT) || 18370) + 1}`;
test.use({ baseURL: LOGIN_ORIGIN, extraHTTPHeaders: { Origin: LOGIN_ORIGIN } });

test("a member picks a preset avatar and a new name in Settings, and the header chip follows", async ({ page }) => {
  const email = `avatar-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;
  await page.goto("/login?tab=register");
  await page.getByLabel("ชื่อที่แสดง", { exact: true }).fill("ฝนทดสอบ");
  await page.getByLabel("อีเมล", { exact: true }).fill(email);
  await page.getByLabel("รหัสผ่าน", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "สมัครและเริ่มซ้อม", exact: true }).click();
  const chip = page.locator("[data-account-menu]");
  await expect(chip).toContainText("ฝนทดสอบ");
  await expect(chip.locator("[data-avatar]")).toHaveAttribute("data-avatar", "initial");

  await page.goto("/settings");
  await expect(page.getByText("อีเมลที่ใช้เข้าสู่ระบบยังเปลี่ยนเองไม่ได้")).toBeVisible();
  await expect(page.getByText("แก้ชื่อที่แสดงหรืออีเมล")).toHaveCount(0);
  await page.getByRole("button", { name: "แก้ไขโปรไฟล์" }).click();
  const form = page.locator("[data-profile-form]");
  const pictures = form.getByRole("radiogroup", { name: "รูปโปรไฟล์" });
  const initial = pictures.getByRole("radio", { name: "ตัวอักษรแรกของชื่อ" });
  await expect(initial).toBeFocused();
  await expect(initial).toHaveAttribute("aria-checked", "true");
  // Arrow keys move the choice (roving focus): two steps right = the second P'Pre.
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  const second = pictures.getByRole("radio", { name: "พี่พรีสีเขียวมะนาวบนพื้นน้ำเงิน" });
  await expect(second).toBeFocused();
  await expect(second).toHaveAttribute("aria-checked", "true");
  await expect(pictures.getByRole("radio", { checked: true })).toHaveCount(1);
  // A click picks too; then rename and save.
  await pictures.getByRole("radio", { name: "จรวด" }).click();
  await form.getByLabel("ชื่อที่แสดง").fill("  ฝนพร้อมพรีเซนต์  ");
  await form.getByRole("button", { name: "บันทึก" }).click();

  await expect(page.getByText("บันทึกโปรไฟล์แล้ว")).toBeVisible();
  await expect(form).toHaveCount(0);
  await expect(page.getByRole("button", { name: "แก้ไขโปรไฟล์" })).toBeFocused();
  await expect(chip).toContainText("ฝนพร้อมพรีเซนต์");
  await expect(chip.locator("[data-avatar]")).toHaveAttribute("data-avatar", "rocket");
  const me = await (await page.request.get("/api/auth/me")).json();
  expect(me.user).toMatchObject({ display_name: "ฝนพร้อมพรีเซนต์", avatar: "rocket", email });

  // Saved in the account, not the browser: a reload still shows it.
  await page.reload();
  await expect(chip.locator("[data-avatar]")).toHaveAttribute("data-avatar", "rocket");

  // Password: a wrong current password is refused in Thai; the right one works and this browser stays signed in.
  await page.getByRole("button", { name: "เปลี่ยนรหัสผ่าน" }).click();
  const pw = page.getByRole("form", { name: "เปลี่ยนรหัสผ่าน" });
  await pw.getByLabel("รหัสผ่านปัจจุบัน").fill("not-my-password");
  await pw.getByLabel("รหัสผ่านใหม่ (อย่างน้อย 8 ตัวอักษร)").fill("a-new-password-456");
  await pw.getByLabel("พิมพ์รหัสผ่านใหม่อีกครั้ง").fill("a-new-password-456");
  await pw.getByRole("button", { name: "เปลี่ยนรหัสผ่าน" }).click();
  await expect(pw.getByRole("alert")).toContainText("รหัสผ่านปัจจุบันไม่ถูกต้อง");
  await pw.getByLabel("รหัสผ่านปัจจุบัน").fill(PASSWORD);
  await pw.getByRole("button", { name: "เปลี่ยนรหัสผ่าน" }).click();
  await expect(page.getByText("เปลี่ยนรหัสผ่านแล้ว")).toBeVisible();
  await expect(chip).toContainText("ฝนพร้อมพรีเซนต์");
  expect((await page.request.post("/api/auth/login", { data: { email, password: "a-new-password-456" } })).ok()).toBeTruthy();
});

test("against a backend without the account routes (the preview before a deploy) the forms stay hidden", async ({ page }) => {
  expect((await page.request.post("/api/auth/guest")).ok()).toBe(true);
  // an older API answers /api/auth/me without the `avatar` key
  await page.route("**/api/auth/me", async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const response = await route.fetch();
    const body = await response.json();
    if (body.user) delete body.user.avatar;
    await route.fulfill({ response, json: body });
  });
  await page.goto("/settings");
  await expect(page.locator("[data-account-soon]")).toBeVisible();
  await expect(page.getByRole("button", { name: "แก้ไขโปรไฟล์" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "เปลี่ยนรหัสผ่าน" })).toHaveCount(0);
});
