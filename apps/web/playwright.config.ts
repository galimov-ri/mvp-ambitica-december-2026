import { defineConfig } from "@playwright/test";
export default defineConfig({
  testMatch: "**/*.e2e.ts",
  use: {
    baseURL: "http://127.0.0.1:8000",
    launchOptions: { executablePath: process.env.CHROMIUM_PATH },
  },
  projects: [
    { name: "desktop", use: { viewport: { width: 1366, height: 880 } } },
    { name: "mobile", use: { viewport: { width: 390, height: 844 } } },
  ],
});
