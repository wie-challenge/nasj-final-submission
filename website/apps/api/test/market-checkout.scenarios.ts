import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import type { PrismaService } from '../src/database/prisma.service.js';

export async function verifyCheckoutRace(
  db: PrismaService,
  origin: string,
  account: { email: string; password: string },
  reports?: string,
  publicOrigin = origin,
  otherAccount?: typeof account,
) {
  const owner = await db.user.findUniqueOrThrow({ where: { email: account.email } });
  const association = await db.organization.create({
    data: {
      type: 'ASSOCIATION',
      approvalStatus: 'APPROVED',
      name: 'Checkout guild',
      slug: 'checkout-test-guild',
      region: 'Tunis',
      description: 'Checkout fixture',
      contactEmail: account.email,
      representativeName: 'Synthetic seller',
      createdByUserId: owner.id,
      members: {
        create: {
          userId: owner.id,
          isManager: true,
          roles: { create: { role: 'ASSOCIATION_COORDINATOR', assignedByUserId: owner.id } },
        },
      },
    },
  });
  const product = await db.marketProduct.create({
    data: {
      associationId: association.id,
      name: 'Checkout basket',
      description: 'Synthetic basket',
      craft: 'Weaving',
      priceMillimes: 30000n,
      artisanPayMillimes: 20000n,
      leadTimeDays: 7,
      minQuantity: 1,
      status: 'APPROVED',
      createdById: owner.id,
    },
  });
  function createBuyer(userId: string, email: string, slug: string) {
    return db.organization.create({
      data: {
        type: 'BUYER_BUSINESS',
        approvalStatus: 'APPROVED',
        name: 'Performance checkout buyer',
        slug,
        region: 'Tunis',
        description: 'Disposable checkout race',
        contactEmail: email,
        representativeName: 'Synthetic buyer',
        createdByUserId: userId,
        members: {
          create: {
            userId: userId,
            isManager: true,
            roles: {
              create: { role: 'BUYER_REPRESENTATIVE', assignedByUserId: userId },
            },
          },
        },
        marketBilling: {
          create: {
            legalName: 'Performance checkout buyer',
            taxId: 'SYNTHETIC',
            billingAddress: 'Synthetic billing address',
            shippingAddress: 'Synthetic shipping address',
            contactName: 'Synthetic buyer',
            contactPhone: '+21600000000',
            paymentMethod: 'BANK_TRANSFER',
          },
        },
      },
    });
  }
  const buyer = await createBuyer(owner.id, account.email, 'performance-checkout');
  await db.organization.create({
    data: {
      type: 'INTERNAL',
      approvalStatus: 'APPROVED',
      name: 'Checkout coordination',
      slug: 'checkout-coordination',
      region: 'Tunis',
      description: 'Checkout event recipient fixture',
      contactEmail: account.email,
      representativeName: 'Synthetic coordinator',
      createdByUserId: owner.id,
      members: {
        create: {
          userId: owner.id,
          roles: {
            create: [
              { role: 'PRODUCTION_MANAGER', assignedByUserId: owner.id },
              { role: 'FINANCE_MANAGER', assignedByUserId: owner.id },
            ],
          },
        },
      },
    },
  });

  function request(path: string, options: RequestInit = {}) {
    return fetch(origin + path, {
      ...options,
      redirect: 'error',
      signal: AbortSignal.timeout(10000),
      headers: { Origin: publicOrigin, 'Content-Type': 'application/json', ...options.headers },
    });
  }
  async function signIn(credentials: typeof account) {
    const login = await request('/api/auth/sign-in/email', {
      method: 'POST',
      body: JSON.stringify(credentials),
    });
    assert.equal(login.status, 200);
    await login.body?.cancel();
    const cookie = login.headers
      .getSetCookie()
      .map((row) => row.split(';', 1)[0])
      .join('; ');
    assert.ok(cookie);
    const me = await request('/api/v1/me', { headers: { Cookie: cookie } });
    assert.equal(me.status, 200);
    const { csrfToken } = await me.json();
    assert.equal(typeof csrfToken, 'string');

    return { Cookie: cookie, 'X-CSRF-Token': csrfToken };
  }
  const headers = await signIn(account);
  // Integration-only database gates let the HTTP requests reach a known lock boundary.
  // The disposable integration database is discarded after the suite.
  await db.$executeRawUnsafe(`CREATE TABLE "Phase3aCartGate" (
    "buyerOrgId" text NOT NULL, "productId" text NOT NULL,
    PRIMARY KEY ("buyerOrgId", "productId")
  )`);
  await db.$executeRawUnsafe(`CREATE FUNCTION "phase3a_order_gate_fn"() RETURNS trigger
    LANGUAGE plpgsql AS $$ BEGIN
      IF COALESCE(NEW.note, '') LIKE 'P3A_GATE:%' THEN
        PERFORM pg_advisory_xact_lock(2147483000, 3);
      END IF;
      RETURN NEW;
    END $$`);
  await db.$executeRawUnsafe(`CREATE TRIGGER "phase3a_order_gate"
    BEFORE INSERT ON "MarketOrder" FOR EACH ROW EXECUTE FUNCTION "phase3a_order_gate_fn"()`);
  await db.$executeRawUnsafe(`CREATE FUNCTION "phase3a_cart_gate_fn"() RETURNS trigger
    LANGUAGE plpgsql AS $$ BEGIN
      IF EXISTS (SELECT 1 FROM "Phase3aCartGate" g
        WHERE g."buyerOrgId" = NEW."buyerOrgId" AND g."productId" = NEW."productId") THEN
        PERFORM pg_advisory_xact_lock(2147483000, 4);
      END IF;
      RETURN NEW;
    END $$`);
  await db.$executeRawUnsafe(`CREATE TRIGGER "phase3a_cart_gate"
    BEFORE INSERT OR UPDATE ON "MarketCartItem" FOR EACH ROW EXECUTE FUNCTION "phase3a_cart_gate_fn"()`);
  async function waitForLockWait(queryFragment: string, count = 1) {
    const deadline = Date.now() + 10000;
    while (Date.now() < deadline) {
      const waiting = await db.$queryRaw<{ query: string }[]>`
        SELECT query FROM pg_stat_activity
        WHERE datname = current_database() AND pid <> pg_backend_pid()
          AND wait_event_type = 'Lock' AND query ILIKE ${`%${queryFragment}%`}`;
      if (waiting.length >= count) return;
      await new Promise((resolve) => setTimeout(resolve, 10));
    }
    assert.fail(`Timed out waiting for a PostgreSQL lock wait containing ${queryFragment}`);
  }
  async function gate(key: 3 | 4) {
    let unlock!: () => void;
    let ready!: () => void;
    const released = new Promise<void>((resolve) => (unlock = resolve));
    const acquired = new Promise<void>((resolve) => (ready = resolve));
    const transaction = db.$transaction(async (tx) => {
      await tx.$queryRaw`SELECT 1 WHERE pg_advisory_xact_lock(2147483000, ${key}) IS NULL`;
      ready();
      await released;
    });
    await acquired;
    return { release: unlock, done: transaction };
  }
  async function lockProduct(productId: string) {
    let unlock!: () => void;
    let ready!: () => void;
    const released = new Promise<void>((resolve) => (unlock = resolve));
    const acquired = new Promise<void>((resolve) => (ready = resolve));
    const transaction = db.$transaction(async (tx) => {
      await tx.$queryRaw`SELECT id FROM "MarketProduct" WHERE id = ${productId} FOR UPDATE`;
      ready();
      await released;
    });
    await acquired;
    return { release: unlock, done: transaction };
  }
  async function makeProduct(name: string, priceMillimes = 42000n) {
    return db.marketProduct.create({
      data: {
        associationId: association.id,
        name,
        description: `Synthetic ${name}`,
        craft: 'Weaving',
        priceMillimes,
        artisanPayMillimes: priceMillimes / 2n,
        leadTimeDays: 7,
        minQuantity: 1,
        status: 'APPROVED',
        createdById: owner.id,
      },
    });
  }
  async function lifecycle(path: string, method = 'POST', body?: unknown) {
    return request(path, {
      method,
      headers,
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
  }
  function checkout(note: string, key: string, session = headers) {
    return request('/api/v1/market/cart/checkout', {
      method: 'POST',
      headers: { ...session, 'Idempotency-Key': key },
      body: JSON.stringify({ note }),
    });
  }

  const cartItem = { buyerOrgId: buyer.id, productId: product.id, quantity: 1 };
  await db.marketCartItem.create({ data: cartItem });
  const rollbackNote = 'Checkout rollback fixture';
  const rollbackKey = 'market-test-rollback-key';
  // A local-only constraint forces the nested event write to fail during order creation.
  await db.$executeRaw`ALTER TABLE "MarketOrderEvent" ADD CONSTRAINT "checkout_fixture_reject_event" CHECK ("title" <> 'Request sent') NOT VALID`;
  try {
    const rejected = await checkout(rollbackNote, rollbackKey);
    assert.equal(rejected.status, 500);
    await rejected.body?.cancel();
    assert.equal(await db.marketOrder.count({ where: { buyerOrgId: buyer.id } }), 0);
    assert.equal(await db.marketCartItem.count({ where: cartItem }), 1);
    assert.equal(await db.commandOutcome.count({ where: { resourceId: buyer.id } }), 0);
  } finally {
    await db.$executeRaw`ALTER TABLE "MarketOrderEvent" DROP CONSTRAINT "checkout_fixture_reject_event"`;
  }
  const recovered = await checkout(rollbackNote, rollbackKey);
  assert.equal(recovered.status, 201);
  await recovered.body?.cancel();

  await db.marketCartItem.create({ data: cartItem });
  const mutationNote = 'Concurrent cart mutation fixture';
  const [converted, mutation] = await Promise.all([
    checkout(mutationNote, 'market-test-mutation-key'),
    request(`/api/v1/market/cart/${product.id}`, {
      method: 'PUT',
      headers,
      body: JSON.stringify({ quantity: 3 }),
    }),
  ]);
  assert.equal(converted.status, 201);
  assert.equal(mutation.status, 200);
  await Promise.all([converted.body?.cancel(), mutation.body?.cancel()]);
  const convertedOrder = await db.marketOrder.findFirstOrThrow({
    where: { buyerOrgId: buyer.id, note: mutationNote },
    include: { items: true },
  });
  const remaining = await db.marketCartItem.findFirst({ where: { buyerOrgId: buyer.id } });
  assert.equal(convertedOrder.items.length, 1);
  assert.equal(
    convertedOrder.totalMillimes,
    product.priceMillimes * BigInt(convertedOrder.items[0].quantity),
  );
  assert.deepEqual(
    [convertedOrder.items[0].quantity, remaining?.quantity ?? 0],
    remaining ? [1, 3] : [3, 0],
  );
  await db.marketCartItem.deleteMany({ where: { buyerOrgId: buyer.id } });

  if (otherAccount) {
    const otherOwner = await db.user.findUniqueOrThrow({ where: { email: otherAccount.email } });
    const otherBuyer = await createBuyer(otherOwner.id, otherAccount.email, 'checkout-other-buyer');
    const otherHeaders = await signIn(otherAccount);
    await db.marketCartItem.createMany({
      data: [cartItem, { ...cartItem, buyerOrgId: otherBuyer.id }],
    });
    const note = 'Independent buyer checkout fixture';
    const key = 'market-test-scope-key';
    const results = await Promise.all([checkout(note, key), checkout(note, key, otherHeaders)]);
    for (const response of results) {
      assert.equal(response.status, 201);
      await response.body?.cancel();
    }
    const orders = await db.marketOrder.findMany({ where: { note }, include: { items: true } });
    assert.deepEqual(
      orders.map(({ buyerOrgId }) => buyerOrgId).sort(),
      [buyer.id, otherBuyer.id].sort(),
    );
    assert.ok(
      orders.every(
        ({ items, totalMillimes }) =>
          items.length === 1 &&
          items[0].productId === product.id &&
          items[0].quantity === 1 &&
          totalMillimes === product.priceMillimes,
      ),
    );
    assert.equal(
      await db.marketCartItem.count({ where: { buyerOrgId: { in: [buyer.id, otherBuyer.id] } } }),
      0,
    );

    // Both checkout transactions reach the database gate while holding compatible
    // FOR SHARE product locks. The third request proves a lifecycle write conflicts.
    const sharedProduct = await makeProduct('Shared lock product');
    await db.marketCartItem.createMany({
      data: [
        { buyerOrgId: buyer.id, productId: sharedProduct.id, quantity: 1 },
        { buyerOrgId: otherBuyer.id, productId: sharedProduct.id, quantity: 2 },
      ],
    });
    const sharedGate = await gate(3);
    const sharedNote = 'P3A_GATE:compatible-buyers';
    const sharedCheckouts = [
      checkout(sharedNote, 'phase3a-compatible-a', headers),
      checkout(sharedNote, 'phase3a-compatible-b', otherHeaders),
    ];
    await waitForLockWait('MarketOrder', 2);
    const sharedArchive = lifecycle(`/api/v1/market/products/${sharedProduct.id}/archive`);
    await waitForLockWait('MarketProduct');
    sharedGate.release();
    await sharedGate.done;
    const sharedResults = await Promise.all([...sharedCheckouts, sharedArchive]);
    assert.deepEqual(
      sharedResults.map((response) => response.status),
      [201, 201, 200],
    );
    await Promise.all(sharedResults.map((response) => response.body?.cancel()));
    const sharedOrders = await db.marketOrder.findMany({
      where: { buyerOrgId: { in: [buyer.id, otherBuyer.id] }, note: sharedNote },
      include: { items: true, events: true },
    });
    assert.equal(sharedOrders.length, 2);
    assert.deepEqual(sharedOrders.map((order) => order.items[0]?.quantity).sort(), [1, 2]);
    assert.ok(
      sharedOrders.every(
        (order) =>
          order.items.length === 1 &&
          order.items[0]?.productId === sharedProduct.id &&
          order.items[0]?.unitPriceMillimes === sharedProduct.priceMillimes &&
          order.events.length === 1,
      ),
    );
    assert.equal(
      await db.marketProduct
        .findUniqueOrThrow({ where: { id: sharedProduct.id } })
        .then((p) => p.status),
      'ARCHIVED',
    );
    assert.equal(await db.marketCartItem.count({ where: { productId: sharedProduct.id } }), 0);
  }

  const rounds = [];
  const counts = [...Array(reports ? 100 : 1).fill(2), 5, 10, 2];
  for (const [round, concurrency] of counts.entries()) {
    const sharedKey = round === counts.length - 1;
    const note = `Synthetic checkout race ${round}`;
    await db.marketCartItem.create({
      data: { buyerOrgId: buyer.id, productId: product.id, quantity: 1 },
    });
    const arrivals = await Promise.all(
      Array.from({ length: concurrency }, async (_, index) => {
        const response = await request('/api/v1/market/cart/checkout', {
          method: 'POST',
          headers: {
            ...headers,
            'Idempotency-Key': `market-test-key-${round}-${sharedKey ? 0 : index}`,
          },
          body: JSON.stringify({ note }),
        });
        const body = await response.json();
        return { status: response.status, orderIds: body.orderIds ?? [], code: body.code };
      }),
    );
    const orders = await db.marketOrder.findMany({
      where: { buyerOrgId: buyer.id, note },
      include: { items: true },
    });
    const cartCount = await db.marketCartItem.count({ where: { buyerOrgId: buyer.id } });
    const distinctResponseIds = new Set(arrivals.flatMap(({ orderIds }) => orderIds));
    const order = orders[0];
    const eventCount = order
      ? await db.marketOrderEvent.count({ where: { orderId: order.id } })
      : 0;
    if (sharedKey) {
      assert.ok(arrivals.every(({ status }) => status === 201));
      for (const samePayload of [true, false]) {
        const retry = await request('/api/v1/market/cart/checkout', {
          method: 'POST',
          headers: {
            ...headers,
            'Idempotency-Key': `market-test-key-${round}-0`,
          },
          body: JSON.stringify({ note: samePayload ? note : 'Different retry payload' }),
        });
        assert.equal(retry.status, samePayload ? 201 : 409);
        const body = await retry.json();
        if (samePayload) assert.deepEqual(body.orderIds, [order.id]);
        else assert.equal(body.code, 'IDEMPOTENCY_CONFLICT');
      }
      assert.equal(await db.marketOrder.count({ where: { buyerOrgId: buyer.id, note } }), 1);
    } else {
      assert.equal(arrivals.filter(({ status }) => status === 201).length, 1);
    }
    const notificationCount = order
      ? await db.marketNotification.count({
          where: { userId: owner.id, link: `/orders/${order.id}` },
        })
      : 0;
    const passed =
      orders.length === 1 &&
      eventCount === 1 &&
      notificationCount === 1 &&
      cartCount === 0 &&
      distinctResponseIds.size === 1 &&
      distinctResponseIds.has(order.id) &&
      order.items.length === 1 &&
      order.items[0].productId === product.id &&
      order.items[0].quantity === 1 &&
      order.totalMillimes === product.priceMillimes &&
      arrivals.every(
        ({ status, code }) => status === 201 || (status === 409 && code === 'CART_EMPTY'),
      );
    rounds.push({
      statuses: arrivals.map(({ status, code }) => ({ status, code })),
      persistedOrders: orders.length,
      remainingCartLines: cartCount,
      passed,
    });
  }
  if (reports)
    await writeFile(join(reports, 'checkout-race.json'), JSON.stringify(rounds, null, 2));
  assert.ok(
    rounds.every(({ passed }) => passed),
    'Concurrent marketplace submissions must persist exactly one order per cart',
  );

  async function verifyCheckoutWinsLifecycle(action: 'archive' | 'edit' | 'reject', label: string) {
    const target = await makeProduct(`Checkout wins ${label}`);
    await db.marketCartItem.create({
      data: { buyerOrgId: buyer.id, productId: target.id, quantity: 2 },
    });
    const note = `P3A_GATE:${label}`;
    const held = await gate(3);
    const pendingCheckout = checkout(note, `phase3a-${label}-first`);
    await waitForLockWait('MarketOrder');
    let path = `/api/v1/market/products/${target.id}/archive`;
    let method = 'POST';
    let body: unknown;
    if (action === 'edit') {
      path = `/api/v1/market/products/${target.id}`;
      method = 'PUT';
      body = {
        name: `Edited ${label}`,
        description: 'Edited synthetic product',
        craft: 'Weaving',
        price: '45.000',
        artisanPay: '22.500',
        leadTimeDays: 9,
        minQuantity: 1,
      };
    } else if (action === 'reject') {
      path = `/api/v1/market/products/${target.id}/review`;
      body = { decision: 'REJECT', note: 'Fails quality review' };
    }
    const pendingLifecycle = lifecycle(path, method, body);
    await waitForLockWait('MarketProduct');
    held.release();
    await held.done;
    const [checkoutResponse, lifecycleResponse] = await Promise.all([
      pendingCheckout,
      pendingLifecycle,
    ]);
    assert.equal(checkoutResponse.status, 201, `${label}: checkout serialized first`);
    assert.equal(lifecycleResponse.status, 200);
    await Promise.all([checkoutResponse.body?.cancel(), lifecycleResponse.body?.cancel()]);
    const order = await db.marketOrder.findFirstOrThrow({
      where: { buyerOrgId: buyer.id, note },
      include: { items: true, events: true },
    });
    assert.equal(order.items.length, 1);
    assert.equal(order.items[0]?.productId, target.id);
    assert.equal(order.items[0]?.quantity, 2);
    assert.equal(order.items[0]?.unitPriceMillimes, target.priceMillimes);
    assert.equal(order.totalMillimes, target.priceMillimes * 2n);
    assert.equal(order.events.length, 1);
    assert.equal(
      await db.marketNotification.count({
        where: { userId: owner.id, link: `/orders/${order.id}` },
      }),
      1,
    );
    const after = await db.marketProduct.findUniqueOrThrow({ where: { id: target.id } });
    assert.equal(
      after.status,
      action === 'archive' ? 'ARCHIVED' : action === 'edit' ? 'PENDING_REVIEW' : 'REJECTED',
    );
    if (action === 'edit') assert.equal(after.priceMillimes, 45000n);
    assert.equal(await db.marketCartItem.count({ where: { productId: target.id } }), 0);
  }

  await verifyCheckoutWinsLifecycle('archive', 'checkout-archive-wins');
  await verifyCheckoutWinsLifecycle('edit', 'checkout-edit-wins');
  await verifyCheckoutWinsLifecycle('reject', 'checkout-reject-wins');

  // Archive queued first owns the conflicting row lock; checkout then sees an empty eligible cart.
  const archiveFirstProduct = await makeProduct('Archive wins checkout');
  const notificationsBeforeArchiveFirst = await db.marketNotification.count({
    where: { userId: owner.id },
  });
  await db.marketCartItem.create({
    data: { buyerOrgId: buyer.id, productId: archiveFirstProduct.id, quantity: 1 },
  });
  const archiveFirstLock = await lockProduct(archiveFirstProduct.id);
  const archiveFirst = lifecycle(`/api/v1/market/products/${archiveFirstProduct.id}/archive`);
  await waitForLockWait('MarketProduct');
  const checkoutAfterArchive = checkout('Checkout after archive', 'phase3a-archive-first-checkout');
  await waitForLockWait('FOR SHARE OF p');
  archiveFirstLock.release();
  await archiveFirstLock.done;
  const [archiveFirstResponse, checkoutAfterResponse] = await Promise.all([
    archiveFirst,
    checkoutAfterArchive,
  ]);
  assert.equal(archiveFirstResponse.status, 200);
  assert.equal(checkoutAfterResponse.status, 409);
  const checkoutAfterBody = await checkoutAfterResponse.json();
  assert.equal(checkoutAfterBody.code, 'CART_EMPTY');
  await archiveFirstResponse.body?.cancel();
  assert.equal(
    (await db.marketProduct.findUniqueOrThrow({ where: { id: archiveFirstProduct.id } })).status,
    'ARCHIVED',
  );
  assert.equal(
    await db.marketOrder.count({ where: { buyerOrgId: buyer.id, note: 'Checkout after archive' } }),
    0,
  );
  assert.equal(
    await db.marketOrderEvent.count({
      where: { order: { buyerOrgId: buyer.id, note: 'Checkout after archive' } },
    }),
    0,
  );
  assert.equal(
    await db.marketNotification.count({ where: { userId: owner.id } }),
    notificationsBeforeArchiveFirst,
  );
  assert.equal(await db.marketCartItem.count({ where: { productId: archiveFirstProduct.id } }), 0);

  async function verifyArchiveWinsCartMutation(quantityUpdate: boolean) {
    const target = await makeProduct(
      quantityUpdate ? 'Archive wins quantity update' : 'Archive wins cart insert',
    );
    if (quantityUpdate) {
      await db.marketCartItem.create({
        data: { buyerOrgId: buyer.id, productId: target.id, quantity: 1 },
      });
    }
    const held = await lockProduct(target.id);
    const pendingArchive = lifecycle(`/api/v1/market/products/${target.id}/archive`);
    await waitForLockWait('MarketProduct');
    const pendingCart = request(`/api/v1/market/cart/${target.id}`, {
      method: 'PUT',
      headers,
      body: JSON.stringify({ quantity: quantityUpdate ? 4 : 1 }),
    });
    await waitForLockWait('FOR SHARE');
    held.release();
    await held.done;
    const [archiveResponse, cartResponse] = await Promise.all([pendingArchive, pendingCart]);
    assert.equal(archiveResponse.status, 200);
    assert.equal(cartResponse.status, 404);
    await Promise.all([archiveResponse.body?.cancel(), cartResponse.body?.cancel()]);
    assert.equal(
      (await db.marketProduct.findUniqueOrThrow({ where: { id: target.id } })).status,
      'ARCHIVED',
    );
    assert.equal(await db.marketCartItem.count({ where: { productId: target.id } }), 0);
  }
  await verifyArchiveWinsCartMutation(false);
  await verifyArchiveWinsCartMutation(true);

  async function verifyCartMutationWinsArchive(quantityUpdate: boolean) {
    const target = await makeProduct(
      quantityUpdate ? 'Quantity update wins archive' : 'Cart insert wins archive',
    );
    if (quantityUpdate) {
      await db.marketCartItem.create({
        data: { buyerOrgId: buyer.id, productId: target.id, quantity: 1 },
      });
    }
    await db.$executeRaw`INSERT INTO "Phase3aCartGate" ("buyerOrgId", "productId") VALUES (${buyer.id}, ${target.id})`;
    const held = await gate(4);
    const pendingCart = request(`/api/v1/market/cart/${target.id}`, {
      method: 'PUT',
      headers,
      body: JSON.stringify({ quantity: quantityUpdate ? 4 : 1 }),
    });
    await waitForLockWait('MarketCartItem');
    const pendingArchive = lifecycle(`/api/v1/market/products/${target.id}/archive`);
    await waitForLockWait('MarketProduct');
    held.release();
    await held.done;
    const [cartResponse, archiveResponse] = await Promise.all([pendingCart, pendingArchive]);
    assert.equal(cartResponse.status, 200);
    assert.equal(archiveResponse.status, 200);
    await Promise.all([cartResponse.body?.cancel(), archiveResponse.body?.cancel()]);
    assert.equal(
      (await db.marketProduct.findUniqueOrThrow({ where: { id: target.id } })).status,
      'ARCHIVED',
    );
    assert.equal(await db.marketCartItem.count({ where: { productId: target.id } }), 0);
    await db.$executeRaw`DELETE FROM "Phase3aCartGate" WHERE "productId" = ${target.id}`;
  }
  await verifyCartMutationWinsArchive(false);
  await verifyCartMutationWinsArchive(true);

  // Lifecycle requests queued against the same row commit in a defined order and do not deadlock.
  const overlap = await makeProduct('Overlapping lifecycle transitions');
  await db.marketCartItem.create({
    data: { buyerOrgId: buyer.id, productId: overlap.id, quantity: 1 },
  });
  const overlapLock = await lockProduct(overlap.id);
  const firstLifecycle = lifecycle(`/api/v1/market/products/${overlap.id}/archive`);
  await waitForLockWait('MarketProduct');
  const secondLifecycle = lifecycle(`/api/v1/market/products/${overlap.id}/review`, 'POST', {
    decision: 'REJECT',
    note: 'Lifecycle overlap test',
  });
  await waitForLockWait('FOR UPDATE');
  overlapLock.release();
  await overlapLock.done;
  const overlapResults = await Promise.all([firstLifecycle, secondLifecycle]);
  assert.deepEqual(
    overlapResults.map((response) => response.status),
    [200, 200],
  );
  await Promise.all(overlapResults.map((response) => response.body?.cancel()));
  assert.equal(
    (await db.marketProduct.findUniqueOrThrow({ where: { id: overlap.id } })).status,
    'REJECTED',
  );
  assert.equal(await db.marketCartItem.count({ where: { productId: overlap.id } }), 0);

  // A failed cart cleanup must roll back the lifecycle state transition with it.
  const rollbackProduct = await makeProduct('Lifecycle rollback product');
  await db.marketCartItem.create({
    data: { buyerOrgId: buyer.id, productId: rollbackProduct.id, quantity: 1 },
  });
  await db.$executeRaw`INSERT INTO "Phase3aCartGate" ("buyerOrgId", "productId") VALUES (${buyer.id}, ${rollbackProduct.id})`;
  await db.$executeRawUnsafe(`CREATE FUNCTION "phase3a_delete_fail_fn"() RETURNS trigger
    LANGUAGE plpgsql AS $$ BEGIN
      IF EXISTS (SELECT 1 FROM "Phase3aCartGate" g
        WHERE g."buyerOrgId" = OLD."buyerOrgId" AND g."productId" = OLD."productId") THEN
        RAISE EXCEPTION 'phase3a lifecycle rollback fixture';
      END IF;
      RETURN OLD;
    END $$`);
  await db.$executeRawUnsafe(`CREATE TRIGGER "phase3a_delete_fail"
    BEFORE DELETE ON "MarketCartItem" FOR EACH ROW EXECUTE FUNCTION "phase3a_delete_fail_fn"()`);
  try {
    const failedArchive = await lifecycle(`/api/v1/market/products/${rollbackProduct.id}/archive`);
    assert.equal(failedArchive.status, 500);
    await failedArchive.body?.cancel();
  } finally {
    await db.$executeRawUnsafe(`DROP TRIGGER "phase3a_delete_fail" ON "MarketCartItem"`);
    await db.$executeRawUnsafe(`DROP FUNCTION "phase3a_delete_fail_fn"()`);
    await db.$executeRaw`DELETE FROM "Phase3aCartGate" WHERE "productId" = ${rollbackProduct.id}`;
  }
  assert.equal(
    (await db.marketProduct.findUniqueOrThrow({ where: { id: rollbackProduct.id } })).status,
    'APPROVED',
  );
  assert.equal(await db.marketCartItem.count({ where: { productId: rollbackProduct.id } }), 1);

  // The persisted idempotency result wins over later product state; no second order is made.
  const replayProduct = await makeProduct('Replay after archive');
  await db.marketCartItem.create({
    data: { buyerOrgId: buyer.id, productId: replayProduct.id, quantity: 1 },
  });
  const replayKey = 'phase3a-replay-after-archive';
  const replayNote = 'Phase 3A replay fixture';
  const initialReplay = await checkout(replayNote, replayKey);
  assert.equal(initialReplay.status, 201);
  const initialBody = await initialReplay.json();
  await lifecycle(`/api/v1/market/products/${replayProduct.id}/archive`).then(async (response) => {
    assert.equal(response.status, 200);
    await response.body?.cancel();
  });
  const replay = await checkout(replayNote, replayKey);
  assert.equal(replay.status, 201);
  assert.deepEqual((await replay.json()).orderIds, initialBody.orderIds);
  assert.equal(
    await db.marketOrder.count({ where: { buyerOrgId: buyer.id, note: replayNote } }),
    1,
  );

  // Current behavior is partial checkout: approved lines are ordered and ineligible lines are dropped.
  const eligible = await makeProduct('Partial checkout eligible line');
  const ineligible = await makeProduct('Partial checkout archived line');
  await db.marketProduct.update({ where: { id: ineligible.id }, data: { status: 'ARCHIVED' } });
  await db.marketCartItem.createMany({
    data: [
      { buyerOrgId: buyer.id, productId: eligible.id, quantity: 2 },
      { buyerOrgId: buyer.id, productId: ineligible.id, quantity: 5 },
    ],
  });
  const partialNote = 'Phase 3A partial checkout semantics';
  const partial = await checkout(partialNote, 'phase3a-partial-checkout');
  assert.equal(partial.status, 201);
  const partialBody = await partial.json();
  const partialOrder = await db.marketOrder.findFirstOrThrow({
    where: { buyerOrgId: buyer.id, note: partialNote },
    include: { items: true, events: true },
  });
  assert.deepEqual(
    partialOrder.items.map((item) => [item.productId, item.quantity]),
    [[eligible.id, 2]],
  );
  assert.equal(partialOrder.totalMillimes, eligible.priceMillimes * 2n);
  assert.equal(partialOrder.events.length, 1);
  assert.deepEqual(partialBody.orderIds, [partialOrder.id]);
  assert.equal(await db.marketCartItem.count({ where: { buyerOrgId: buyer.id } }), 0);

  const multiFirst = await makeProduct('Multi product checkout first', 31000n);
  const multiSecond = await makeProduct('Multi product checkout second', 57000n);
  await db.marketCartItem.createMany({
    data: [
      { buyerOrgId: buyer.id, productId: multiFirst.id, quantity: 2 },
      { buyerOrgId: buyer.id, productId: multiSecond.id, quantity: 3 },
    ],
  });
  const multiNote = 'Phase 3A multiple products';
  const multiResponse = await checkout(multiNote, 'phase3a-multiple-products');
  assert.equal(multiResponse.status, 201);
  const multiBody = await multiResponse.json();
  const multiOrder = await db.marketOrder.findFirstOrThrow({
    where: { buyerOrgId: buyer.id, note: multiNote },
    include: { items: true, events: true },
  });
  assert.deepEqual(multiBody.orderIds, [multiOrder.id]);
  assert.deepEqual(
    multiOrder.items
      .map((item) => [item.productId, item.quantity])
      .sort((a, b) => String(a[0]).localeCompare(String(b[0]))),
    [
      [multiFirst.id, 2],
      [multiSecond.id, 3],
    ].sort((a, b) => String(a[0]).localeCompare(String(b[0]))),
  );
  assert.equal(
    multiOrder.totalMillimes,
    multiFirst.priceMillimes * 2n + multiSecond.priceMillimes * 3n,
  );
  assert.equal(multiOrder.events.length, 1);
  assert.equal(await db.marketCartItem.count({ where: { buyerOrgId: buyer.id } }), 0);

  await db.$executeRawUnsafe(`DROP TRIGGER "phase3a_cart_gate" ON "MarketCartItem"`);
  await db.$executeRawUnsafe(`DROP FUNCTION "phase3a_cart_gate_fn"()`);
  await db.$executeRawUnsafe(`DROP TRIGGER "phase3a_order_gate" ON "MarketOrder"`);
  await db.$executeRawUnsafe(`DROP FUNCTION "phase3a_order_gate_fn"()`);
  await db.$executeRawUnsafe(`DROP TABLE "Phase3aCartGate"`);
}
