/** @type {import('next').NextConfig} */
const nextConfig = {
  ...(process.env.SCAP_STANDALONE ? { output: 'standalone' } : {}),
  poweredByHeader: false,
  reactStrictMode: true,
  env: {
    NEXT_PUBLIC_API_BASE_URL: process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000',
  },
};

module.exports = nextConfig;
