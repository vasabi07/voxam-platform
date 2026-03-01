import type { MetadataRoute } from "next"

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: "*",
        allow: "/",
        disallow: [
          "/authenticated/",
          "/login",
          "/forgot-password",
          "/auth/",
          "/coming-soon",
        ],
      },
    ],
    sitemap: "https://www.voxam.in/sitemap.xml",
  }
}
