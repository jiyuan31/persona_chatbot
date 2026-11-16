import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  test: { environment: "jsdom", include: ["tests/unit/**/*.test.ts"] },
  // The JSX runtime Next uses: no `import React` needed. Modules that build
  // JSX when loaded (components/MenuIcons.tsx) otherwise fail in tests with
  // "React is not defined".
  esbuild: { jsx: "automatic" },
  resolve: { alias: { "@": fileURLToPath(new URL("./", import.meta.url)) } },
});
