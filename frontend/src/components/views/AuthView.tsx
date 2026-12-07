import React, { useState } from 'react'
import { Atom } from 'lucide-react'
import { isSupabaseFrontendConfigured, supabase } from '../../lib/supabase'

export const AuthView: React.FC = () => {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [mode, setMode] = useState<'signin' | 'signup' | 'reset'>('signin')
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!supabase) return
    setError(null)
    setMessage(null)
    setLoading(true)
    try {
      if (mode === 'signin') {
        const { error: err } = await supabase.auth.signInWithPassword({ email, password })
        if (err) setError(err.message)
      } else if (mode === 'signup') {
        const { error: err } = await supabase.auth.signUp({ email, password })
        if (err) setError(err.message)
        else setMessage('Account created. Check your email if confirmation is required by your Supabase Auth settings.')
      } else {
        const { error: err } = await supabase.auth.resetPasswordForEmail(email)
        if (err) setError(err.message)
        else setMessage('Password reset email dispatched if the account exists.')
      }
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-950 p-6">
      <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-8 shadow-2xl">
        <div className="mb-6 flex items-center gap-3">
          <div className="rounded-xl bg-cyan-500/15 p-3 text-cyan-400">
            <Atom className="h-7 w-7" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-white">PreDock AI</h1>
            <p className="text-xs text-slate-400">Structure-Based Molecular Docking Platform</p>
          </div>
        </div>

        {!isSupabaseFrontendConfigured ? (
          <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-200">
            <p className="font-semibold">Supabase environment variables not configured</p>
            <p className="mt-1 text-xs text-amber-100/80">
              Set <code>VITE_SUPABASE_URL</code> and <code>VITE_SUPABASE_ANON_KEY</code> in{' '}
              <code>frontend/.env.local</code> using your existing Supabase project credentials, then restart Vite.
            </p>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="flex gap-1 rounded-lg bg-slate-950 p-1 text-xs">
              <button
                type="button"
                onClick={() => setMode('signin')}
                className={`flex-1 rounded-md py-2 font-medium ${mode === 'signin' ? 'bg-cyan-600 text-white' : 'text-slate-400'}`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => setMode('signup')}
                className={`flex-1 rounded-md py-2 font-medium ${mode === 'signup' ? 'bg-cyan-600 text-white' : 'text-slate-400'}`}
              >
                Create Account
              </button>
              <button
                type="button"
                onClick={() => setMode('reset')}
                className={`flex-1 rounded-md py-2 font-medium ${mode === 'reset' ? 'bg-cyan-600 text-white' : 'text-slate-400'}`}
              >
                Reset
              </button>
            </div>

            {error && <div className="rounded border border-rose-500/40 bg-rose-500/10 p-2.5 text-xs text-rose-200">{error}</div>}
            {message && <div className="rounded border border-emerald-500/40 bg-emerald-500/10 p-2.5 text-xs text-emerald-200">{message}</div>}

            <div>
              <label className="mb-1 block text-xs text-slate-400">Researcher Email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>

            {mode !== 'reset' && (
              <div>
                <label className="mb-1 block text-xs text-slate-400">Password</label>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-lg bg-cyan-600 py-2.5 text-sm font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
            >
              {loading
                ? 'Authenticating...'
                : mode === 'signin'
                  ? 'Sign In with Supabase Auth'
                  : mode === 'signup'
                    ? 'Register Account'
                    : 'Send Password Reset Email'}
            </button>
          </form>
        )}
      </div>
    </div>
  )
}
