import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import type { PrismaService } from '../../apps/api/src/database/prisma.service.js';
import type { captureMail } from '../../apps/api/test/support.js';

export const presets = {
  small: {
    products: 40,
    artisans: 20,
    historicalOrders: 100,
    quotations: 40,
    capacityReservations: 30,
    materialLots: 25,
    wellnessHistoryDays: 7,
  },
  medium: {
    products: 400,
    artisans: 200,
    historicalOrders: 2_000,
    quotations: 800,
    capacityReservations: 600,
    materialLots: 500,
    wellnessHistoryDays: 30,
  },
  large: {
    products: 4_000,
    artisans: 2_000,
    historicalOrders: 20_000,
    quotations: 8_000,
    capacityReservations: 6_000,
    materialLots: 5_000,
    wellnessHistoryDays: 90,
  },
} as const;

type Preset = keyof typeof presets;
type BusinessRoleFixture =
  | 'BUYER'
  | 'BUYER_REPRESENTATIVE'
  | 'NASJ_OPERATOR'
  | 'FINANCE_MANAGER'
  | 'INVENTORY_LOGISTICS_COORDINATOR'
  | 'ASSOCIATION_COORDINATOR'
  | 'PRODUCTION_MANAGER'
  | 'ARTISAN';

const chunks = <T>(rows: T[], size = 1000) =>
  Array.from({ length: Math.ceil(rows.length / size) }, (_, index) =>
    rows.slice(index * size, (index + 1) * size),
  );

async function insert<T>(rows: T[], create: (data: T[]) => Promise<unknown>) {
  for (const batch of chunks(rows)) await create(batch);
}

function seededHash(seed: string) {
  let value = 2166136261;
  for (const char of seed) value = Math.imul(value ^ char.charCodeAt(0), 16777619);
  return (value >>> 0).toString(16).padStart(8, '0');
}

function historyDate(index: number) {
  return new Date(Date.UTC(2022 + (index % 5), (index * 7) % 12, ((index * 11) % 27) + 1));
}

export async function seed(
  db: PrismaService,
  api: string,
  web: string,
  mail: Awaited<ReturnType<typeof captureMail>>,
  accountCount: number,
  dataset: string,
  seedValue = '20261205',
  artifactDir?: string,
) {
  assert.ok(Object.hasOwn(presets, dataset), 'Unknown performance dataset');
  const scale = presets[dataset as Preset];
  const hash = seededHash(seedValue);
  const id = (kind: string, index: number) => `perf-${hash}-${kind}-${index}`;
  const actorsNeeded = Math.max(accountCount + 4, 7);
  const accounts: { email: string; password: string }[] = [];
  for (let index = 0; index < actorsNeeded; index++) {
    const email = `performance-${hash}-${index}@example.com`;
    const password = randomBytes(24).toString('hex');
    const signup = await fetch(`${api}/api/auth/sign-up/email`, {
      method: 'POST',
      headers: { Origin: web, 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password, name: `Synthetic Performance Actor ${index}` }),
      redirect: 'error',
      signal: AbortSignal.timeout(10000),
    });
    assert.equal(signup.status, 202, 'Synthetic signup');
    const token = await mail.token(email, '/auth/verify-email');
    const verified = await fetch(
      `${api}/api/auth/verify-email?token=${encodeURIComponent(token)}`,
      {
        redirect: 'manual',
        signal: AbortSignal.timeout(10000),
      },
    );
    assert.equal(verified.status, 200, 'Synthetic verification');
    accounts.push({ email, password });
  }
  const users = await db.user.findMany({
    where: { email: { in: accounts.map(({ email }) => email) } },
    orderBy: { email: 'asc' },
  });
  assert.equal(users.length, actorsNeeded);
  const operator = users[0];
  const buyerActors = [users[1], users[2], users[6], ...users.slice(7)];
  const baseOrg = {
    country: 'TN',
    region: 'Synthetic governorate',
    description: 'Disposable synthetic performance fixture',
    contactEmail: 'synthetic@example.invalid',
    representativeName: 'Synthetic representative',
    createdByUserId: operator.id,
    approvalStatus: 'APPROVED' as const,
  };
  const association = await db.organization.create({
    data: {
      ...baseOrg,
      type: 'ASSOCIATION',
      name: `Performance guild ${hash}`,
      slug: `perf-${hash}-guild`,
    },
  });
  const operations = await db.organization.create({
    data: {
      ...baseOrg,
      type: 'INTERNAL',
      name: `Performance operations ${hash}`,
      slug: `perf-${hash}-ops`,
    },
  });
  const artisanOrganization = await db.organization.create({
    data: {
      ...baseOrg,
      type: 'PARTNER_COOPERATIVE',
      name: `Synthetic artisan cooperative ${hash}`,
      slug: `perf-${hash}-artisans`,
    },
  });
  const buyers = await Promise.all(
    Array.from({ length: 3 }, (_, index) =>
      db.organization.create({
        data: {
          ...baseOrg,
          type: 'BUYER_BUSINESS',
          name: `Synthetic buyer ${index + 1}`,
          slug: `perf-${hash}-buyer-${index + 1}`,
        },
      }),
    ),
  );
  const buyerActorsByOrganization = buyers.map(() => [] as typeof buyerActors);
  await db.marketBillingProfile.createMany({
    data: buyers.map((buyer, index) => ({
      id: id('billing', index),
      buyerOrgId: buyer.id,
      legalName: `Synthetic buyer ${index + 1}`,
      taxId: `SYNTHETIC-${hash}-${index + 1}`,
      billingAddress: 'Synthetic billing address',
      shippingAddress: 'Synthetic delivery address',
      contactName: 'Synthetic buyer representative',
      contactPhone: '+21600000000',
      paymentMethod: 'BANK_TRANSFER',
    })),
  });

  const memberRows: { id: string; organizationId: string; userId: string; isManager: boolean }[] =
    [];
  const roleRows: {
    id: string;
    membershipId: string;
    role: BusinessRoleFixture;
    assignedByUserId: string;
  }[] = [];
  const permissionRows: {
    id: string;
    membershipId: string;
    permission: string;
    grantedById: string;
    reason: string;
  }[] = [];
  const addMember = (
    organizationId: string,
    userId: string,
    roles: BusinessRoleFixture[],
    n: number,
  ) => {
    const membershipId = id('member', n);
    memberRows.push({ id: membershipId, organizationId, userId, isManager: n === 0 });
    for (const role of roles)
      roleRows.push({
        id: id(`role-${role.toLowerCase()}`, roleRows.length),
        membershipId,
        role,
        assignedByUserId: operator.id,
      });
    return membershipId;
  };
  addMember(association.id, operator.id, ['ASSOCIATION_COORDINATOR', 'PRODUCTION_MANAGER'], 0);
  const operatorMembershipId = addMember(
    operations.id,
    operator.id,
    ['NASJ_OPERATOR', 'PRODUCTION_MANAGER', 'INVENTORY_LOGISTICS_COORDINATOR'],
    1,
  );
  addMember(operations.id, users[5].id, ['FINANCE_MANAGER'], 2);
  for (const permission of [
    'inventory.stock.read',
    'inventory.stock.register',
    'inventory.stock.reserve',
  ])
    permissionRows.push({
      id: id(`permission-${permission}`, permissionRows.length),
      membershipId: operatorMembershipId,
      permission,
      grantedById: operator.id,
      reason: 'Synthetic performance workload authorization',
    });
  for (const [index, actor] of buyerActors.entries()) {
    const buyerIndex = index % buyers.length;
    buyerActorsByOrganization[buyerIndex].push(actor);
    const membershipId = addMember(
      buyers[buyerIndex].id,
      actor.id,
      ['BUYER', 'BUYER_REPRESENTATIVE'],
      index + 3,
    );
    permissionRows.push(
      {
        id: id('permission-rfq-create', index),
        membershipId,
        permission: 'buyer.rfq.create',
        grantedById: operator.id,
        reason: 'Synthetic performance workload authorization',
      },
      {
        id: id('permission-quotation-approve', index),
        membershipId,
        permission: 'buyer.quotation.approve',
        grantedById: operator.id,
        reason: 'Synthetic performance workload authorization',
      },
    );
  }
  for (const [index, artisan] of [users[3], users[4]].entries())
    addMember(artisanOrganization.id, artisan.id, ['ARTISAN'], 100 + index);
  await insert(memberRows, (data) => db.organizationMember.createMany({ data }));
  await insert(roleRows, (data) => db.membershipRole.createMany({ data }));
  await insert(
    permissionRows.filter((row) => row.membershipId),
    (data) => db.membershipPermission.createMany({ data }),
  );
  await insert(
    buyers.map((buyer) => ({
      id: id('operator-assignment', buyers.indexOf(buyer)),
      operatorId: operator.id,
      organizationId: buyer.id,
      assignedById: operator.id,
    })),
    (data) => db.operatorAssignment.createMany({ data }),
  );

  const skillNames = ['Synthetic weaving', 'Synthetic pottery', 'Synthetic woodworking'];
  const skills = skillNames.map((name, index) => ({
    id: id('craft', index),
    name,
    description: 'Generated for isolated performance qualification',
    category: ['Textiles', 'Ceramics', 'Wood'][index],
  }));
  await insert(skills, (data) => db.craftSkill.createMany({ data }));
  await db.consentRecord.createMany({
    data: [operator.id, users[3].id, users[4].id].map((userId, index) => ({
      id: id('consent', index),
      userId,
      purpose: 'artisan.profile',
      decision: true,
      policyVersion: 'performance-fixture-v1',
      collectionContext: 'synthetic_performance_fixture',
    })),
  });
  const artisanRows = Array.from({ length: scale.artisans }, (_, index) => ({
    id: id('artisan', index),
    userId: index < 2 ? users[index + 3].id : null,
    createdById: operator.id,
    displayName: `Synthetic artisan ${hash}-${index + 1}`,
    region: `Synthetic region ${(index % 8) + 1}`,
    preferredLanguage: ['ar', 'fr', 'en'][index % 3],
    participantStatus: index % 20 === 19 ? 'PAUSED' : 'ACTIVE',
    availabilityStatus: index % 12 === 11 ? ('PAUSED' as const) : ('AVAILABLE' as const),
    experienceDescription: 'Synthetic profile generated for isolated load testing',
    equipment: ['hand loom'],
  }));
  await insert(artisanRows, (data) => db.artisanProfile.createMany({ data }));
  const artisanSkills = artisanRows.flatMap((artisan, index) => {
    const selected = [
      index % skills.length,
      ...(index % 3 === 0 ? [(index + 1) % skills.length] : []),
    ];
    return [...new Set(selected)].map((skillIndex, n) => ({
      id: id('artisan-skill', index * 2 + n),
      artisanProfileId: artisan.id,
      craftSkillId: skills[skillIndex].id,
      proficiency: ['DEVELOPING', 'PROFICIENT', 'ADVANCED'][index % 3],
      evidence: 'Synthetic fixture declaration',
    }));
  });
  await insert(artisanSkills, (data) => db.artisanSkill.createMany({ data }));
  await insert(
    artisanRows.map((artisan, index) => ({
      id: id('artisan-management', index),
      artisanProfileId: artisan.id,
      organizationId: association.id,
      recordedById: operator.id,
      reason: 'Synthetic performance fixture management',
    })),
    (data) => db.artisanManagement.createMany({ data }),
  );
  await insert(
    artisanRows.map((artisan, index) => ({
      id: id('artisan-assignment', index),
      artisanProfileId: artisan.id,
      coordinatorId: operator.id,
      organizationId: association.id,
      assignedById: operator.id,
      reason: 'Synthetic fixture assignment',
    })),
    (data) => db.artisanAssignment.createMany({ data }),
  );

  const from = new Date('2022-01-01T00:00:00.000Z');
  const to = new Date('2030-01-01T00:00:00.000Z');
  const capacityRows = artisanRows.map((artisan, index) => ({
    id: id('capacity', index),
    artisanProfileId: artisan.id,
    craftSkillId: skills[index % skills.length].id,
    unitType: 'PIECES',
    quantity: '100',
    effectiveFrom: from,
    effectiveTo: to,
    declaredByUserId: operator.id,
  }));
  await insert(capacityRows, (data) => db.capacityDeclaration.createMany({ data }));
  await insert(
    artisanRows.map((artisan) => ({
      id: id('association-membership', artisanRows.indexOf(artisan)),
      artisanProfileId: artisan.id,
      organizationId: association.id,
      consentRecordId: id('consent', 0),
    })),
    (data) => db.associationMembership.createMany({ data }),
  );

  const productStates = [
    'APPROVED',
    'APPROVED',
    'APPROVED',
    'APPROVED',
    'APPROVED',
    'PENDING_REVIEW',
    'REJECTED',
    'ARCHIVED',
  ];
  const products = Array.from({ length: scale.products }, (_, index) => ({
    id: id('product', index),
    associationId: association.id,
    createdById: operator.id,
    status: index === 0 ? 'APPROVED' : productStates[index % productStates.length],
    name: index === 0 ? 'Performance woven basket' : `Synthetic product ${hash}-${index + 1}`,
    description: 'Generated catalog specification for isolated performance qualification',
    craft: skills[index % skills.length].name.replace('Synthetic ', ''),
    priceMillimes: BigInt(30000 + (index % 40) * 1250),
    artisanPayMillimes: BigInt(18000 + (index % 40) * 750),
    leadTimeDays: 5 + (index % 20),
    minQuantity: 1 + (index % 3),
  }));
  await insert(products, (data) => db.marketProduct.createMany({ data }));
  const approvedProducts = products.filter((product) => product.status === 'APPROVED');
  assert.ok(
    approvedProducts.length > 0,
    'Searchable products exist for read and checkout journeys',
  );

  const marketOrders = Math.floor(scale.historicalOrders / 3);
  const syntheticCommerceOrders = Math.floor((scale.historicalOrders - marketOrders) / 2);
  const procurementOrders = scale.historicalOrders - marketOrders - syntheticCommerceOrders;
  const commercialTotal = syntheticCommerceOrders + procurementOrders;
  const multiQuoteRfqs = Math.floor(scale.quotations / 5);
  const quoteRfqCount = scale.quotations - multiQuoteRfqs;
  assert.ok(
    quoteRfqCount <= procurementOrders,
    'Quoted procurement RFQs have a distinct historical order',
  );
  const rfqRows = Array.from({ length: commercialTotal }, (_, index) => {
    const isProcurement = index >= syntheticCommerceOrders;
    const rfqId = id('rfq', index);
    const status = isProcurement ? 'ACCEPTED' : ['ACCEPTED', 'SUBMITTED', 'DECLINED'][index % 3];
    return {
      id: rfqId,
      buyerOrganizationId: buyers[index % buyers.length].id,
      operatorOrganizationId: operations.id,
      craftSkillId: skills[index % skills.length].id,
      title: `Synthetic ${isProcurement ? 'procurement' : 'commerce'} RFQ ${index + 1}`,
      specification: 'Synthetic quotation and delivery specification',
      designRequirements: 'Synthetic textile requirements',
      quantity: 10 + (index % 90),
      deliveryAt: historyDate(index),
      deliveryLocation: `Synthetic region ${(index % 8) + 1}`,
      status,
      version: 1,
      procurementManaged: isProcurement,
      provenance: 'SYNTHETIC',
      quoteMillimes: isProcurement ? BigInt((10 + (index % 90)) * 30000) : null,
      quoteExpiresAt: isProcurement ? new Date('2027-12-31T00:00:00.000Z') : null,
      createdAt: historyDate(index),
    };
  });
  await insert(rfqRows, (data) => db.commercialRfq.createMany({ data }));
  const additionalQuoteRfqs = Array.from(
    { length: Math.max(0, quoteRfqCount - procurementOrders) },
    (_, index) => ({
      id: id('rfq-extra', index),
      buyerOrganizationId: buyers[index % buyers.length].id,
      operatorOrganizationId: operations.id,
      craftSkillId: skills[index % skills.length].id,
      title: `Synthetic unconverted procurement RFQ ${index + 1}`,
      specification: 'Synthetic quotation and delivery specification',
      designRequirements: 'Synthetic textile requirements',
      quantity: 10 + (index % 90),
      deliveryAt: historyDate(index),
      deliveryLocation: `Synthetic region ${(index % 8) + 1}`,
      status: 'QUOTED',
      version: 1,
      procurementManaged: true,
      provenance: 'SYNTHETIC',
      quoteMillimes: BigInt((10 + (index % 90)) * 30000),
      quoteExpiresAt: new Date('2027-12-31T00:00:00.000Z'),
      createdAt: historyDate(index),
    }),
  );
  await insert(additionalQuoteRfqs, (data) => db.commercialRfq.createMany({ data }));
  const allRfqs = [...rfqRows, ...additionalQuoteRfqs];
  const revisionRows = allRfqs.map((rfq) => ({
    id: id('revision', allRfqs.indexOf(rfq)),
    rfqId: rfq.id,
    version: 1,
    authorId: operator.id,
    reason: 'Initial deterministic synthetic fixture revision',
    snapshot: { rfqId: rfq.id, quantity: rfq.quantity, seed: hash },
    createdAt: rfq.createdAt,
  }));
  const quotePlans: { rfqIndex: number; version: number; accepted: boolean }[] = [];
  for (let index = 0; index < quoteRfqCount; index++) {
    if (index < multiQuoteRfqs) {
      quotePlans.push({ rfqIndex: syntheticCommerceOrders + index, version: 1, accepted: false });
      quotePlans.push({
        rfqIndex: syntheticCommerceOrders + index,
        version: 2,
        accepted: index % 2 === 0,
      });
    } else {
      quotePlans.push({
        rfqIndex: syntheticCommerceOrders + index,
        version: 1,
        accepted: index % 3 !== 1,
      });
    }
  }
  const revision2 = quotePlans
    .filter((plan) => plan.version === 2)
    .map((plan, index) => ({
      id: id('revision-v2', index),
      rfqId: allRfqs[plan.rfqIndex].id,
      version: 2,
      authorId: operator.id,
      reason: 'Versioned synthetic quote revision',
      predecessorId: id('revision', plan.rfqIndex),
      snapshot: { rfqId: allRfqs[plan.rfqIndex].id, version: 2, seed: hash },
      createdAt: historyDate(plan.rfqIndex + 1),
    }));
  await insert(revisionRows, (data) => db.procurementRevision.createMany({ data }));
  await insert(revision2, (data) => db.procurementRevision.createMany({ data }));
  const orderStates = [
    'APPROVED',
    'FUNDING_CONFIRMED',
    'PLANNING',
    'IN_PRODUCTION',
    'DELIVERED',
    'CANCELLED',
    'CLOSED',
  ];
  const commercialOrders = allRfqs.slice(0, commercialTotal).map((rfq, index) => {
    const procurementIndex = index - syntheticCommerceOrders;
    const preparedForInventory = procurementIndex >= 0 && procurementIndex < scale.materialLots;
    const status = preparedForInventory
      ? 'APPROVED'
      : index === 0
        ? 'PLANNING'
        : orderStates[index % orderStates.length];
    return {
      id: id('commercial-order', index),
      rfqId: rfq.id,
      status,
      version: 1,
      delivered: ['DELIVERED', 'CLOSED'].includes(status) ? rfq.quantity : 0,
      materialsResolved: ['DELIVERED', 'CLOSED'].includes(status),
      provenance: 'SYNTHETIC',
      createdAt: rfq.createdAt,
    };
  });
  await insert(commercialOrders, (data) => db.commercialOrder.createMany({ data }));

  const quoteRows = quotePlans.map((plan, index) => {
    const rfq = allRfqs[plan.rfqIndex];
    const quoteId = id('quote', index);
    return {
      id: quoteId,
      rfqId: rfq.id,
      version: plan.version,
      revisionId:
        plan.version === 1
          ? id('revision', plan.rfqIndex)
          : id(
              'revision-v2',
              revision2.findIndex((row) => row.rfqId === rfq.id),
            ),
      authorId: operator.id,
      totalMillimes: BigInt(rfq.quantity * 30000),
      expiresAt: new Date('2027-12-31T00:00:00.000Z'),
      snapshot: {
        rfqId: rfq.id,
        version: plan.version,
        amountMillimes: rfq.quantity * 30000,
        seed: hash,
      },
      status: plan.accepted ? 'ACCEPTED' : 'ISSUED',
      createdAt: historyDate(plan.rfqIndex + plan.version),
    };
  });
  await insert(quoteRows, (data) => db.procurementQuote.createMany({ data }));
  const quoteByRfq = new Map<string, (typeof quoteRows)[number]>();
  for (const quote of quoteRows)
    if (quote.status === 'ACCEPTED') quoteByRfq.set(quote.rfqId, quote);
  await insert(
    [...quoteByRfq.values()].flatMap((quote) => {
      const commercialOrder = commercialOrders.find((order) => order.rfqId === quote.rfqId);
      if (!commercialOrder) return [];
      const rfqIndex = allRfqs.findIndex((rfq) => rfq.id === quote.rfqId);
      return [
        {
          id: id('acceptance', quoteRows.indexOf(quote)),
          quoteId: quote.id,
          orderId: commercialOrder.id,
          actorId: buyerActorsByOrganization[rfqIndex % buyers.length][0].id,
          snapshot: quote.snapshot,
          createdAt: quote.createdAt,
        },
      ];
    }),
    (data) => db.procurementAcceptance.createMany({ data }),
  );

  const marketOrderRows = Array.from({ length: marketOrders }, (_, index) => {
    const date = historyDate(index);
    const count = 1 + (index % Math.min(5, approvedProducts.length));
    return {
      id: id('market-order', index),
      buyerOrgId: buyers[index % buyers.length].id,
      associationId: association.id,
      kind: 'CATALOG',
      status: ['SENT', 'AWAITING_APPROVAL', 'WORKING', 'DELIVERED', 'CANCELLED'][index % 5],
      title: `Synthetic marketplace order ${index + 1}`,
      note: 'Deterministic nonfinancial performance history',
      quantity: count,
      totalMillimes: 0n,
      artisanPayMillimes: 0n,
      createdById: buyerActorsByOrganization[index % buyers.length][0].id,
      priceStatus: 'NOT_NEEDED',
      qualityStatus: 'NOT_CHECKED',
      createdAt: date,
      updatedAt: date,
    };
  });
  for (let start = 0; start < marketOrderRows.length; start += 1000) {
    const group = marketOrderRows.slice(start, start + 1000);
    const itemRows = group.flatMap((order, offset) => {
      const orderIndex = start + offset;
      const numberOfLines = order.quantity;
      let total = 0n;
      const items = Array.from({ length: numberOfLines }, (_, line) => {
        const product = approvedProducts[(orderIndex + line) % approvedProducts.length];
        const quantity = 1 + ((orderIndex + line) % 5);
        total += product.priceMillimes * BigInt(quantity);
        return {
          id: id('market-line', orderIndex * 5 + line),
          orderId: order.id,
          productId: product.id,
          name: product.name,
          quantity,
          unitPriceMillimes: product.priceMillimes,
          unitPayMillimes: product.artisanPayMillimes,
        };
      });
      order.quantity = items.reduce((sum, item) => sum + item.quantity, 0);
      order.totalMillimes = total;
      order.artisanPayMillimes = items.reduce(
        (sum, item) => sum + item.unitPayMillimes * BigInt(item.quantity),
        0n,
      );
      return items;
    });
    await db.marketOrder.createMany({ data: group });
    await insert(itemRows, (data) => db.marketOrderItem.createMany({ data }));
    await insert(
      group.map((order) => ({
        id: id('market-event', marketOrderRows.indexOf(order)),
        orderId: order.id,
        status: order.status,
        title: 'Synthetic historical status',
        note: null,
        actorId: order.createdById,
        actorName: 'Synthetic fixture',
        createdAt: order.createdAt,
      })),
      (data) => db.marketOrderEvent.createMany({ data }),
    );
  }
  const capacityReservationCount = scale.capacityReservations;
  const materialBatchCount = scale.materialLots;
  const extraBatchUnits = capacityReservationCount - materialBatchCount;
  const offerRows = Array.from({ length: capacityReservationCount }, (_, index) => {
    const commercialOrder = commercialOrders[syntheticCommerceOrders + index];
    const craftIndex = (syntheticCommerceOrders + index) % skills.length;
    const eligibleArtisanIndices = artisanRows
      .map((artisan, artisanIndex) => ({ artisan, artisanIndex }))
      .filter(
        ({ artisan, artisanIndex }) =>
          artisanIndex % skills.length === craftIndex &&
          artisan.availabilityStatus === 'AVAILABLE' &&
          artisan.participantStatus === 'ACTIVE',
      )
      .map(({ artisanIndex }) => artisanIndex);
    const artisanIndex = eligibleArtisanIndices[index % eligibleArtisanIndices.length];
    const artisan = artisanRows[artisanIndex];
    const accepted = index < materialBatchCount || index % 5 < 3;
    const qty = index < materialBatchCount ? (index < extraBatchUnits ? 2 : 1) : 1 + (index % 3);
    const quote = quoteByRfq.get(allRfqs[syntheticCommerceOrders + index].id);
    return {
      id: id('offer', index),
      orderId: commercialOrder.id,
      capacityDeclarationId: capacityRows[artisanIndex].id,
      artisanProfileId: artisan.id,
      quantity: qty,
      unitPayMillimes: 3000n,
      estimatedHours: String(qty * 2),
      expiresAt: new Date('2027-12-31T00:00:00.000Z'),
      materials: 'Synthetic cotton yarn',
      reworkTerms: 'New synthetic agreement required',
      paymentConditions: 'Synthetic qualification only; no payment',
      status: accepted ? 'ACCEPTED' : index % 2 ? 'OFFERED' : 'DECLINED',
      acceptedAt: accepted ? historyDate(index) : null,
      decidedByUserId: accepted ? operator.id : null,
      quoteId: quote?.id ?? null,
      associationOrganizationId: association.id,
      provenance: 'SYNTHETIC',
      createdAt: historyDate(index),
    };
  });
  await insert(offerRows, (data) => db.commercialOffer.createMany({ data }));
  const reservedCapacityByDeclaration = new Map<string, number>();
  for (const offer of offerRows.filter((row) => ['ACCEPTED', 'OFFERED'].includes(row.status)))
    reservedCapacityByDeclaration.set(
      offer.capacityDeclarationId,
      (reservedCapacityByDeclaration.get(offer.capacityDeclarationId) ?? 0) + offer.quantity,
    );
  reservedCapacityByDeclaration.set(
    capacityRows[0].id,
    (reservedCapacityByDeclaration.get(capacityRows[0].id) ?? 0) + 2,
  );
  const workloadOfferCapacity = capacityRows.find(
    (row) =>
      row.id === capacityRows[0].id &&
      row.craftSkillId === skills[0].id &&
      100 - (reservedCapacityByDeclaration.get(row.id) ?? 0) >= 1,
  );
  assert.ok(workloadOfferCapacity, 'At least one synthetic capacity period has one free unit');

  const batches = Array.from({ length: materialBatchCount }, (_, index) => {
    const offer = offerRows[index];
    const order = commercialOrders.find((row) => row.id === offer.orderId)!;
    const rfqIndex = allRfqs.findIndex((row) => row.id === order.rfqId);
    const qty = offer.quantity;
    const states = ['ACCEPTED', 'MATERIAL_READY', 'IN_PROGRESS', 'SUBMITTED', 'APPROVED'];
    const state = states[index % states.length];
    const produced = ['IN_PROGRESS', 'SUBMITTED', 'APPROVED'].includes(state) ? qty : 0;
    const submitted = ['SUBMITTED', 'APPROVED'].includes(state) ? qty : 0;
    const approved = state === 'APPROVED' ? qty : 0;
    return {
      id: id('batch', index),
      orderId: offer.orderId,
      offerId: offer.id,
      artisanProfileId: offer.artisanProfileId,
      status: state,
      version: 1,
      produced,
      submitted,
      approved,
      rejected: 0,
      pending: submitted - approved,
      provenance: 'SYNTHETIC',
      createdAt: historyDate(index),
      revisionId: id('revision', rfqIndex),
    };
  });
  await insert(batches, (data) => db.commercialBatch.createMany({ data }));
  const samples = batches.map((batch, index) => {
    const rfqIndex = allRfqs.findIndex(
      (rfq) => rfq.id === commercialOrders.find((order) => order.id === batch.orderId)!.rfqId,
    );
    return {
      id: id('sample', index),
      rfqId: allRfqs[rfqIndex].id,
      version: 1,
      revisionId: id('revision', rfqIndex),
      authorId: operator.id,
      evidenceReference: `SYNTHETIC_SAMPLE_${hash}_${index}`,
      criteria: 'Synthetic workmanship and dimension checks',
      snapshot: { synthetic: true, seed: hash, version: 1 },
      createdAt: historyDate(index),
    };
  });
  await insert(samples, (data) => db.procurementSample.createMany({ data }));
  const releases = batches.map((batch, index) => ({
    id: id('release', index),
    batchId: batch.id,
    actorId: operator.id,
    revisionId: batch.revisionId!,
    sampleId: samples[index].id,
    fundingAttestation: 'SYNTHETIC_DEMO_NOT_A_PAYMENT',
    materialAttestation: 'SYNTHETIC_ATTESTED_NOT_PHYSICAL_RECEIPT',
    createdAt: batch.createdAt,
  }));
  await insert(releases, (data) => db.batchRelease.createMany({ data }));

  const materialLots = Array.from({ length: scale.materialLots }, (_, index) => ({
    id: id('material-lot', index),
    organizationId: operations.id,
    materialCode: `COTTON-${(index % 5) + 1}`,
    name: ['Synthetic cotton yarn', 'Synthetic linen yarn', 'Synthetic wool fiber'][index % 3],
    unit: 'METERS',
    lotReference: `SYNTH-${hash}-${index + 1}`,
    supplierReference: 'SYNTHETIC_SUPPLIER',
    evidenceReference: `SYNTHETIC_RECEIPT_${hash}_${index + 1}`,
    provenance: 'SYNTHETIC',
    actorId: operator.id,
    warehouse: `Synthetic zone ${(index % 4) + 1}`,
    receivedMilli: 100000n,
    availableMilli: 100000n - BigInt(index < extraBatchUnits ? 2000 : 1000),
    reservedMilli: BigInt(index < extraBatchUnits ? 2000 : 1000),
    issuedMilli: 0n,
    consumedMilli: 0n,
    damagedMilli: 0n,
    returnedMilli: 0n,
    quarantineMilli: 0n,
    receivedAt: historyDate(index),
    createdAt: historyDate(index),
  }));
  await insert(materialLots, (data) => db.materialLot.createMany({ data }));
  const requirements = batches.map((batch, index) => {
    const reservationQty = index < extraBatchUnits ? 2 : 1;
    return {
      id: id('requirement', index),
      batchId: batch.id,
      releaseId: releases[index].id,
      materialCode: materialLots[index % materialLots.length].materialCode,
      name: 'Synthetic cotton yarn',
      unit: 'METERS',
      perItemMilli: 1000,
      wastageBps: 0,
      batchQuantity: reservationQty,
      requiredMilli: reservationQty * 1000,
      readiness: 'SYNTHETIC_ATTESTED_NOT_PHYSICAL_RECEIPT',
      createdAt: batch.createdAt,
    };
  });
  await insert(requirements, (data) => db.batchMaterialRequirement.createMany({ data }));
  const reservations = batches.flatMap((batch, index) => {
    const reservationQty = index < extraBatchUnits ? 2 : 1;
    return Array.from({ length: reservationQty }, (_, part) => {
      const reservationIndex =
        requirements.slice(0, index).reduce((sum, row) => sum + row.batchQuantity, 0) + part;
      return {
        id: id('material-reservation', reservationIndex),
        lotId: materialLots[reservationIndex % materialLots.length].id,
        batchId: batch.id,
        requirementId: requirements[index].id,
        quantityMilli: 1000n,
        remainingMilli: 1000n,
        status: 'RESERVED',
        actorId: operator.id,
        reason: 'Synthetic isolated performance reservation',
        createdAt: batch.createdAt,
      };
    });
  });
  await insert(reservations, (data) => db.materialReservation.createMany({ data }));
  const movements = [
    ...materialLots.map((lot, index) => ({
      id: id('movement-receive', index),
      lotId: lot.id,
      actorId: operator.id,
      kind: 'RECEIVED',
      quantityMilli: lot.receivedMilli,
      referenceId: lot.id,
      reason: 'Synthetic lot receipt fixture',
      createdAt: lot.receivedAt,
    })),
    ...reservations.map((reservation, index) => ({
      id: id('movement-reserve', index),
      lotId: reservation.lotId,
      actorId: operator.id,
      kind: 'RESERVED',
      quantityMilli: reservation.quantityMilli,
      referenceId: reservation.id,
      reason: reservation.reason,
      createdAt: reservation.createdAt,
    })),
  ];
  await insert(movements, (data) => db.inventoryMovement.createMany({ data }));

  const workloadDeliveryAt = new Date('2027-01-15T12:00:00.000Z');
  const workloadRevisionId = id('work-revision', 0);
  const workloadOfferRfqId = id('work-rfq-offer', 0);
  const workloadInventoryRfqId = id('work-rfq-inventory', 0);
  const workloadRfqs = [
    {
      id: workloadOfferRfqId,
      buyerOrganizationId: buyers[0].id,
      operatorOrganizationId: operations.id,
      craftSkillId: skills[0].id,
      title: 'Synthetic offer workload RFQ',
      specification: 'Synthetic offer workload specification',
      designRequirements: 'Synthetic performance qualification requirements',
      quantity: 100000,
      deliveryAt: workloadDeliveryAt,
      deliveryLocation: 'Synthetic performance warehouse',
      status: 'ACCEPTED',
      version: 1,
      procurementManaged: false,
      provenance: 'SYNTHETIC',
      quoteMillimes: 1000000000n,
      quoteExpiresAt: new Date(workloadDeliveryAt.getTime() - 24 * 60 * 60 * 1000),
    },
    {
      id: workloadInventoryRfqId,
      buyerOrganizationId: buyers[0].id,
      operatorOrganizationId: operations.id,
      craftSkillId: skills[0].id,
      title: 'Synthetic inventory workload RFQ',
      specification: 'Synthetic inventory workload specification',
      designRequirements: 'Synthetic production material requirements',
      quantity: 2,
      deliveryAt: workloadDeliveryAt,
      deliveryLocation: 'Synthetic performance warehouse',
      status: 'ACCEPTED',
      version: 1,
      procurementManaged: false,
      provenance: 'SYNTHETIC',
      quoteMillimes: 60000n,
      quoteExpiresAt: new Date(workloadDeliveryAt.getTime() - 24 * 60 * 60 * 1000),
    },
  ];
  await db.commercialRfq.createMany({ data: workloadRfqs });
  await db.procurementRevision.create({
    data: {
      id: workloadRevisionId,
      rfqId: workloadInventoryRfqId,
      version: 1,
      authorId: operator.id,
      reason: 'Synthetic performance inventory requirement',
      snapshot: { seed: hash, synthetic: true },
    },
  });
  const workloadOfferOrderId = id('work-order-offer', 0);
  const workloadInventoryOrderId = id('work-order-inventory', 0);
  await db.commercialOrder.createMany({
    data: [
      {
        id: workloadOfferOrderId,
        rfqId: workloadOfferRfqId,
        status: 'PLANNING',
        provenance: 'SYNTHETIC',
      },
      {
        id: workloadInventoryOrderId,
        rfqId: workloadInventoryRfqId,
        status: 'APPROVED',
        provenance: 'SYNTHETIC',
      },
    ],
  });
  const workloadInventoryOfferId = id('work-offer-inventory', 0);
  const workloadInventoryBatchId = id('work-batch-inventory', 0);
  const workloadInventorySampleId = id('work-sample-inventory', 0);
  const workloadInventoryReleaseId = id('work-release-inventory', 0);
  const workloadInventoryRequirementId = id('work-requirement-inventory', 0);
  await db.commercialOffer.create({
    data: {
      id: workloadInventoryOfferId,
      orderId: workloadInventoryOrderId,
      capacityDeclarationId: capacityRows[0].id,
      artisanProfileId: artisanRows[0].id,
      quantity: 2,
      unitPayMillimes: 3000n,
      estimatedHours: '4',
      expiresAt: workloadDeliveryAt,
      materials: 'Synthetic performance material',
      reworkTerms: 'Synthetic revision requires renewed acceptance',
      paymentConditions: 'No financial transaction; fixture only',
      status: 'ACCEPTED',
      acceptedAt: new Date(),
      decidedByUserId: users[3].id,
      associationOrganizationId: association.id,
      provenance: 'SYNTHETIC',
    },
  });
  await db.commercialBatch.create({
    data: {
      id: workloadInventoryBatchId,
      orderId: workloadInventoryOrderId,
      offerId: workloadInventoryOfferId,
      artisanProfileId: artisanRows[0].id,
      status: 'ACCEPTED',
      revisionId: workloadRevisionId,
      provenance: 'SYNTHETIC',
    },
  });
  await db.procurementSample.create({
    data: {
      id: workloadInventorySampleId,
      rfqId: workloadInventoryRfqId,
      version: 1,
      revisionId: workloadRevisionId,
      authorId: operator.id,
      evidenceReference: `SYNTHETIC_WORK_SAMPLE_${hash}`,
      criteria: 'Synthetic material requirement release',
      snapshot: { seed: hash, synthetic: true },
    },
  });
  await db.batchRelease.create({
    data: {
      id: workloadInventoryReleaseId,
      batchId: workloadInventoryBatchId,
      actorId: operator.id,
      revisionId: workloadRevisionId,
      sampleId: workloadInventorySampleId,
      fundingAttestation: 'SYNTHETIC_DEMO_NOT_A_PAYMENT',
      materialAttestation: 'SYNTHETIC_ATTESTED_NOT_PHYSICAL_RECEIPT',
    },
  });
  await db.batchMaterialRequirement.create({
    data: {
      id: workloadInventoryRequirementId,
      batchId: workloadInventoryBatchId,
      releaseId: workloadInventoryReleaseId,
      materialCode: 'perf-work-material',
      name: 'Synthetic performance yarn',
      unit: 'METERS',
      perItemMilli: 1000,
      wastageBps: 0,
      batchQuantity: 2,
      requiredMilli: 10000,
      readiness: 'SYNTHETIC_ATTESTED_NOT_PHYSICAL_RECEIPT',
    },
  });
  const workloadInventoryLotId = id('work-lot', 0);
  await db.materialLot.create({
    data: {
      id: workloadInventoryLotId,
      organizationId: operations.id,
      materialCode: 'perf-work-material',
      name: 'Synthetic performance yarn',
      unit: 'METERS',
      lotReference: `SYNTH-WORK-${hash}`,
      supplierReference: 'SYNTHETIC_SUPPLIER',
      evidenceReference: `SYNTHETIC_RECEIPT_WORK_${hash}`,
      provenance: 'SYNTHETIC',
      actorId: operator.id,
      receivedMilli: 50000n,
      availableMilli: 50000n,
      reservedMilli: 0n,
    },
  });
  await db.inventoryMovement.create({
    data: {
      id: id('work-movement-received', 0),
      lotId: workloadInventoryLotId,
      actorId: operator.id,
      kind: 'RECEIVED_RECORDED',
      quantityMilli: 50000n,
      referenceId: workloadInventoryLotId,
      reason: 'Synthetic workload lot receipt',
    },
  });
  const notificationCategory = 'performance.synthetic';
  await db.notificationPreference.create({
    data: {
      id: id('notification-preference', 0),
      userId: buyerActors[0].id,
      category: notificationCategory,
      channel: 'EMAIL',
      language: 'en',
      optedIn: true,
    },
  });
  const workloadNotificationId = id('notification-delivery', 0);
  await db.notificationDelivery.create({
    data: {
      id: workloadNotificationId,
      userId: buyerActors[0].id,
      category: notificationCategory,
      channel: 'EMAIL',
      subject: 'Synthetic performance notification',
      body: 'This message is generated for an isolated performance test.',
      status: 'PENDING',
      provider: 'SMTP',
      locale: 'en',
    },
  });

  const wellnessHistory = buyerActors.map((actor, actorIndex) => ({
    wearerRef: actor.id,
    provenance: 'SIMULATED_FIXTURE_ONLY',
    days: Array.from({ length: scale.wellnessHistoryDays }, (_, day) => ({
      date: new Date(Date.UTC(2026, 10, 30 - day)).toISOString().slice(0, 10),
      eventCount: 1 + ((actorIndex * 7 + day * 3 + Number.parseInt(hash.slice(0, 4), 16)) % 8),
      provenance: 'simulated',
    })),
  }));

  const counts = {
    users: users.length,
    organizations: await db.organization.count({
      where: { slug: { startsWith: `perf-${hash}-` } },
    }),
    memberships: await db.organizationMember.count({
      where: { organization: { slug: { startsWith: `perf-${hash}-` } } },
    }),
    products: await db.marketProduct.count({
      where: { id: { startsWith: `perf-${hash}-product-` } },
    }),
    artisans: await db.artisanProfile.count({
      where: { id: { startsWith: `perf-${hash}-artisan-` } },
    }),
    artisanSkills: await db.artisanSkill.count({
      where: { artisanProfileId: { startsWith: `perf-${hash}-artisan-` } },
    }),
    capacityDeclarations: await db.capacityDeclaration.count({
      where: { artisanProfileId: { startsWith: `perf-${hash}-artisan-` } },
    }),
    marketOrders: await db.marketOrder.count({
      where: { id: { startsWith: `perf-${hash}-market-order-` } },
    }),
    marketOrderLines: await db.marketOrderItem.count({
      where: { orderId: { startsWith: `perf-${hash}-market-order-` } },
    }),
    commercialOrders: await db.commercialOrder.count({
      where: { id: { startsWith: `perf-${hash}-commercial-order-` } },
    }),
    procurementManagedOrders: await db.commercialOrder.count({
      where: {
        id: { startsWith: `perf-${hash}-commercial-order-` },
        rfq: { procurementManaged: true },
      },
    }),
    syntheticCommerceOrders: await db.commercialOrder.count({
      where: {
        id: { startsWith: `perf-${hash}-commercial-order-` },
        rfq: { procurementManaged: false },
      },
    }),
    quotations: await db.procurementQuote.count({
      where: { id: { startsWith: `perf-${hash}-quote-` } },
    }),
    quotationAcceptances: await db.procurementAcceptance.count({
      where: { id: { startsWith: `perf-${hash}-acceptance-` } },
    }),
    capacityReservations: await db.commercialOffer.count({
      where: { id: { startsWith: `perf-${hash}-offer-` } },
    }),
    productionBatches: await db.commercialBatch.count({
      where: { id: { startsWith: `perf-${hash}-batch-` } },
    }),
    materialLots: await db.materialLot.count({
      where: { id: { startsWith: `perf-${hash}-material-lot-` } },
    }),
    materialReservations: await db.materialReservation.count({
      where: { id: { startsWith: `perf-${hash}-material-reservation-` } },
    }),
  };
  const workloadPreparation = {
    offerOrders: await db.commercialOrder.count({ where: { id: workloadOfferOrderId } }),
    inventoryOrders: await db.commercialOrder.count({ where: { id: workloadInventoryOrderId } }),
    inventoryOffers: await db.commercialOffer.count({ where: { id: workloadInventoryOfferId } }),
    inventoryBatches: await db.commercialBatch.count({ where: { id: workloadInventoryBatchId } }),
    inventoryRequirements: await db.batchMaterialRequirement.count({
      where: { id: workloadInventoryRequirementId },
    }),
    inventoryLots: await db.materialLot.count({ where: { id: workloadInventoryLotId } }),
    notificationDeliveries: await db.notificationDelivery.count({
      where: { id: workloadNotificationId },
    }),
  };
  assert.deepEqual(Object.values(workloadPreparation), [1, 1, 1, 1, 1, 1, 1]);
  assert.deepEqual(
    [
      counts.products,
      counts.artisans,
      counts.marketOrders + counts.commercialOrders,
      counts.quotations,
      counts.capacityReservations,
      counts.materialLots,
    ],
    [
      scale.products,
      scale.artisans,
      scale.historicalOrders,
      scale.quotations,
      scale.capacityReservations,
      scale.materialLots,
    ],
    'Generated entity totals match the selected preset',
  );

  const productIds = new Set(products.map((row) => row.id));
  const storedMarketProducts = await db.marketOrderItem.findMany({
    where: { orderId: { startsWith: `perf-${hash}-market-order-` } },
    select: { productId: true },
  });
  assert.ok(storedMarketProducts.every((row) => productIds.has(row.productId)));
  const capacityByArtisan = new Map<string, number>();
  for (const offer of offerRows.filter((row) => ['ACCEPTED', 'OFFERED'].includes(row.status)))
    capacityByArtisan.set(
      offer.artisanProfileId,
      (capacityByArtisan.get(offer.artisanProfileId) ?? 0) + offer.quantity,
    );
  capacityByArtisan.set(artisanRows[0].id, (capacityByArtisan.get(artisanRows[0].id) ?? 0) + 2);
  assert.ok(
    [...capacityByArtisan.values()].every((reserved) => reserved <= 100),
    'Accepted offers remain within declared capacity',
  );
  const reservedByLot = new Map<string, bigint>();
  for (const reservation of reservations)
    reservedByLot.set(
      reservation.lotId,
      (reservedByLot.get(reservation.lotId) ?? 0n) + reservation.quantityMilli,
    );
  for (const lot of materialLots) {
    const reserved = reservedByLot.get(lot.id) ?? 0n;
    assert.equal(lot.reservedMilli, reserved, `Reserved stock reconciles for ${lot.lotReference}`);
    assert.equal(
      lot.receivedMilli,
      lot.availableMilli +
        lot.reservedMilli +
        lot.issuedMilli +
        lot.consumedMilli +
        lot.damagedMilli +
        lot.returnedMilli +
        lot.quarantineMilli,
      `Inventory conservation for ${lot.lotReference}`,
    );
  }
  assert.equal(
    await db.commercialBatch.count({
      where: { id: { startsWith: `perf-${hash}-batch-` }, offer: { status: 'ACCEPTED' } },
    }),
    materialBatchCount,
  );
  assert.equal(
    await db.procurementQuote.count({
      where: { id: { startsWith: `perf-${hash}-quote-` }, acceptance: { isNot: null } },
    }),
    counts.quotationAcceptances,
  );

  if (artifactDir) {
    await mkdir(artifactDir, { recursive: true });
    await writeFile(
      join(artifactDir, 'wellness-history.json'),
      `${JSON.stringify(wellnessHistory, null, 2)}\n`,
    );
  }
  return {
    accounts,
    workloadAccounts: buyerActors.map((actor) => {
      const account = accounts.find(({ email }) => email === actor.email);
      assert.ok(account, 'Every buyer actor has a verified synthetic account');
      return account;
    }),
    actors: {
      operator: accounts[0],
      finance: accounts[5],
      buyer: accounts[1],
      independentBuyer: accounts[2],
      artisan: accounts[3],
    },
    resources: {
      buyerOrganizationIds: buyers.map((row) => row.id),
      operatorOrganizationId: operations.id,
      craftSkillId: skills[0].id,
      approvedProductIds: products.filter((row) => row.status === 'APPROVED').map((row) => row.id),
      approvedProducts: products
        .filter((row) => row.status === 'APPROVED')
        .map(({ id: productId, minQuantity }) => ({ id: productId, minQuantity })),
      offerWorkOrderId: workloadOfferOrderId,
      inventoryWorkOrderId: workloadInventoryOrderId,
      inventoryWorkBatchId: workloadInventoryBatchId,
      inventoryWorkLotId: workloadInventoryLotId,
      inventoryWorkCapacityDeclarationId: workloadOfferCapacity.id,
      offerWorkCapacityDeclarationId: workloadOfferCapacity.id,
      workloadNotificationId,
      workloadNotificationUserId: buyerActors[0].id,
    },
    fixture: {
      seed: seedValue,
      seedHash: hash,
      dataset,
      targets: scale,
      counts,
      workloadPreparation,
      orderKinds: {
        marketplace: counts.marketOrders,
        syntheticCommerce: counts.syntheticCommerceOrders,
        procurementManaged: counts.procurementManagedOrders,
      },
      productStates: Object.fromEntries(
        productStates.map((state) => [
          state,
          products.filter((row) => row.status === state).length,
        ]),
      ),
      marketOrderStates: Object.fromEntries(
        ['SENT', 'AWAITING_APPROVAL', 'WORKING', 'DELIVERED', 'CANCELLED'].map((state) => [
          state,
          marketOrderRows.filter((row) => row.status === state).length,
        ]),
      ),
      quoteStates: {
        issued: quoteRows.filter((quote) => quote.status === 'ISSUED').length,
        accepted: quoteRows.filter((quote) => quote.status === 'ACCEPTED').length,
      },
      offerStates: Object.fromEntries(
        ['ACCEPTED', 'OFFERED', 'DECLINED'].map((state) => [
          state,
          offerRows.filter((row) => row.status === state).length,
        ]),
      ),
      batchStates: Object.fromEntries(
        ['ACCEPTED', 'MATERIAL_READY', 'IN_PROGRESS', 'SUBMITTED', 'APPROVED'].map((state) => [
          state,
          batches.filter((row) => row.status === state).length,
        ]),
      ),
      artisanSkillEdges: artisanSkills.length,
      capacityDeclarationQuantityPerArtisan: 100,
      capacityWindow: { from: from.toISOString(), to: to.toISOString() },
      materialBalance: {
        received: Number(materialLots.length * 100000),
        reserved: Number(reservations.length * 1000),
        remainingAvailable: Number(materialLots.reduce((sum, lot) => sum + lot.availableMilli, 0n)),
      },
      wellnessHistory: {
        persisted: false,
        reason: 'The API exposes deterministic simulated summaries and has no event-history table.',
        actors: wellnessHistory.length,
        daysPerActor: scale.wellnessHistoryDays,
        artifact: 'wellness-history.json',
      },
      validations: {
        foreignKeyInsertionsSucceeded: true,
        inventoryConserved: true,
        capacityWithinDeclarations: true,
        lifecyclePairsConsistent: true,
      },
    },
  };
}
