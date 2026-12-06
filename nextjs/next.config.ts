import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          {
            key: "Permissions-Policy",
            value: "camera=(), microphone=(self), geolocation=()",
          },
        ],
      },
    ];
  },
  // Backwards-compat redirects after /authenticated/* → /workspace/* (+ exam
  // hoisted to top-level /exam/*). Keep for ~60 days to catch bookmarks and
  // emailed links. See docs/clat_workspace_architecture.md.
  async redirects() {
    return [
      {
        source: "/authenticated/exam/:path*",
        destination: "/exam/:path*",
        permanent: false,
      },
      {
        source: "/authenticated/exam",
        destination: "/exam",
        permanent: false,
      },
      {
        source: "/authenticated/:path*",
        destination: "/workspace/:path*",
        permanent: false,
      },
      {
        source: "/authenticated",
        destination: "/workspace",
        permanent: false,
      },
      // The about page was removed on 5 Dec 2026 (VOXAM is a portfolio project now, not a company pitch).
      {
        source: "/about",
        destination: "/",
        permanent: true,
      },
      // /ncert was an old school-boards landing page, linked from nowhere; removed 6 Dec 2026.
      {
        source: "/ncert",
        destination: "/",
        permanent: true,
      },
    ];
  },
};

export default nextConfig;
