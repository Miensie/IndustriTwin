import type { NextConfig } from "next";

// Le navigateur appelle /api sur la même origine : le cookie de session (HttpOnly, SameSite=Lax)
// circule sans CORS, et l'adresse de l'API reste côté serveur.
const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  // Un tour du copilote enchaîne plusieurs appels au modèle : la limite par défaut (30 s) le couperait.
  experimental: { proxyTimeout: 600_000 },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  rewrites: async () => [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }],
};

export default nextConfig;
