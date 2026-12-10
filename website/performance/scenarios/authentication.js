import http from 'k6/http';
import { request } from './http.js';

export function signIn(origin, { email, password }) {
  const session = request(origin, '/api/auth/sign-in/email', 'authentication', {
    method: 'POST',
    data: { email, password },
    valid: (res) =>
      res.json('ok') === true &&
      Object.keys(http.cookieJar().cookiesForURL(origin)).some((name) =>
        name.endsWith('nasj.session_token'),
      ),
  });
  if (!session) return null;
  const profile = request(origin, '/api/v1/me', 'authentication', {
    valid: (res) => res.json('user.email') === email && typeof res.json('csrfToken') === 'string',
  });
  if (!profile) return null;
  const cookies = Object.entries(http.cookieJar().cookiesForURL(origin))
    .map(([name, values]) => `${name}=${values[0]}`)
    .join('; ');
  return { csrf: profile.json('csrfToken'), cookies };
}
