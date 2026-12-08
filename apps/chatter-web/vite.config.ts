import { defineConfig, type Plugin, type ProxyOptions } from "vite";
import react from "@vitejs/plugin-react";

import { backend, host, origin, webPort } from "./dev-config.ts";

// This local single-user proxy is the only holder of the seeded test credential.
function localOnly(): Plugin {
  return {
    name: "local-only",
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        if (
          request.headers.host !== `${host}:${webPort}` ||
          (request.headers.origin && request.headers.origin !== origin) ||
          request.headers["sec-fetch-site"] === "cross-site"
        ) {
          response.writeHead(403).end("Local development requests only.");
          return;
        }
        next();
      });
    },
  };
}

export default defineConfig(({ command }) => {
  const token = process.env.CHATTER_TEST_TOKEN;
  if (command === "serve" && !token) {
    throw new Error(
      "Set CHATTER_TEST_TOKEN on the Vite server for a seeded test user.",
    );
  }
  const proxy: ProxyOptions = {
    target: backend,
    changeOrigin: false,
    configure(instance) {
      instance.on("proxyReq", (request) => {
        request.setHeader("Authorization", `Bearer ${token}`);
      });
    },
  };
  return {
    plugins: [localOnly(), react()],
    server: {
      host,
      port: webPort,
      strictPort: true,
      cors: { origin },
      allowedHosts: ["127.0.0.1"],
      fs: {
        strict: true,
        allow: [import.meta.dirname],
        deny: [
          ".env",
          ".env.*",
          "*.{crt,pem}",
          "**/.git/**",
          "**/tests/**",
          "**/*.md",
          "**/dev-config.*",
          "**/vite.config.*",
          "**/playwright.config.*",
        ],
      },
      proxy: {
        "/api/": proxy,
        "^/files-pri/": proxy,
        "^/ui/(?:bootstrap|replace-private-channel|group-name|group-send|history|replies|forward|drafts|draft|draft-send|draft-schedule|compose-drafts|compose-draft|compose-send|compose-draft-schedule|scheduled|scheduled-edit|scheduled-update|scheduled-reschedule|scheduled-send|scheduled-cancel|scheduled-delete|sent|updates|activity|activity-mark|activity-clear|todo-add|todo-update|todo-cleanup|reminders|thread-mark|saved|saved-state|reminder-reschedule|preferences|sidebar|invite|channel-prefs|channel-delete|channel-convert-private|threads|thread-subscription|thread-unread|draft-send-broadcast|reply-broadcast)(?:\\?|$)":
          proxy,
      },
    },
    preview: { host: "127.0.0.1", port: 4173, strictPort: true },
    build: { sourcemap: false },
  };
});
