import type { MetadataRoute } from "next"
import { getAllPosts } from "@/lib/blog"

export default function sitemap(): MetadataRoute.Sitemap {
  const posts = getAllPosts()

  const blogUrls: MetadataRoute.Sitemap = posts.map((post) => ({
    url: `https://www.voxam.in/blog/${post.meta.slug}`,
    lastModified: new Date(post.meta.date),
  }))

  return [
    {
      url: "https://www.voxam.in",
      lastModified: new Date("2026-03-15"),
    },
    {
      url: "https://www.voxam.in/clat",
      lastModified: new Date("2026-03-15"),
    },
    {
      url: "https://www.voxam.in/ncert",
      lastModified: new Date("2026-02-28"),
    },
    {
      url: "https://www.voxam.in/blog",
      lastModified: new Date("2026-02-28"),
    },
    {
      url: "https://www.voxam.in/about",
      lastModified: new Date("2026-03-15"),
    },
    ...blogUrls,
  ]
}
