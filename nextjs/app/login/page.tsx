'use client'

import { createClient } from '@/lib/supabase/client'
import { Suspense, useEffect, useState } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { loginSchema, registerSchema, type LoginInput, type RegisterInput } from '@/lib/schemas/auth'
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Separator } from "@/components/ui/separator"
import { Mic, ArrowLeft, Mail, Lock, Eye, EyeOff, Loader2, Scale } from "lucide-react"
import Link from 'next/link'
import { toast } from 'sonner'
import { cn } from '@/lib/utils'
import { MeshGradientBg } from "@/components/ui/mesh-gradient-bg"
import { postLoginPath } from '@/lib/auth/post-login'
import { finishPasswordSignIn } from '@/app/actions/account'

type AuthMode = 'signin' | 'signup'

// One login page serves both products. The look follows where the user is
// headed: CLAT (amber, scales icon) or the Workspace (blue, mic icon). Class
// names are spelled out in full so Tailwind can see them.
const THEMES = {
  clat: {
    Icon: Scale,
    iconBox: 'bg-amber-500/20 text-amber-400',
    ring: 'focus-visible:ring-amber-500/50',
    btn: 'bg-amber-500 hover:bg-amber-600',
    link: 'text-amber-400',
    linkHover: 'hover:text-amber-400',
    mesh: ['#000000', '#1a1505', '#3d3210', '#E8C547'],
    // CLAT theme (globals.css .theme-clat): Inter and the one CLAT amber.
    root: 'theme-clat',
    font: "'Inter', system-ui, sans-serif",
    home: '/clat',
    signinText: 'Sign in to continue your exam preparation',
    signupText: 'Create an account to take your first CLAT exam',
  },
  workspace: {
    Icon: Mic,
    iconBox: 'bg-sky-500/20 text-sky-400',
    ring: 'focus-visible:ring-sky-500/50',
    btn: 'bg-sky-500 hover:bg-sky-600',
    link: 'text-sky-400',
    linkHover: 'hover:text-sky-400',
    mesh: ['#000000', '#00131f', '#06324d', '#38bdf8'],
    // Same sans as the workspace pages.
    root: '',
    font: "var(--font-workspace-sans), 'Inter', system-ui, sans-serif",
    home: '/',
    signinText: 'Sign in to your VOXAM workspace',
    signupText: 'Create your VOXAM workspace account',
  },
} as const

export default function LoginPage() {
  return (
    <Suspense fallback={
      <div className="min-h-screen flex items-center justify-center bg-black">
        <Loader2 className="h-8 w-8 animate-spin text-amber-500" />
      </div>
    }>
      <LoginPageContent />
    </Suspense>
  )
}

function LoginPageContent() {
  const router = useRouter()
  const searchParams = useSearchParams()
  const nextUrl = searchParams.get('next')
  const authError = searchParams.get('error')
  const [loading, setLoading] = useState(false)
  const [googleLoading, setGoogleLoading] = useState(false)
  const [mode, setMode] = useState<AuthMode>('signin')
  const [showPassword, setShowPassword] = useState(false)
  const [host, setHost] = useState('')
  useEffect(() => {
    setHost(window.location.host)
  }, [])
  const theme = postLoginPath(nextUrl, host).startsWith('/clat') ? THEMES.clat : THEMES.workspace

  const signinForm = useForm<LoginInput>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: '', password: '' },
  })

  const signupForm = useForm<RegisterInput>({
    resolver: zodResolver(registerSchema),
    defaultValues: { name: '', email: '', password: '' },
  })

  useEffect(() => {
    if (authError === 'oauth') {
      toast.error('Sign-in did not complete', { description: 'Please try again.' })
    }
  }, [authError])

  // Access active form's errors (both types share email/password)
  const activeErrors = mode === 'signin' ? signinForm.formState.errors : signupForm.formState.errors

  const handleGoogleLogin = async () => {
    setGoogleLoading(true)
    const supabase = createClient()

    // Where to land after sign-in: a same-site ?next, else this host's
    // product home. Supabase OAuth drops query params, so park it in a cookie;
    // the callback validates it again.
    const callbackNext = postLoginPath(nextUrl, location.host)
    document.cookie = `auth_next=${encodeURIComponent(callbackNext)};path=/;max-age=600;SameSite=Lax`

    const { error } = await supabase.auth.signInWithOAuth({
      provider: 'google',
      options: {
        redirectTo: `${location.origin}/auth/callback`,
      },
    })

    if (error) {
      console.error('Login error:', error.message)
      toast.error('Failed to sign in with Google')
      setGoogleLoading(false)
    }
  }

  const handleEmailAuth = async (data: LoginInput | RegisterInput) => {
    setLoading(true)

    const supabase = createClient()

    try {
      if (mode === 'signup') {
        const { name, email, password } = data as RegisterInput
        const signupNext = postLoginPath(nextUrl, location.host)
        const nextParam = `?next=${encodeURIComponent(signupNext)}`

        const { error } = await supabase.auth.signUp({
          email,
          password,
          options: {
            data: { name },
            emailRedirectTo: `${location.origin}/auth/callback${nextParam}`,
          },
        })

        if (error) throw error

        toast.success('Check your email', {
          description: 'We sent you a confirmation link to verify your account.',
        })
      } else {
        const { email, password } = data as LoginInput
        const { error } = await supabase.auth.signInWithPassword({
          email,
          password,
        })

        if (error) throw error

        // Server side: create the User row and this product's trial if
        // missing, and get back a validated destination.
        const { next } = await finishPasswordSignIn(nextUrl)
        toast.success('Signed in')
        router.push(next)
        router.refresh()
      }
    } catch (error) {
      console.error('Auth error:', error)
      toast.error(mode === 'signup' ? 'Failed to sign up' : 'Failed to sign in', {
        description: error instanceof Error ? error.message : 'Please try again',
      })
    } finally {
      setLoading(false)
    }
  }

  const switchMode = (newMode: AuthMode) => {
    setMode(newMode)
    signinForm.reset()
    signupForm.reset()
  }

  return (
    <div
      className={cn('flex min-h-screen flex-col items-center justify-center bg-black text-white p-4 overflow-hidden', theme.root)}
      style={{ fontFamily: theme.font }}
    >
      <MeshGradientBg
        colors={[...theme.mesh]}
        speed={0.3}
        distortion={0.6}
        swirl={0.5}
        veilClassName="bg-black/30"
      />

      <Link
        href={theme.home}
        className="absolute left-4 top-4 flex items-center text-sm font-medium text-white/50 hover:text-white md:left-8 md:top-8 z-10"
      >
        <ArrowLeft className="mr-2 h-4 w-4" />
        Back to Home
      </Link>

      <Card className="relative z-10 w-full max-w-md border-white/10 bg-white/5 shadow-xl backdrop-blur-sm">
        <CardHeader className="space-y-1 text-center">
          <div className={cn('mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-xl', theme.iconBox)}>
            <theme.Icon className="h-6 w-6" />
          </div>
          <CardTitle className="text-2xl font-semibold tracking-tight text-white">
            {mode === 'signin' ? 'Welcome back' : 'Create an account'}
          </CardTitle>
          <CardDescription className="text-white/50">
            {mode === 'signin'
              ? theme.signinText
              : theme.signupText
            }
          </CardDescription>
        </CardHeader>

        <CardContent className="grid gap-4">
          {/* Google Sign In */}
          <Button
            variant="outline"
            className="relative h-12 w-full border-white/20 bg-white/5 hover:bg-white/10 text-white"
            onClick={handleGoogleLogin}
            disabled={googleLoading || loading}
          >
            {googleLoading ? (
              <div className="flex items-center gap-2">
                <div className="h-4 w-4 animate-spin rounded-full border-2 border-primary border-t-transparent"></div>
                <span>Connecting...</span>
              </div>
            ) : (
              <div className="flex items-center justify-center gap-3">
                <svg className="h-5 w-5" viewBox="0 0 24 24">
                  <path
                    d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                    fill="#4285F4"
                  />
                  <path
                    d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                    fill="#34A853"
                  />
                  <path
                    d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
                    fill="#FBBC05"
                  />
                  <path
                    d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
                    fill="#EA4335"
                  />
                </svg>
                <span className="text-base font-medium">Continue with Google</span>
              </div>
            )}
          </Button>

          <div className="relative">
            <div className="absolute inset-0 flex items-center">
              <Separator className="bg-white/10" />
            </div>
            <div className="relative flex justify-center text-xs uppercase">
              <span className="bg-transparent px-2 text-white/40">
                Or continue with email
              </span>
            </div>
          </div>

          {/* Email/Password Form */}
          <form onSubmit={mode === 'signin' ? signinForm.handleSubmit(handleEmailAuth) : signupForm.handleSubmit(handleEmailAuth)} className="space-y-4">
            {mode === 'signup' && (
              <div className="space-y-2">
                <Label htmlFor="name" className="text-white/70">Name</Label>
                <Input
                  id="name"
                  type="text"
                  placeholder="Your name"
                  disabled={loading}
                  {...signupForm.register('name')}
                  aria-invalid={!!signupForm.formState.errors.name}
                  className={cn(
                    'border-white/10 bg-white/5 text-white placeholder:text-white/30',
                    theme.ring,
                    signupForm.formState.errors.name && 'border-red-500 focus-visible:ring-red-500'
                  )}
                />
                {signupForm.formState.errors.name && (
                  <p className="text-xs text-red-400">
                    {signupForm.formState.errors.name.message}
                  </p>
                )}
              </div>
            )}

            <div className="space-y-2">
              <Label htmlFor="email" className="text-white/70">Email</Label>
              <div className="relative">
                <Mail className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-white/30" />
                <Input
                  id="email"
                  type="email"
                  placeholder="you@example.com"
                  className={cn(
                    'pl-10 border-white/10 bg-white/5 text-white placeholder:text-white/30',
                    theme.ring,
                    activeErrors.email && 'border-red-500 focus-visible:ring-red-500'
                  )}
                  disabled={loading}
                  {...(mode === 'signin' ? signinForm.register('email') : signupForm.register('email'))}
                  aria-invalid={!!activeErrors.email}
                />
              </div>
              {activeErrors.email && (
                <p className="text-xs text-red-400">{activeErrors.email.message}</p>
              )}
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <Label htmlFor="password" className="text-white/70">Password</Label>
                {mode === 'signin' && (
                  <Link
                    href="/forgot-password"
                    className={cn('text-xs hover:underline', theme.link)}
                  >
                    Forgot password?
                  </Link>
                )}
              </div>
              <div className="relative">
                <Lock className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-white/30" />
                <Input
                  id="password"
                  type={showPassword ? 'text' : 'password'}
                  placeholder="Enter your password"
                  className={cn(
                    'pl-10 pr-10 border-white/10 bg-white/5 text-white placeholder:text-white/30',
                    theme.ring,
                    activeErrors.password && 'border-red-500 focus-visible:ring-red-500'
                  )}
                  disabled={loading}
                  {...(mode === 'signin' ? signinForm.register('password') : signupForm.register('password'))}
                  aria-invalid={!!activeErrors.password}
                />
                <button
                  type="button"
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-white/30 hover:text-white"
                  onClick={() => setShowPassword(!showPassword)}
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
              {activeErrors.password && (
                <p className="text-xs text-red-400">{activeErrors.password.message}</p>
              )}
            </div>

            <Button
              type="submit"
              className={cn('w-full h-11 text-black font-semibold', theme.btn)}
              disabled={loading || googleLoading}
            >
              {loading ? (
                <div className="flex items-center gap-2">
                  <div className="h-4 w-4 animate-spin rounded-full border-2 border-white border-t-transparent"></div>
                  <span>{mode === 'signin' ? 'Signing in...' : 'Creating account...'}</span>
                </div>
              ) : (
                mode === 'signin' ? 'Sign In' : 'Create Account'
              )}
            </Button>
          </form>

          {/* Toggle Mode */}
          <p className="text-center text-sm text-white/40">
            {mode === 'signin' ? (
              <>
                Don&apos;t have an account?{' '}
                <button
                  type="button"
                  className={cn('hover:underline font-medium', theme.link)}
                  onClick={() => switchMode('signup')}
                >
                  Sign up
                </button>
              </>
            ) : (
              <>
                Already have an account?{' '}
                <button
                  type="button"
                  className={cn('hover:underline font-medium', theme.link)}
                  onClick={() => switchMode('signin')}
                >
                  Sign in
                </button>
              </>
            )}
          </p>
        </CardContent>

        <CardFooter className="flex flex-col gap-2 text-center text-xs text-white/30">
          <p>
            By continuing, you agree to our{" "}
            <Link href="/terms" className={cn('underline', theme.linkHover)}>
              Terms of Service
            </Link>{" "}
            and{" "}
            <Link href="/privacy" className={cn('underline', theme.linkHover)}>
              Privacy Policy
            </Link>
            .
          </p>
        </CardFooter>
      </Card>
    </div>
  )
}
