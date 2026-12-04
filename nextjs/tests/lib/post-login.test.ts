import { describe, it, expect } from 'vitest'
import { safeNextPath, postLoginPath, POST_LOGIN_HOME } from '@/lib/auth/post-login'

describe('safeNextPath', () => {
  it('keeps same-site paths with query and hash', () => {
    expect(safeNextPath('/clat/daily')).toBe('/clat/daily')
    expect(safeNextPath('/workspace/chat?thread=1#m')).toBe('/workspace/chat?thread=1#m')
  })

  it.each([
    'https://evil.example',
    '//evil.example/path',
    '/\\evil.example',
    '/\t/evil.example',
    '/x\ny',
    'javascript:alert(1)',
    'clat/daily',
    '',
    '/login',
    '/auth/callback',
  ])('rejects %j', (raw) => {
    expect(safeNextPath(raw)).toBeNull()
  })
})

describe('postLoginPath', () => {
  it('uses a safe next as is', () => {
    expect(postLoginPath('/clat/mock', 'localhost:3000')).toBe('/clat/mock')
  })

  it('falls back to the product home for the host', () => {
    expect(postLoginPath(null, 'clat.voxam.in')).toBe(POST_LOGIN_HOME.CLAT)
    expect(postLoginPath('//evil.example', 'clat.voxam.in')).toBe(POST_LOGIN_HOME.CLAT)
    expect(postLoginPath(null, 'localhost:3000')).toBe(POST_LOGIN_HOME.WORKSPACE)
    expect(postLoginPath('https://evil.example', 'www.voxam.in')).toBe(POST_LOGIN_HOME.WORKSPACE)
  })
})
