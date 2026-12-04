/**
 * Where to send a user after they sign in.
 *
 * VOXAM has one login page and one account for both products. The product a
 * user lands in comes from the `next` value the link to /login carried (the
 * CLAT landing sends `/clat/...`, the Workspace landing sends `/workspace`).
 * Without a usable `next`, the hostname decides: clat.voxam.in goes to CLAT,
 * everything else to the Workspace.
 *
 * `next` is attacker-controllable (query string, cookie), so it is only
 * honoured when it is a path on this site. Shared by the login page (client)
 * and the OAuth callback (server), so it must not import server-only code.
 */

export const POST_LOGIN_HOME = {
  CLAT: "/clat/pre-exam",
  WORKSPACE: "/workspace/documents",
} as const

export function isClatHost(host: string | null | undefined): boolean {
  return (host ?? "").toLowerCase().startsWith("clat.voxam.in")
}

const PROBE_ORIGIN = "http://voxam.invalid"

/**
 * Returns `raw` normalised to `path?query#hash` if it is a same-site path,
 * otherwise null. Rejects absolute URLs, protocol-relative `//host`, `/\host`
 * (browsers treat `\` like `/`), and anything with control characters (the URL
 * parser strips tabs and newlines, which would turn `/\t/evil` into `//evil`).
 */
export function safeNextPath(raw: string | null | undefined): string | null {
  if (!raw) return null
  const value = raw.trim()
  if (!value.startsWith("/")) return null
  if (value.startsWith("//")) return null
  if (/[\u0000-\u001f\u007f\\]/.test(value)) return null

  let url: URL
  try {
    url = new URL(value, PROBE_ORIGIN)
  } catch {
    return null
  }
  if (url.origin !== PROBE_ORIGIN) return null
  // Never bounce back into the auth pages themselves.
  if (url.pathname === "/login" || url.pathname.startsWith("/auth/")) return null
  return `${url.pathname}${url.search}${url.hash}`
}

/** The page to open after sign-in: a safe `next`, else the product home. */
export function postLoginPath(
  rawNext: string | null | undefined,
  host: string | null | undefined,
): string {
  return (
    safeNextPath(rawNext) ??
    (isClatHost(host) ? POST_LOGIN_HOME.CLAT : POST_LOGIN_HOME.WORKSPACE)
  )
}
