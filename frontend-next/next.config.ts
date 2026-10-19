import type { NextConfig } from "next";

const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  async rewrites() {
    // Avatar and activity media are served by FastAPI; this makes both
    // absolute and relative media URLs resolve from the Next.js origin.
    return [{ source: "/media/:path*", destination: `${backend}/media/:path*` }];
  },
};

export default config;
