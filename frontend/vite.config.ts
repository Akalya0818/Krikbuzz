import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, "..", "");
  return {
    plugins: [react(), tailwindcss()],
    envDir: "..",
    envPrefix: "VITE_",
    server: {
      port: Number(env.FRONTEND_PORT || 5173),
      strictPort: false,
    },
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: "./src/test/setup.ts",
      exclude: ["node_modules", "dist", "e2e/**"],
    },
  };
});
