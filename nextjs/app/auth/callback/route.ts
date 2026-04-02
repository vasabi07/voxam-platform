import { NextResponse } from 'next/server'
import { cookies } from 'next/headers'
import { createClient } from '@/lib/supabase/server'
import { db } from '@/lib/prisma'
import { Resend } from 'resend'

// Free tier defaults (must match Python credits.py)
const FREE_TIER = {
  voiceMinutesLimit: 15,
  chatMessagesLimit: 100,  // 100 for testing
  pagesLimit: 3,
}

const resend = new Resend(process.env.RESEND_API_KEY)
const FROM_EMAIL = process.env.RESEND_FROM_EMAIL || 'VOXAM <noreply@voxam.app>'

export async function GET(request: Request) {
  const { searchParams, origin } = new URL(request.url)
  const code = searchParams.get('code')

  // Read next destination from query param or cookie (OAuth drops query params)
  const cookieStore = await cookies()
  const cookieNext = cookieStore.get('auth_next')?.value
  const next = searchParams.get('next') || cookieNext || '/coming-soon'

  if (code) {
    const supabase = await createClient()

    // Exchange the auth code for a user session
    const { error, data } = await supabase.auth.exchangeCodeForSession(code)

    if (!error && data.user) {
      // Get region from cookie (set by middleware geo-detection)
      const cookieStore = await cookies()
      const region = cookieStore.get('region')?.value || 'india'

      // Extract user's real name from OAuth metadata or signup data
      const userName =
        data.user.user_metadata?.full_name ||
        data.user.user_metadata?.name ||
        data.user.email?.split('@')[0] ||
        'User'

      // Check if user already exists (to know if this is a new signup)
      const existingUser = await db.user.findUnique({
        where: { id: data.user.id },
        select: { id: true },
      })

      // Upsert User record with free tier credits
      try {
        await db.user.upsert({
          where: { id: data.user.id },
          update: {}, // Don't overwrite existing credits
          create: {
            id: data.user.id,
            email: data.user.email || '',
            name: userName,
            region: region,
            voiceMinutesUsed: 0,
            voiceMinutesLimit: FREE_TIER.voiceMinutesLimit,
            chatMessagesUsed: 0,
            chatMessagesLimit: FREE_TIER.chatMessagesLimit,
            pagesUsed: 0,
            pagesLimit: FREE_TIER.pagesLimit,
          },
        })
        console.log(`[Auth] User upserted: ${data.user.id} (${data.user.email})`)

        // Send welcome email for new users
        if (!existingUser) {
          const appUrl = process.env.NEXT_PUBLIC_APP_URL || 'https://voxam.app'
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
                    <p style="color: #374151; margin: 0 0 16px 0;">Your account is ready. VOXAM is your AI-powered study companion that helps you learn through voice-based exams and interactive study sessions.</p>
                    <p style="color: #374151; margin: 0 0 24px 0;">Here's how to get started:</p>
                    <ol style="color: #374151; margin: 0 0 24px 0; padding-left: 20px;">
                      <li style="margin-bottom: 8px;">Upload your study materials (PDFs, notes)</li>
                      <li style="margin-bottom: 8px;">Chat with your documents to understand concepts</li>
                      <li style="margin-bottom: 8px;">Generate personalized exams</li>
                      <li style="margin-bottom: 8px;">Take voice-based exams with AI feedback</li>
                    </ol>
                    <a href="${appUrl}/authenticated/documents" style="display: inline-block; padding: 12px 24px; background-color: #EA580C; color: white; text-decoration: none; border-radius: 8px; font-weight: 600;">Upload Your First Document</a>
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
        console.error('[Auth] Error upserting user:', err)
        // Don't block login on user creation failure
      }

      // Success! Redirect to the destination, clear auth_next cookie
      const response = NextResponse.redirect(`${origin}${next}`)
      response.cookies.delete('auth_next')
      return response
    }
  }

  // If something went wrong, redirect to an error page
  return NextResponse.redirect(`${origin}/auth/auth-code-error`)
}
