import type { NextConfig } from "next";

const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  // The dev-only "N" badge sits over the "Conversations" heading on phones.
  devIndicators: false,
  async redirects() {
    // The page is now "Saved summaries"; old links and bookmarks still work.
    return [{ source: "/chat/journal", destination: "/chat/summaries", permanent: false }];
  },
  async rewrites() {
    // Avatar and activity media are served by FastAPI; this makes both
    // absolute and relative media URLs resolve from the Next.js origin.
    return [{ source: "/media/:path*", destination: `${backend}/media/:path*` }];
  },
};

export default config;
