import { NextResponse } from 'next/server'
import { cookies } from 'next/headers'
import { createClient } from '@/lib/supabase/server'
import { db } from '@/lib/prisma'
import { Product } from '@/app/generated/prisma'
import { postLoginPath } from '@/lib/auth/post-login'
import { Resend } from 'resend'

const resend = new Resend(process.env.RESEND_API_KEY)
const FROM_EMAIL = process.env.RESEND_FROM_EMAIL || 'VOXAM <noreply@voxam.in>'

/**
 * Pick the product a signup belongs to based on the post-auth redirect target.
 * Defaults to WORKSPACE — CLAT signups always pass through /clat/* routes.
 */
function productFromNext(next: string): Product {
  return next.startsWith('/clat') ? Product.CLAT : Product.WORKSPACE
}

/**
 * Create (or no-op) a free trial Entitlement for this user×product.
 * Trial allocations live in the Plan table under code='free-trial'.
 */
async function ensureTrialEntitlement(userId: string, product: Product) {
  const existing = await db.entitlement.findUnique({
    where: { userId_product: { userId, product } },
  })
  if (existing) return

  const trial = await db.plan.findFirst({
    where: { product, code: 'free-trial', active: true },
  })
  if (!trial) {
    console.warn(`[Auth] No free-trial Plan seeded for ${product}; creating empty Entitlement`)
  }

  const validUntil = trial?.validUntilDate ??
    (trial?.termDays ? new Date(Date.now() + trial.termDays * 86_400_000) : null)

  await db.entitlement.create({
    data: {
      userId,
      product,
      voiceMinutesGranted: trial?.voiceMinutes ?? 0,
      pagesGranted: trial?.pages ?? 0,
      chatMessagesGranted: trial?.chatMessages ?? 0,
      validUntil,
    },
  })
}

export async function GET(request: Request) {
  const { searchParams, origin } = new URL(request.url)
  const code = searchParams.get('code')

  const cookieStore = await cookies()
  const cookieNext = cookieStore.get('auth_next')?.value
  // Same-site paths only (blocks open redirects); without one, the product home for this host
  // (/workspace, or /clat/pre-exam on clat.voxam.in) instead of the old /coming-soon default.
  const next = postLoginPath(searchParams.get('next') || cookieNext, new URL(request.url).host)

  if (code) {
    const supabase = await createClient()
    const { error, data } = await supabase.auth.exchangeCodeForSession(code)

    if (!error && data.user) {
      const region = cookieStore.get('region')?.value || 'india'
      const userName =
        data.user.user_metadata?.full_name ||
        data.user.user_metadata?.name ||
        data.user.email?.split('@')[0] ||
        'User'

      const existingUser = await db.user.findUnique({
        where: { id: data.user.id },
        select: { id: true },
      })

      try {
        await db.user.upsert({
          where: { id: data.user.id },
          update: {},
          create: {
            id: data.user.id,
            email: data.user.email || '',
            name: userName,
            region,
          },
        })

        // Seed the product-scoped trial entitlement based on signup origin.
        const product = productFromNext(next)
        await ensureTrialEntitlement(data.user.id, product)

        console.log(`[Auth] User upserted: ${data.user.id} (${data.user.email}); trial=${product}`)

        if (!existingUser) {
          const appUrl = process.env.NEXT_PUBLIC_APP_URL || 'https://www.voxam.in'
          const ctaPath = product === Product.CLAT ? '/clat/pre-exam' : '/workspace/documents'
          const ctaLabel = product === Product.CLAT ? 'Start Your First CLAT Exam' : 'Upload Your First Document'
          try {
            await resend.emails.send({
              from: FROM_EMAIL,
              to: data.user.email || '',
              subject: 'Welcome to VOXAM!',
              html: `
                <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
                  <div style="background-color: white; border-radius: 12px; padding: 32px; box-shadow: 0 1px 3px rgba(0,0,0,0.1);">
                    <h1 style="color: #1F2937; margin: 0 0 16px 0; font-size: 24px;">Welcome to VOXAM!</h1>
                    <p style="color: #374151; margin: 0 0 16px 0;">Hi ${userName},</p>
                    <p style="color: #374151; margin: 0 0 16px 0;">Your account is ready. VOXAM is your AI-powered study companion that helps you learn through voice-based exams.</p>
                    <a href="${appUrl}${ctaPath}" style="display: inline-block; padding: 12px 24px; background-color: #EA580C; color: white; text-decoration: none; border-radius: 8px; font-weight: 600;">${ctaLabel}</a>
                    <p style="margin: 24px 0 0 0; color: #6B7280; font-size: 14px;">Happy studying!<br>The VOXAM Team</p>
                  </div>
                </div>
              `,
            })
            console.log(`[Auth] Welcome email sent to ${data.user.email}`)
          } catch (emailErr) {
            console.error('[Auth] Failed to send welcome email:', emailErr)
          }
        }
      } catch (err) {
        console.error('[Auth] Error upserting user / entitlement:', err)
      }

      const response = NextResponse.redirect(`${origin}${next}`)
      response.cookies.delete('auth_next')
      return response
    }
  }

  return NextResponse.redirect(`${origin}/auth/auth-code-error`)
}
