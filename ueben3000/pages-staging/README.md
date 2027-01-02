# Practice room static Pages migration — local preview only

This **does not deploy to Pages** or change the current choir website. It is an
isolated build of the existing generic home, harmony, rhythm and melody code
under the intended `/singen3000/practiceroom/` subpath. No private scores,
embedded audio, authentication session/decryption keys, model weights, user
records, or passwords are included. The omitted choir logo/photo and backend
settings are deliberate placeholders; the local library route explains that
it is unavailable and never collects credentials. Existing live access is
unchanged. This is not a decision to make the existing gated exercises public.

Run `node build_preview.mjs /tmp/new-preview-directory` from this folder; the
output must be a new disposable directory. Serve the containing local directory
with an HTTP server for local testing. No deployment script is provided. The
build rewrites the existing generic relative navigation, injects only existing
original exercise code and theme, and rejects protected links/session references.
`test_preview.py` verifies the static build and actual Chromium mobile-sized
subpath navigation when `UEBEN_PAGES_BROWSER_TEST=1` is set with Playwright's
local Chromium installed. The dedicated Actions workflow builds/serves locally
only, has read-only repository access, and never uses deployment credentials.

## Protected API boundary (experimental, no actual server yet)

The `PracticeApi` contract illustrates stateless cross-origin HTTPS access from
a static frontend. An explicitly configured exact origin only, short-lived
separate listen and upload capabilities held in memory (not local storage,
URLs or cookies), no redirects/referrer/caching, and role-bound fixed routes.
`test_protected_client.mjs` proves the contract on placeholder synthetic
responses and does not contact the actual rehearsal backend. It rejects the
legacy unlock response with a decryption key rather than carrying legacy
private asset keys across origins. The blank preview deliberately does **not**
instantiate it or allow network connections.

Before building the real frontend/backend bridge:

- Confirm exact production Pages and protected API origins. GitHub Pages
  cannot enforce member access to its static files; no protected source or
  assets go into that build. A backend implementation must enforce password
  checking, rate limiting, CORS allowlist and OPTIONS, capability issuance,
  expiration/revocation, listen/upload roles, private no-store headers and
  source distribution permissions on every read. Test wrong origin and role,
  expiry, revocation, retries and upload access against a real private mock.
- Keep existing protected player in place while the token-only member API,
  reusable player and protected media transfer are implemented and acceptance
  tested. The user may choose a deliberate top-level transition to the current
  protected library from the new static exercises if desired; do not silently
  remove authentication or shift live navigation. No actual backend URL or
  account password is a placeholder for a production deployment.
- Do not use the legacy `/unlock` response's global key/file map across public
  Pages. Server-side protected content, existing member and upload permissions,
  actual audio/map hash checks, secure short-lived capability handling, and
  mobile playback all need to pass before enabling the library route.
- Verify exact Verein/Impressum and privacy information and current public
  homepage copy with George before any public redesign. The local exercise
  preview does not publish legal text, personal data or fictitious concerts.

`protected_mock_api.mjs` is an explicit synthetic-only server contract, with
exact CORS origins/preflight, trusted client-id callback, bounded JSON body,
short-lived opaque distinct role capabilities, wrong-role rejection and group
revocation on logout. The test map is not durable production session storage;
real authentication, rate limiting, trusted ingress identity and protected
asset storage still require verified adapters. Eleven Node tests exercise actual
Request/Response and client integration, including server-side token expiry,
revocation, rate cap, strict input and role checks. `browser_cors_fixture.mjs`
is a localhost-only two-origin HTTP mock with original placeholder catalogue;
`test_cors_browser.py` exercises actual Playwright CORS, visible password toggle,
member vs upload, login/logout, no tokens in URL or Web Storage, and rejection
from an unapproved frontend origin. No real account/password is used.


## Protected library interface (separate local-only build)

`node build_protected_library.mjs NEW_DIR http://127.0.0.1:PORT` builds an
isolated static library against the synthetic backend fixture only (not the
blank generic preview and never the actual site). It uses the approved
generic rehearsal-player controls via the existing `member-base.html`,
sing/mixer/mobile/theme builders, and the same exact server metadata
validator. Runtime player data is bound to the selected catalogue identity;
titles are rendered as text and all template fields escaped by context. No
score, stem, password, token, or global unwrap key is embedded in the build.
The player is a trusted same-origin frame with a separate restrictive CSP;
the parent never transfers a session or password into it. Offline export is
removed in this prototype, pending rights/deployment policy. Lock/expiry
removes the frame, stops audio and mic where instantiated, resets pending
requests, clears the catalogue/search/upload input and memory-only role.
Only authenticated upload role exposes PDF intake. Password visibility
resets on submit. Bounded streamed JSON and stale authorization responses
cannot reopen a locked session or invalidate a newer session.

The original persistent D1/R2 browser hash test remains separate; the new
full-player browser fixture exercises the actual generic UI via two origins
and the original technical one-second sine transport fixture. There are no
real source assets or live backend configuration here. Browser/microphone
acceptance remains separate from real service and owner cutover approval.


## Code-only HTTPS candidate (not deployed)

`node build_practiceroom_candidate.mjs NEW_DIRECTORY EXACT_FRONTEND_HTTPS EXACT_API_HTTPS`
assembles the generic exercise routes and protected library client. The
candidate contains only application HTML/JS: no private music/score bytes,
passwords, decryption keys or machine credentials. The password form is hidden
until the exact approved HTTPS frontend origin is independently checked in the
browser. All backend requests go to the exact pinned origin, no redirects,
cookies or saved token. The generic exercises are static and would be
publicly accessible if released; confirm their intended audience before
any actual Pages change. No DNS, Pages settings, existing player or
site deployment is made by this build.

The hosted candidate defaults to protected-exercise links to the original rehearsal service and, only after successful member unlock, a link to the existing protected recording library. This preserves current access while exact editions/approved packages are migrated. Generic exercise code can be emitted as public static routes only with the explicit `--public-exercises` build option after owner audience approval. No actual publication is made by either build.
