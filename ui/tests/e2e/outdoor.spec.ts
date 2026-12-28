import { test } from '@playwright/test';
import { expect, gotoApp, resetSession, simulateShot, withControlSocket } from './helpers';

test('check the same predicted landing on the phone and in history', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await withControlSocket(async (socket) => {
    await resetSession(socket);
    await gotoApp(page);
    await page.getByRole('button', { name: 'Close Select club' }).click();
    await expect(page.getByLabel('Server connected')).toBeVisible();
    await simulateShot(socket);
  });
  await page.getByRole('button', { name: 'Flight', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Flight prediction' });
  await expect(dialog.getByRole('img')).toHaveCount(2);
  const landing = await dialog.getByRole('heading', { level: 2 }).innerText();
  expect(landing).toContain('forward');
  expect(await dialog.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
  await dialog.getByRole('button', { name: 'Close' }).click();
  await page.getByRole('button', { name: /^Shots\b/ }).click();
  await page.locator('.shots-panel__row-group button').first().click();
  await page.getByRole('button', { name: 'Flight', exact: true }).click();
  await expect(dialog.getByRole('heading', { level: 2 })).toHaveText(landing);
});
