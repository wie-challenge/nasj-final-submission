import { request } from './http.js';

export function nasouj(origin, session, mode) {
  const timeout = mode === 'timeout';
  request(origin, '/api/v1/assistant/chat', 'nasouj', {
    method: 'POST',
    headers: { Cookie: session.cookies, 'X-CSRF-Token': session.csrf },
    data: { language: 'en', messages: [{ role: 'user', content: 'Explain NASJ product search.' }] },
    status: timeout ? 200 : 503,
    degradation: true,
    valid: (res) => {
      if (!timeout) return res.json('code') === 'ASSISTANT_NOT_CONFIGURED';
      const events = res.body
        .trim()
        .split('\n')
        .map((line) => JSON.parse(line));
      return (
        events.length === 1 && events[0].type === 'error' && events[0].code === 'ASSISTANT_TIMEOUT'
      );
    },
  });
}
