/** Next.js config — minimal for M0.
 *  API calls from the browser go to FastAPI directly (http://localhost:8000),
 *  server-side calls use BACKEND_URL (set by docker-compose). No rewrites
 *  needed yet; they arrive with the real pages if useful. */
const nextConfig = {
  reactStrictMode: true,
};

export default nextConfig;
