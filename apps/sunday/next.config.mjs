import path from 'node:path';
import { fileURLToPath } from 'node:url';

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  outputFileTracingRoot: path.dirname(fileURLToPath(import.meta.url)),
  async rewrites() {
    const origin = process.env.API_ORIGIN || 'http://127.0.0.1:8010';
    return [{ source: '/api/:path*', destination: `${origin}/api/:path*` }];
  },
};
export default nextConfig;
