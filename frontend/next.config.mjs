/** API calls go to the same origin (/api/...) and are proxied to FastAPI, so auth cookies stay first-party. */
const BACKEND = process.env.BACKEND_URL || "http://localhost:8000";

export default {
  reactStrictMode: true,
  poweredByHeader: false,
  output: "standalone",
  async rewrites() {
    return {
      // "/" is the public landing page (self-contained HTML, also shipped in docs/); the entry form lives at /start
      beforeFiles: [{ source: "/", destination: "/landing.html" }],
      afterFiles: [{ source: "/api/:path*", destination: `${BACKEND}/api/:path*` }],
    };
  },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "X-Frame-Options", value: "DENY" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "same-origin" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
      ],
    }];
  },
};
