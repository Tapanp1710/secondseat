import path from 'node:path';
import { fileURLToPath } from 'node:url';

// Security headers for every page (docs/sunday/FINAL_SECURITY_REVIEW.md, round 3). The API sets its own on /api/*.
// No script-src restriction: Next.js injects inline bootstrap scripts; React escapes all rendered text and the app has no
// dangerouslySetInnerHTML. The microphone is allowed for this origin only (live counter / meeting audio).
export const securityHeaders = [
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'X-Frame-Options', value: 'DENY' },
  { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
  { key: 'Permissions-Policy', value: 'camera=(), geolocation=(), payment=(), usb=(), microphone=(self)' },
  { key: 'Content-Security-Policy', value: "frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'" },
  { key: 'Strict-Transport-Security', value: 'max-age=63072000; includeSubDomains' }, // ignored by browsers over plain http (local dev)
];

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  outputFileTracingRoot: path.dirname(fileURLToPath(import.meta.url)),
  async headers() {
    return [{ source: '/:path*', headers: securityHeaders }];
  },
  async rewrites() {
    const origin = process.env.API_ORIGIN || 'http://127.0.0.1:8010';
    return [{ source: '/api/:path*', destination: `${origin}/api/:path*` }];
  },
};
export default nextConfig;
