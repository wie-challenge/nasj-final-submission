import exec from 'k6/execution';
import { request } from './http.js';

const json = (res) => {
  try {
    return res.json();
  } catch {
    return null;
  }
};

export function commercialReads(origin) {
  request(origin, '/api/v1/commerce/workspace', 'commercial', {
    valid: (res) => Array.isArray(res.json('buyerOrganizations')),
  });
  request(origin, '/api/v1/commerce/catalog', 'commercial', {
    valid: (res) => res.json('provenance') === 'SYNTHETIC' && Array.isArray(res.json('categories')),
  });
}

export function quotationJourney(origin, fixture, buyer, operator, finance, iteration) {
  const deliveryAt = '2027-01-15T12:00:00.000Z';
  const key = `performance-rfq-${exec.vu.idInTest}-${iteration}`;
  const created = request(origin, '/api/v1/commerce/rfqs', 'commercial', {
    method: 'POST',
    data: {
      buyerOrganizationId: fixture.resources.buyerOrganizationIds[(exec.vu.idInTest - 1) % 3],
      operatorOrganizationId: fixture.resources.operatorOrganizationId,
      craftSkillId: fixture.resources.craftSkillId,
      title: `Synthetic qualification ${key}`,
      specification: 'A synthetic handwoven qualification sample for a disposable load test.',
      designRequirements: 'Use the synthetic baseline pattern and no customer supplied materials.',
      quantity: 1,
      deliveryAt,
      deliveryLocation: 'Synthetic qualification warehouse',
      provenance: 'SYNTHETIC',
    },
    headers: {
      Cookie: buyer.cookies,
      'X-CSRF-Token': buyer.csrf,
      Origin: fixture.web,
      'Idempotency-Key': key,
    },
    status: 201,
    businessOperation: true,
    operation: 'quotation',
    valid: (res) => Boolean(json(res)?.id),
  });
  if (!created) return;
  const id = created.json('id');
  const actions = [
    { session: buyer, next: 'SUBMITTED', version: 1 },
    { session: operator, next: 'UNDER_REVIEW', version: 2 },
    {
      session: finance,
      next: 'QUOTED',
      version: 3,
      quoteTnd: '1.250',
      quoteExpiresAt: '2027-01-13T12:00:00.000Z',
    },
    { session: buyer, next: 'ACCEPTED', version: 4 },
  ];
  for (let index = 0; index < actions.length; index++) {
    const action = actions[index];
    const response = request(origin, `/api/v1/commerce/rfqs/${id}/actions`, 'commercial', {
      method: 'POST',
      data:
        action.next === 'QUOTED'
          ? {
              next: action.next,
              version: action.version,
              quoteTnd: action.quoteTnd,
              quoteExpiresAt: action.quoteExpiresAt,
            }
          : { next: action.next, version: action.version },
      headers: {
        Cookie: action.session.cookies,
        'X-CSRF-Token': action.session.csrf,
        Origin: fixture.web,
        'Idempotency-Key': `${key}-action-${index}`,
      },
      status: 201,
      businessOperation: true,
      operation: 'quotation',
      valid: (res) => Boolean(json(res)?.id),
    });
    if (!response) return;
  }
}

export function capacityJourney(origin, fixture, operator, artisan, iteration) {
  const key = `performance-offer-${exec.vu.idInTest}-${iteration}`;
  const created = request(origin, '/api/v1/commerce/offers', 'commercial', {
    method: 'POST',
    data: {
      orderId: fixture.resources.offerWorkOrderId,
      capacityDeclarationId: fixture.resources.offerWorkCapacityDeclarationId,
      quantity: 1,
      unitPayTnd: '1.000',
      estimatedHours: '2 synthetic hours',
      expiresAt: '2027-01-14T12:00:00.000Z',
      materials: 'Synthetic qualification material only',
      reworkTerms: 'New synthetic agreement required for rework.',
      paymentConditions: 'No financial transaction is initiated by this qualification.',
      provenance: 'SYNTHETIC',
    },
    headers: {
      Cookie: operator.cookies,
      'X-CSRF-Token': operator.csrf,
      Origin: fixture.web,
      'Idempotency-Key': key,
    },
    status: 201,
    businessOperation: true,
    operation: 'capacity_reservation',
    valid: (res) => Boolean(json(res)?.id),
  });
  if (!created) return;
  request(origin, `/api/v1/commerce/offers/${created.json('id')}/actions`, 'commercial', {
    method: 'POST',
    data: {
      next: 'ACCEPTED',
      version: 1,
      reviewLanguage: 'en',
      sourceTermsLanguage: 'en',
      acknowledgeOriginalTerms: true,
    },
    headers: {
      Cookie: artisan.cookies,
      'X-CSRF-Token': artisan.csrf,
      Origin: fixture.web,
      'Idempotency-Key': `${key}-accept`,
    },
    status: 201,
    businessOperation: true,
    operation: 'capacity_reservation',
    valid: (res) => Boolean(json(res)?.id),
  });
}
