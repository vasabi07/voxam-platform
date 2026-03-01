import Link from "next/link"
import Image from "next/image"
import { ArrowRight } from "lucide-react"
import { Button } from "@/components/ui/button"
import { getAllPosts } from "@/lib/blog"
import type { Metadata } from "next"

export const metadata: Metadata = {
  title: "Blog - VOXAM",
  description:
    "Insights on voice-based learning, active recall, and the future of exam preparation.",
  alternates: {
    canonical: "/blog",
  },
  openGraph: {
    title: "Blog - VOXAM",
    description:
      "Insights on voice-based learning, active recall, and the future of exam preparation.",
    url: "https://www.voxam.in/blog",
    siteName: "VOXAM",
    type: "website",
  },
}

export default function BlogPage() {
  const posts = getAllPosts()

  return (
    <div className="min-h-screen bg-background text-foreground">
      <div className="noise-overlay" />

      {/* Header */}
      <header className="fixed top-0 z-50 w-full">
        <div className="absolute inset-0 bg-background/60 backdrop-blur-xl border-b border-border/40" />
        <div className="relative container mx-auto flex h-20 items-center justify-between px-6">
          <Link href="/" className="flex items-center gap-2 group">
            <Image
              src="/logo-full.png"
              alt="VOXAM"
              width={180}
              height={50}
              className="h-14 w-auto"
              priority
            />
          </Link>

          <div className="flex items-center gap-4">
            <Link href="/login">
              <Button className="rounded-full px-6 h-11 font-medium">
                Start Free
                <ArrowRight className="ml-2 h-4 w-4" />
              </Button>
            </Link>
          </div>
        </div>
      </header>

      <main className="pt-32 pb-24">
        <div className="container mx-auto px-6 max-w-4xl">
          <div className="mb-16">
            <h1 className="text-4xl md:text-5xl font-bold tracking-tight mb-4">
              Blog
            </h1>
            <p className="text-lg text-muted-foreground">
              Insights on voice-based learning, active recall, and the future of
              exam preparation.
            </p>
          </div>

          <div className="space-y-8">
            {posts.map((post) => (
              <Link
                key={post.meta.slug}
                href={`/blog/${post.meta.slug}`}
                className="block group"
              >
                <article className="p-6 rounded-2xl border border-border/50 bg-card/50 transition-all duration-300 hover:border-primary/30 hover:shadow-lg hover:shadow-primary/5">
                  <div className="flex items-center gap-3 text-sm text-muted-foreground mb-3">
                    <span className="px-2.5 py-0.5 rounded-full bg-primary/10 text-primary text-xs font-medium">
                      {post.meta.category}
                    </span>
                    <span>
                      {new Date(post.meta.date).toLocaleDateString("en-US", {
                        year: "numeric",
                        month: "long",
                        day: "numeric",
                      })}
                    </span>
                    <span>{post.meta.readTime}</span>
                  </div>
                  <h2 className="text-2xl font-bold tracking-tight mb-2 group-hover:text-primary transition-colors">
                    {post.meta.title}
                  </h2>
                  <p className="text-muted-foreground leading-relaxed">
                    {post.meta.description}
                  </p>
                </article>
              </Link>
            ))}
          </div>
        </div>
      </main>

      {/* Footer */}
      <footer className="border-t border-border/40 py-16">
        <div className="container mx-auto px-6">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-8 mb-12">
            <div className="col-span-2 md:col-span-1">
              <Link href="/" className="flex items-center gap-2 mb-4">
                <Image
                  src="/logo-full.png"
                  alt="VOXAM"
                  width={120}
                  height={35}
                  className="h-9 w-auto"
                />
              </Link>
              <p className="text-sm text-muted-foreground leading-relaxed">
                Revolutionizing education through conversational AI assessment.
              </p>
            </div>
            <div>
              <h3 className="font-semibold mb-4">Product</h3>
              <ul className="space-y-3 text-sm text-muted-foreground">
                <li>
                  <Link
                    href="/#features"
                    className="hover:text-foreground transition-colors"
                  >
                    Features
                  </Link>
                </li>
                <li>
                  <Link
                    href="/#pricing"
                    className="hover:text-foreground transition-colors"
                  >
                    Pricing
                  </Link>
                </li>
                <li>
                  <Link
                    href="/#how-it-works"
                    className="hover:text-foreground transition-colors"
                  >
                    How it Works
                  </Link>
                </li>
              </ul>
            </div>
            <div>
              <h3 className="font-semibold mb-4">Exam Prep</h3>
              <ul className="space-y-3 text-sm text-muted-foreground">
                <li>
                  <Link
                    href="/clat"
                    className="hover:text-foreground transition-colors"
                  >
                    CLAT Prep
                  </Link>
                </li>
                <li>
                  <Link
                    href="/ncert"
                    className="hover:text-foreground transition-colors"
                  >
                    NCERT Boards
                  </Link>
                </li>
              </ul>
            </div>
            <div>
              <h3 className="font-semibold mb-4">Contact</h3>
              <ul className="space-y-3 text-sm text-muted-foreground">
                <li>
                  <a
                    href="mailto:vasanthan@voxam.in"
                    className="hover:text-foreground transition-colors"
                  >
                    vasanthan@voxam.in
                  </a>
                </li>
              </ul>
            </div>
          </div>
          <div className="flex flex-col md:flex-row justify-between items-center pt-8 border-t border-border/40 text-sm text-muted-foreground">
            <p>&copy; {new Date().getFullYear()} VOXAM. All rights reserved.</p>
          </div>
        </div>
      </footer>
    </div>
  )
}
