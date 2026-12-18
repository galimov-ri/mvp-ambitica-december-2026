import { test, expect } from "@playwright/test";
test("бриф, вопросы, источник, правка, старая смета и возврат", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByText("Весенняя коллекция NORD")).toBeVisible();
  await page.getByText("Новый бриф", { exact: true }).click();
  await page.getByLabel("Название кампании").fill("Проверка Казань");
  await page.getByLabel("Текст брифа").fill("Казань, до 100 000 ₽");
  await page.getByText("Собрать план").click();
  await expect(page.getByText(/Уточните форматы/)).toBeVisible();
  const box = page.getByLabel("Сообщение ассистенту");
  await box.fill("январь 2027, оба формата");
  await box.press("Enter");
  await expect(page.locator(".row.item")).toHaveCount(2);
  await page.getByLabel("Подробности B1").click();
  await expect(page.getByRole("dialog").getByText("Каталог!F4")).toBeVisible();
  await page.getByText("Убрать из плана").click();
  await expect(page.locator(".row.item")).toHaveCount(1);
  await page.getByLabel("Редакция", { exact: true }).selectOption({ index: 0 });
  await expect(page.locator(".row.item")).toHaveCount(2);
  const download = page.waitForEvent("download");
  await page.getByText("Скачать Excel").click();
  expect((await download).suggestedFilename()).toContain("v1.xlsx");
  await page.reload();
  await page.getByText("История", { exact: true }).click();
  await page.getByRole("button", { name: /Проверка Казань/ }).click();
  await expect(page.locator(".row.item")).toHaveCount(1);
  await box.fill("Добавь B1");
  await box.press("Enter");
  await expect(page.locator(".row.item")).toHaveCount(2);
  await page.getByText("Отчёт по подбору").last().click();
  await expect(page.locator(".report details").last()).toContainText(
    "Каталог!F4",
  );
  const report = page.waitForEvent("download");
  await page.getByText("Смета в Excel").last().click();
  expect((await report).suggestedFilename()).toContain("v3.xlsx");
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByText("Отметить заказ выполненным").click();
  await expect(
    page.getByText("Выполненный заказ добавлен в кейсы"),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.body.scrollWidth <= innerWidth),
  ).toBe(true);
});
