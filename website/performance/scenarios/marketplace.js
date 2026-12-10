import exec from 'k6/execution';
import { request } from './http.js';

export function marketplace(origin, session, fixture, buyerOrganizationIndex, iteration) {
  request(origin, '/api/v1/market/products?q=Performance', 'marketplace', {
    valid: (res) => res.json().some((product) => product.name === 'Performance woven basket'),
  });
  const products = fixture.resources.approvedProducts;
  if (!products.length) throw new Error('Marketplace fixture has no approved products');
  const sharedProduct = __ENV.PERF_MARKETPLACE_SHARED_PRODUCT === 'yes';
  const product = sharedProduct
    ? products[0]
    : products[(buyerOrganizationIndex + iteration) % products.length];
  const productId = product.id;
  const headers = {
    Cookie: session.cookies,
    'X-CSRF-Token': session.csrf,
    Origin: fixture.web,
  };
  const key = `performance-market-${exec.vu.idInTest}-${iteration}`;
  const cart = request(origin, `/api/v1/market/cart/${productId}`, 'marketplace', {
    method: 'PUT',
    data: { quantity: product.minQuantity },
    headers,
    businessOperation: true,
    operation: 'market_cart',
    valid: (res) => Boolean(res.json()),
  });
  if (!cart) return;
  const checkout = () =>
    request(origin, '/api/v1/market/cart/checkout', 'marketplace', {
      method: 'POST',
      data: { note: 'Synthetic performance qualification checkout' },
      headers: { ...headers, 'Idempotency-Key': key },
      status: 201,
      businessOperation: true,
      operation: 'checkout',
      expectedConflict: 409,
      valid: (res) =>
        res.status === 409 ? res.json('code') === 'CART_EMPTY' : Boolean(res.json()),
    });
  const first = checkout();
  if (first && first.status < 400) {
    request(origin, '/api/v1/market/cart/checkout', 'marketplace', {
      method: 'POST',
      data: { note: 'Synthetic performance qualification checkout' },
      headers: { ...headers, 'Idempotency-Key': key },
      status: 201,
      operation: 'checkout_replay',
      valid: (res) => JSON.stringify(res.json()) === JSON.stringify(first.json()),
    });
  }
}
