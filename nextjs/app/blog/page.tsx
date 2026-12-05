// Blog index. Same design as the home page (components/site/SiteChrome.tsx): near-black, Inter, light headings,
// workspace blue as the one accent. Posts are listed as plain rows separated by hairlines, newest first.

import Link from "next/link"
import { getAllPosts } from "@/lib/blog"
import { SiteHeader, SiteFooter, BLUE, GREY, DIM } from "@/components/site/SiteChrome"
import type { Metadata } from "next"

export const metadata: Metadata = {
  title: "Blog - VOXAM",
  description: "Writing on voice examination, active recall and how students prepare for exams.",
  alternates: {
    canonical: "/blog",
  },
  openGraph: {
    title: "Blog - VOXAM",
    description: "Writing on voice examination, active recall and how students prepare for exams.",
    url: "https://www.voxam.in/blog",
    siteName: "VOXAM",
    type: "website",
  },
}

export default function BlogPage() {
  const posts = getAllPosts()

  return (
    <div className="theme-home min-h-screen bg-[#0A0A0A] text-white">
      <SiteHeader />

      <main className="max-w-[880px] mx-auto px-5 md:px-9 pt-14 md:pt-20 pb-20">
        <div className="text-[10.5px] font-semibold tracking-[0.2em] uppercase" style={{ color: BLUE }}>Blog</div>
        <h1 className="text-[34px] md:text-[48px] font-light tracking-tight leading-tight mt-3">
          Notes on learning by explaining
        </h1>
        <p className="text-[15px] md:text-[17px] leading-relaxed mt-4 max-w-[560px]" style={{ color: GREY }}>
          Writing on voice examination, active recall and how students prepare for exams.
        </p>

        <div className="mt-12">
          {posts.map((post) => (
            <Link
              key={post.meta.slug}
              href={`/blog/${post.meta.slug}`}
              className="group block py-7 border-t border-white/[0.08] last:border-b"
            >
              <div className="text-[12.5px] tabular-nums" style={{ color: DIM }}>
                {[
                  post.meta.category,
                  new Date(post.meta.date).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" }),
                  post.meta.readTime,
                ].filter(Boolean).join(" · ")}
              </div>
              <h2 className="text-[20px] md:text-[24px] font-normal leading-snug mt-2 text-white group-hover:text-[#5B8DEF] transition-colors">
                {post.meta.title}
              </h2>
              <p className="text-[15px] leading-relaxed mt-2" style={{ color: GREY }}>
                {post.meta.description}
              </p>
            </Link>
          ))}
        </div>
      </main>

      <SiteFooter />
    </div>
  )
}
