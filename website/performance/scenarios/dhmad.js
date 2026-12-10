import { request } from './http.js';

export function dhmad(origin, finance) {
  request(origin, '/api/v1/payments/provider/status', 'dhmad', {
    headers: { Cookie: finance.cookies },
    valid: (res) =>
      res.json('enabled') === false &&
      res.json('realPayoutsEnabled') === false &&
      res.json('provider') === 'mock',
  });
}
