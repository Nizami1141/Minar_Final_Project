import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Builds .next/standalone with a minimal server.js, used by the Docker image (see Dockerfile).
  output: "standalone",
};

export default nextConfig;
