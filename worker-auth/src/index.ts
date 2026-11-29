// Notice Explore — Auth Worker
//
// One job: make the iOS sign-in prompt say something a person recognises.
//
// When Google sign-in starts, iOS shows a system prompt naming the domain the
// browser sheet is about to open. Opening Supabase directly makes it read:
//
//     "Notice Explore" Wants to Use "sadqtzcszgfbzztdwsco.supabase.co" to Sign In
//
// which looks like a phishing attempt to anyone who reads it. iOS takes that
// string from the host of the URL handed to ASWebAuthenticationSession and
// from nothing else — not from the page that eventually loads. So pointing the
// app at this Worker makes the prompt read "auth.noticeexplore.app", and a 302
// sends the browser on to Supabase before anything renders.
//
// That is the entire feature. It changes nothing about the sign-in itself:
// Google's callback still lands on the Supabase domain registered in the Google
// console, the PKCE code is still exchanged on the device against a verifier
// that never left it, and this Worker never sees a token, a code, or a
// password. It sees one opening request that carries no secret at all.
//
// Deploy:  cd worker-auth && npx wrangler deploy
//
// Separate from worker/ on purpose. That Worker holds the Anthropic and Google
// API keys and the rate limiter; this one holds nothing. Keeping them apart
// means a bad deploy of either cannot take the other down, and sign-in does not
// depend on the itinerary API being healthy.

export interface Env {
  /** Where to send the browser on to. Set in wrangler.toml — not a secret. */
  SUPABASE_URL: string;
}

/**
 * Paths this Worker will forward.
 *
 * The redirect target is hardcoded, so there is no open-redirect to abuse here
 * regardless of path. This list exists so that a request for anything other
 * than the sign-in endpoints gets an honest 404 rather than being quietly
 * bounced to Supabase, which would make a typo look like it worked.
 */
const FORWARDED_PREFIX = '/auth/v1/';

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);

    // Someone has typed the bare hostname into a browser. Say what this is
    // rather than returning a bare error, and send them somewhere useful.
    if (url.pathname === '/' || url.pathname === '') {
      return Response.redirect('https://noticeexplore.app/', 302);
    }

    if (!url.pathname.startsWith(FORWARDED_PREFIX)) {
      return new Response(
        'Not found. This host only forwards sign-in requests.\n',
        { status: 404, headers: { 'content-type': 'text/plain; charset=utf-8' } },
      );
    }

    if (!env.SUPABASE_URL) {
      // Misconfiguration, not a user error. Fail loudly and visibly rather
      // than redirecting somewhere wrong.
      return new Response(
        'Auth is misconfigured: SUPABASE_URL is not set on this Worker.\n',
        { status: 500, headers: { 'content-type': 'text/plain; charset=utf-8' } },
      );
    }

    // Path and query are passed through untouched. The query carries the PKCE
    // challenge and the app's redirect target, and Supabase needs both exactly
    // as the client built them.
    const target = new URL(env.SUPABASE_URL);
    target.pathname = url.pathname;
    target.search = url.search;

    // 302 and not 301. A 301 is cached by the browser indefinitely, so if this
    // ever needs to point somewhere else, every device that had signed in once
    // would keep using the old target until its cache was cleared.
    return Response.redirect(target.toString(), 302);
  },
} satisfies ExportedHandler<Env>;
