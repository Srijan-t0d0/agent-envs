import { defineConfig } from "@playwright/test";
import { origin } from "./dev-config";

export default defineConfig({
  testDir: "./tests",
  snapshotPathTemplate: "{testDir}/recordings/{arg}{ext}",
  workers: 1,
  retries: 0,
  use: { baseURL: origin },
  webServer: {
    command: "npm run dev",
    cwd: import.meta.dirname,
    url: origin,
    reuseExistingServer: false,
    env: { CHATTER_TEST_TOKEN: "xoxp-ana" },
  },
});
