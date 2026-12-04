import type { NextConfig } from "next"

// The Python console (console/server.py) owns all logic and data.
// The web app proxies /api/* to it so the browser stays same-origin.
const apiUrl = process.env.MRO_API_URL ?? "http://127.0.0.1:8765"

const nextConfig: NextConfig = {
  output: "standalone", // self-contained server for the container image (deploy/Dockerfile); `npm run dev` is unchanged
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }]
  },
}

export default nextConfig
