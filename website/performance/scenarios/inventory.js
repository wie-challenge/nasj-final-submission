import exec from 'k6/execution';
import { request } from './http.js';

export function inventoryJourney(origin, fixture, operator) {
  const headers = {
    Cookie: operator.cookies,
    'X-CSRF-Token': operator.csrf,
    Origin: fixture.web,
  };
  const key = `perf-inventory-${exec.vu.idInTest}-${exec.vu.iterationInScenario}`;
  const reservation = request(
    origin,
    `/api/v1/inventory/lots/${fixture.resources.inventoryWorkLotId}/reservations`,
    'inventory',
    {
      method: 'POST',
      data: {
        batchId: fixture.resources.inventoryWorkBatchId,
        quantityMilli: '1000',
        unit: 'METERS',
        reason: 'Synthetic performance inventory allocation',
      },
      headers: { ...headers, 'Idempotency-Key': key },
      status: 201,
      businessOperation: true,
      operation: 'inventory_reservation',
      valid: (res) => Boolean(res.json('id')),
    },
  );
  if (!reservation) return;
  request(origin, `/api/v1/inventory/reservations/${reservation.json('id')}/release`, 'inventory', {
    method: 'POST',
    data: { reason: 'Release synthetic performance allocation after measured operation' },
    headers: { ...headers, 'Idempotency-Key': `${key}-release` },
    status: 201,
    businessOperation: true,
    operation: 'inventory_release',
    valid: (res) => Boolean(res.json('id')),
  });
}
