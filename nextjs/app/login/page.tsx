'use client'

import { createClient } from '@/lib/supabase/client'
import { Suspense, useState } from 'react'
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

type AuthMode = 'signin' | 'signup'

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
  const [loading, setLoading] = useState(false)
  const [googleLoading, setGoogleLoading] = useState(false)
  const [mode, setMode] = useState<AuthMode>('signin')
  const [showPassword, setShowPassword] = useState(false)

  const signinForm = useForm<LoginInput>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: '', password: '' },
  })

  const signupForm = useForm<RegisterInput>({
    resolver: zodResolver(registerSchema),
    defaultValues: { name: '', email: '', password: '' },
  })

  // Access active form's errors (both types share email/password)
  const activeErrors = mode === 'signin' ? signinForm.formState.errors : signupForm.formState.errors

  const handleGoogleLogin = async () => {
    setGoogleLoading(true)
    const supabase = createClient()

    // Redirect: explicit ?next param > CLAT subdomain detection > default
    const isClat = typeof window !== 'undefined' && location.hostname === 'clat.voxam.in'
    const callbackNext = nextUrl || (isClat ? '/clat/pre-exam' : null)

    // Store next destination in cookie - Supabase OAuth drops query params
    if (callbackNext) {
      document.cookie = `auth_next=${callbackNext};path=/;max-age=600;SameSite=Lax`
    }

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
        const isClat = typeof window !== 'undefined' && location.hostname === 'clat.voxam.in'
        const signupNext = nextUrl || (isClat ? '/clat/pre-exam' : null)
        const nextParam = signupNext ? `?next=${signupNext}` : ''

        const { error } = await supabase.auth.signUp({
          email,
          password,
          options: {
            data: { name },
            emailRedirectTo: `${location.origin}/auth/callback${nextParam}`,
          },
        })

        if (error) throw error

        toast.success('Check your email!', {
          description: 'We sent you a confirmation link to verify your account.',
        })
      } else {
        const { email, password } = data as LoginInput
        const { error } = await supabase.auth.signInWithPassword({
          email,
          password,
        })

        if (error) throw error

        toast.success('Welcome back!')
        const isClat = typeof window !== 'undefined' && location.hostname === 'clat.voxam.in'
        router.push(nextUrl || (isClat ? '/clat/pre-exam' : '/coming-soon'))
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
    <div className="flex min-h-screen flex-col items-center justify-center bg-black text-white p-4 overflow-hidden">
      <MeshGradientBg
        colors={["#000000", "#1a0f00", "#3d2200", "#f59e0b"]}
        speed={0.3}
        distortion={0.6}
        swirl={0.5}
        veilClassName="bg-black/30"
      />

      <Link
        href="/"
        className="absolute left-4 top-4 flex items-center text-sm font-medium text-white/50 hover:text-white md:left-8 md:top-8 z-10"
      >
        <ArrowLeft className="mr-2 h-4 w-4" />
        Back to Home
      </Link>

      <Card className="relative z-10 w-full max-w-md border-white/10 bg-white/5 shadow-xl backdrop-blur-sm">
        <CardHeader className="space-y-1 text-center">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-amber-500/20 text-amber-400">
            <Scale className="h-6 w-6" />
          </div>
          <CardTitle className="text-2xl font-bold text-white">
            {mode === 'signin' ? 'Welcome back' : 'Create an account'}
          </CardTitle>
          <CardDescription className="text-white/50">
            {mode === 'signin'
              ? 'Sign in to continue your exam preparation'
              : 'Start your AI-powered exam preparation'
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
                    'border-white/10 bg-white/5 text-white placeholder:text-white/30 focus-visible:ring-amber-500/50',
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
                    'pl-10 border-white/10 bg-white/5 text-white placeholder:text-white/30 focus-visible:ring-amber-500/50',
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
                    className="text-xs text-amber-400 hover:underline"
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
                    'pl-10 pr-10 border-white/10 bg-white/5 text-white placeholder:text-white/30 focus-visible:ring-amber-500/50',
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
              className="w-full h-11 bg-amber-500 hover:bg-amber-600 text-black font-semibold"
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
                  className="text-amber-400 hover:underline font-medium"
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
                  className="text-amber-400 hover:underline font-medium"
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
            <Link href="/terms" className="underline hover:text-amber-400">
              Terms of Service
            </Link>{" "}
            and{" "}
            <Link href="/privacy" className="underline hover:text-amber-400">
              Privacy Policy
            </Link>
            .
          </p>
        </CardFooter>
      </Card>
    </div>
  )
}
