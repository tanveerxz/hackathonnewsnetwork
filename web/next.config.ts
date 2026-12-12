import type { NextConfig } from "next";

const API = process.env.HNN_API_ORIGIN || "http://localhost:8000";

const nextConfig: NextConfig = {
  // Allow phones on the cloudflared tunnel to load dev assets.
  allowedDevOrigins: ["*.trycloudflare.com"],
  // The floating dev badge overlaps the UI on the projector.
  devIndicators: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${API}/api/:path*` },
      { source: "/files/:path*", destination: `${API}/files/:path*` },
    ];
  },
};

export default nextConfig;
