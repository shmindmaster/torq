import type { NextConfig } from "next"

// The Python console (console/server.py) owns all logic and data.
// The web app proxies /api/* to it so the browser stays same-origin.
const apiUrl = process.env.MRO_API_URL ?? "http://127.0.0.1:8765"

const nextConfig: NextConfig = {
  output: "standalone", // self-contained server for the container image (deploy/Dockerfile); `npm run dev` is unchanged
  // Default 30 s. On Lambda a live run is one long request to the console; cutting it off would pause the copy in the middle of the run.
  experimental: { proxyTimeout: 125_000 },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }]
  },
}

export default nextConfig
