/** @type {import('next').NextConfig} */
const nextConfig = {
  poweredByHeader: false,
  async rewrites() {
    // A rewrite the Nginx rules must not break: /blog/<slug> is served by /articles/<slug>.
    return [{ source: '/blog/:slug', destination: '/articles/:slug' }];
  },
};
export default nextConfig;
