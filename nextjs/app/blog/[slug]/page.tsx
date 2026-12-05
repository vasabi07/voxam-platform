// A blog post, in the same design as the home page and the exam report: near-black, Inter, light headings, body
// text in the secondary grey, workspace blue for links only. No gradients or glow on the closing call to action.

import Link from "next/link"
import { notFound } from "next/navigation"
import { ArrowRight } from "lucide-react"
import { getAllPosts, getPostBySlug } from "@/lib/blog"
import { SiteHeader, SiteFooter, BLUE, GREY, DIM, LOGIN_HREF } from "@/components/site/SiteChrome"
import ReactMarkdown, { type Components } from "react-markdown"
import remarkGfm from "remark-gfm"
import type { Metadata } from "next"

const body = "text-[17px] leading-[1.8] text-[#BFBFBF]"

const markdownComponents: Components = {
  h1: ({ children }) => <h2 className="text-[28px] md:text-[32px] font-light tracking-tight leading-tight mt-12 mb-4 text-white">{children}</h2>,
  h2: ({ children }) => <h2 className="text-[24px] md:text-[28px] font-light tracking-tight leading-tight mt-12 mb-4 text-white">{children}</h2>,
  h3: ({ children }) => <h3 className="text-[19px] md:text-[21px] font-normal leading-snug mt-9 mb-3 text-white">{children}</h3>,
  p: ({ children }) => <p className={`${body} mb-5`}>{children}</p>,
  strong: ({ children }) => <strong className="font-medium text-white">{children}</strong>,
  em: ({ children }) => <em>{children}</em>,
  a: ({ href, children }) => (
    <a href={href} className="underline underline-offset-4 decoration-1 hover:text-white transition-colors" style={{ color: BLUE }}>
      {children}
    </a>
  ),
  ul: ({ children }) => <ul className="my-5 ml-5 space-y-2 list-disc marker:text-white/30">{children}</ul>,
  ol: ({ children }) => <ol className="my-5 ml-5 space-y-2 list-decimal marker:text-white/40">{children}</ol>,
  li: ({ children }) => <li className={`${body} pl-1`}>{children}</li>,
  blockquote: ({ children }) => <blockquote className="my-7 border-l-2 pl-5 text-white/80" style={{ borderColor: BLUE }}>{children}</blockquote>,
  hr: () => <hr className="my-10 border-white/[0.08]" />,
  code: ({ children }) => <code className="px-1.5 py-0.5 rounded bg-white/[0.06] text-[15px] text-white">{children}</code>,
  table: ({ children }) => <div className="my-6 overflow-x-auto"><table className="w-full text-[15px] border-collapse">{children}</table></div>,
  th: ({ children }) => <th className="text-left font-medium text-white border-b border-white/[0.14] py-2 pr-4">{children}</th>,
  td: ({ children }) => <td className="border-b border-white/[0.08] py-2 pr-4 text-[#BFBFBF]">{children}</td>,
}

export function generateStaticParams() {
  const posts = getAllPosts()
  return posts.map((post) => ({ slug: post.meta.slug }))
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>
}): Promise<Metadata> {
  const { slug } = await params
  const post = getPostBySlug(slug)
  if (!post) return {}

  return {
    title: `${post.meta.title} - VOXAM Blog`,
    description: post.meta.description,
    authors: [{ name: post.meta.author }],
    alternates: {
      canonical: `/blog/${post.meta.slug}`,
    },
    openGraph: {
      title: post.meta.title,
      description: post.meta.description,
      url: `https://www.voxam.in/blog/${post.meta.slug}`,
      siteName: "VOXAM",
      type: "article",
      publishedTime: post.meta.date,
      authors: [post.meta.author],
    },
  }
}

export default async function BlogPostPage({
  params,
}: {
  params: Promise<{ slug: string }>
}) {
  const { slug } = await params
  const post = getPostBySlug(slug)
  if (!post) notFound()

  const articleJsonLd = {
    "@context": "https://schema.org",
    "@type": "Article",
    headline: post.meta.title,
    author: {
      "@type": "Person",
      name: post.meta.author,
    },
    datePublished: post.meta.date,
    description: post.meta.description,
    publisher: {
      "@type": "Organization",
      name: "VOXAM",
      logo: {
        "@type": "ImageObject",
        url: "https://www.voxam.in/logo-full.png",
      },
    },
    mainEntityOfPage: `https://www.voxam.in/blog/${post.meta.slug}`,
  }

  return (
    <div className="theme-home min-h-screen bg-[#0A0A0A] text-white">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(articleJsonLd) }}
      />
      <SiteHeader />

      <main className="max-w-[720px] mx-auto px-5 md:px-8 pt-12 md:pt-16 pb-20">
        <article>
          <Link href="/blog" className="text-[13px] underline underline-offset-4 decoration-1 hover:text-white transition-colors" style={{ color: GREY }}>
            All posts
          </Link>

          <header className="mt-8 pb-8 border-b border-white/[0.08]">
            <div className="text-[12.5px] tabular-nums" style={{ color: DIM }}>
              {[
                post.meta.category,
                new Date(post.meta.date).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" }),
                post.meta.readTime,
              ].filter(Boolean).join(" · ")}
            </div>
            <h1 className="text-[34px] md:text-[44px] font-light tracking-tight leading-[1.12] mt-3">
              {post.meta.title}
            </h1>
          </header>

          <div className="mt-8">
            <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
              {post.content}
            </ReactMarkdown>
          </div>

          <div className="mt-14 pt-8 border-t border-white/[0.08]">
            <h2 className="text-[24px] md:text-[28px] font-light tracking-tight">Try it on one chapter of your own notes</h2>
            <p className="text-[15px] leading-relaxed mt-3" style={{ color: GREY }}>
              Upload a chapter, answer out loud, and get a report on what you understood. Free trial, no card needed.
            </p>
            <Link href={LOGIN_HREF} className="mt-6 px-6 py-3 rounded-full text-[14px] font-semibold text-white inline-flex items-center gap-1.5 hover:opacity-90 transition-opacity" style={{ background: BLUE }}>
              Get started <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </article>
      </main>

      <SiteFooter />
    </div>
  )
}
