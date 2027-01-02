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
