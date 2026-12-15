/**
 * Базовый e2e-сценарий Playwright для проверки ключевого пути пользователя:
 * открытие страницы входа -> регистрация -> переход к списку проектов.
 * Запускается при поднятом стеке (backend + frontend).
 */

import { expect, test } from "@playwright/test";

const BASE_URL = process.env.E2E_BASE_URL || "http://127.0.0.1:5173";

test("регистрация и переход на страницу проектов", async ({ page }) => {
  const email = `e2e_${Date.now()}@tulsu.ru`;
  await page.goto(`${BASE_URL}/register`);

  await expect(page.getByRole("heading", { name: "Регистрация" })).toBeVisible();
  await page.fill("#email", email);
  await page.fill("#password", "StrongPass123");
  await page.click('button[type="submit"]');

  await expect(page).toHaveURL(/\/projects$/);
  await expect(page.getByRole("heading", { name: "Проекты legacy-кода" })).toBeVisible();
});
