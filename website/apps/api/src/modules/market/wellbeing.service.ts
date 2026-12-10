import { Inject, Injectable } from '@nestjs/common';
import type {
  AssociationWellbeingView,
  MyWellbeingView,
  WellbeingAlertView,
  WellbeingState,
} from '@nasj/contracts';
import { fail } from '../../common/errors.js';
import type { Actor } from '../../common/identity.js';
import { logger } from '../../common/logging.js';
import { APP_CONFIG, type AppConfig } from '../../config/env.js';
import { PrismaService } from '../../database/prisma.service.js';
import { AccessService } from '../foundation/access.service.js';
import { MailService } from '../mail/mail.service.js';

// An artisane's wellbeing from her bracelet: heart rate, blood pressure, oxygen and temperature,
// read about once a minute, with the bracelet's position.
//
// The bracelet does not send readings to the platform yet (iot repository: "device-to-application
// communication is deferred"), so readings are produced here, by `reading()`, and every row is
// stored with source = 'SIMULATED', and only when WELLBEING_DEMO_ENABLED is on. Replace `reading()` with the bracelet's upload when it
// exists. `pnpm wellbeing:set <email or name> <FINE|NOT_OK|DANGER>` changes what a woman's
// bracelet reports, for a demonstration.
//
// Privacy: she sees her own readings. Her association sees only her state, and her location
// while a danger alert is open. Nobody else sees any of it.

export type Scenario = WellbeingState;
export type Vitals = {
  heartRate: number;
  systolic: number;
  diastolic: number;
  oxygen: number;
  temperatureTenths: number;
};
type Range = readonly [number, number];
const ranges: Record<Scenario, Record<keyof Vitals, Range>> = {
  FINE: {
    heartRate: [64, 84],
    systolic: [108, 126],
    diastolic: [68, 82],
    oxygen: [96, 99],
    temperatureTenths: [363, 372],
  },
  // Tired or unwell: fast pulse, high blood pressure, a little fever.
  NOT_OK: {
    heartRate: [104, 118],
    systolic: [142, 156],
    diastolic: [91, 98],
    oxygen: [93, 94],
    temperatureTenths: [377, 384],
  },
  // Fainting: slow pulse, low blood pressure, low oxygen.
  DANGER: {
    heartRate: [36, 43],
    systolic: [70, 82],
    diastolic: [42, 52],
    oxygen: [84, 88],
    temperatureTenths: [352, 360],
  },
};

/** The state from the readings alone (the same rules apply to real bracelet data). */
export function stateOf(v: Vitals): WellbeingState {
  if (v.heartRate < 45 || v.heartRate > 140 || v.systolic < 85 || v.oxygen < 90) return 'DANGER';
  if (
    v.heartRate < 55 ||
    v.heartRate > 100 ||
    v.systolic >= 140 ||
    v.diastolic >= 90 ||
    v.oxygen < 95 ||
    v.temperatureTenths >= 376
  )
    return 'NOT_OK';
  return 'FINE';
}

/** One reading in the given scenario; `random` is injectable for tests. */
export function reading(scenario: Scenario, random: () => number = Math.random): Vitals {
  const pick = ([low, high]: Range) => low + Math.floor(random() * (high - low + 1));
  const r = ranges[scenario];
  return {
    heartRate: pick(r.heartRate),
    systolic: pick(r.systolic),
    diastolic: pick(r.diastolic),
    oxygen: pick(r.oxygen),
    temperatureTenths: pick(r.temperatureTenths),
  };
}

// Where a woman lives, from her profile's region (a town near it), plus a small offset per woman
// so two women never share a point.
const places: [RegExp, number, number][] = [
  [/nabeul|cap bon|coastal|coast|sahel|hammamet/i, 36.4561, 10.7376],
  [/bizerte|north/i, 37.2744, 9.8739],
  [/sfax/i, 34.7406, 10.7603],
  [/sousse/i, 35.8256, 10.6084],
  [/kairouan|centr/i, 35.6781, 10.0963],
  [/gab[eè]s|south|djerba|medenine/i, 33.8815, 10.0982],
];
export function homeOf(region: string, id: string) {
  const [, lat, lon] = places.find(([pattern]) => pattern.test(region)) ?? ['', 36.8065, 10.1815];
  let hash = 0;
  for (const char of id) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return {
    latitude: Number((lat + ((hash % 200) - 100) / 10000).toFixed(5)),
    longitude: Number((lon + (((hash >> 8) % 200) - 100) / 10000).toFixed(5)),
  };
}

const FRESH_MS = 60_000;
const DAY_MS = 86_400_000;
const KEEP_DAYS = 8;
const order: Record<WellbeingState, number> = { FINE: 0, NOT_OK: 1, DANGER: 2 };

@Injectable()
export class WellbeingService {
  constructor(
    @Inject(PrismaService) private readonly db: PrismaService,
    @Inject(AccessService) private readonly access: AccessService,
    @Inject(MailService) private readonly mail: MailService,
    @Inject(APP_CONFIG) private readonly config: AppConfig,
  ) {}

  /** Latest reading for each woman, taking a new one when the last is over a minute old. */
  private async refresh(women: { id: string; region: string; displayName: string }[]) {
    const latest = new Map<string, Awaited<ReturnType<typeof this.lastReading>>>();
    for (const woman of women) {
      let last = await this.lastReading(woman.id);
      // Never invent a health state for a real woman: readings are made only for a demonstration.
      if (!this.config.WELLBEING_DEMO_ENABLED) continue;
      if (!last || Date.now() - last.recordedAt.getTime() > FRESH_MS) {
        // The demo script may write her first reading before she ever opens her page.
        const earlier = await this.db.artisaneVitals.count({
          where: {
            artisanProfileId: woman.id,
            recordedAt: { lt: new Date(Date.now() - DAY_MS) },
          },
        });
        if (!earlier) await this.backfill(woman.id, woman.region);
        const scenario = (last?.scenario as Scenario | undefined) ?? 'FINE';
        const vitals = reading(scenario);
        last = await this.db.artisaneVitals.create({
          data: {
            artisanProfileId: woman.id,
            ...vitals,
            state: stateOf(vitals),
            scenario,
            ...homeOf(woman.region, woman.id),
          },
        });
      }
      latest.set(woman.id, last);
      await this.followAlert(woman, last);
    }
    await this.db.artisaneVitals.deleteMany({
      where: {
        artisanProfileId: { in: women.map((w) => w.id) },
        recordedAt: { lt: new Date(Date.now() - KEEP_DAYS * DAY_MS) },
      },
    });
    return latest;
  }
  private lastReading(artisanProfileId: string) {
    return this.db.artisaneVitals.findFirst({
      where: { artisanProfileId },
      orderBy: { recordedAt: 'desc' },
    });
  }
  /** A new bracelet starts with one reading a day for the past week, so the week is not empty. */
  private async backfill(artisanProfileId: string, region: string) {
    const home = homeOf(region, artisanProfileId);
    const now = Date.now();
    await this.db.artisaneVitals.createMany({
      data: [6, 5, 4, 3, 2, 1].map((daysAgo) => {
        // One tiring day in the week, so the calendar is not all the same.
        const scenario: Scenario = daysAgo === 3 ? 'NOT_OK' : 'FINE';
        const vitals = reading(scenario);
        return {
          artisanProfileId,
          recordedAt: new Date(now - daysAgo * DAY_MS),
          ...vitals,
          state: stateOf(vitals),
          scenario: 'FINE',
          ...home,
        };
      }),
    });
  }
  /** Opens an alert when she is in danger, closes it when she is better. */
  private async followAlert(
    woman: { id: string; displayName: string },
    last: { state: string; latitude: number; longitude: number },
  ) {
    const open = await this.db.artisaneWellbeingAlert.findFirst({
      where: { artisanProfileId: woman.id, closedAt: null },
    });
    if (last.state !== 'DANGER') {
      if (open)
        await this.db.artisaneWellbeingAlert.update({
          where: { id: open.id },
          data: { closedAt: new Date() },
        });
      return;
    }
    if (open) return;
    const management = await this.db.artisanManagement.findFirst({
      where: { artisanProfileId: woman.id, endedAt: null },
      select: { organizationId: true },
    });
    if (!management) return;
    try {
      await this.db.artisaneWellbeingAlert.create({
        data: {
          artisanProfileId: woman.id,
          organizationId: management.organizationId,
          latitude: last.latitude,
          longitude: last.longitude,
        },
      });
    } catch {
      return; // another request opened it at the same moment (one open alert per woman)
    }
    await this.alertAssociation(management.organizationId, woman.displayName);
  }
  private async alertAssociation(organizationId: string, name: string) {
    try {
      const staff = await this.db.organizationMember.findMany({
        where: {
          organizationId,
          status: 'ACTIVE',
          user: { status: 'ACTIVE' },
          roles: { some: { role: { not: 'ARTISAN' } } },
        },
        select: { user: { select: { id: true, email: true } } },
      });
      const title = `An artisane may be in danger: ${name}`;
      const link = '/association/wellbeing';
      await this.db.marketNotification.createMany({
        data: staff.map((m) => ({ userId: m.user.id, title, link })),
      });
      const url = new URL(link, this.config.PUBLIC_APP_URL).toString();
      for (const m of staff)
        this.mail.sendAction(m.user.email, title, {
          title,
          intro: 'Her bracelet shows she may be unwell. Open NASJ to see where she is.',
          label: 'Open NASJ',
          url,
        });
    } catch (error) {
      logger.warn({ category: 'WELLBEING_ALERT', error: String(error) }, 'Alert failed');
    }
  }

  // Her own readings.
  async mine(actor: Actor): Promise<MyWellbeingView> {
    const context = await this.access.context(actor);
    const id = context.linkedArtisanProfileId;
    if (!context.personas.includes('ARTISAN') || !id)
      fail(403, 'FORBIDDEN', 'Only an artisane with her own login can see this page.');
    const woman = await this.db.artisanProfile.findUniqueOrThrow({
      where: { id },
      select: { id: true, region: true, displayName: true },
    });
    const last = (await this.refresh([woman])).get(id);
    if (!last) fail(404, 'NO_READING', 'Your bracelet has not sent anything yet.');
    const since = new Date(Date.now() - 6 * DAY_MS);
    since.setUTCHours(0, 0, 0, 0);
    const rows = await this.db.artisaneVitals.findMany({
      where: { artisanProfileId: id, recordedAt: { gte: since } },
      select: { recordedAt: true, state: true },
    });
    const worst = new Map<string, WellbeingState>();
    for (const row of rows) {
      const key = row.recordedAt.toISOString().slice(0, 10);
      const state = row.state as WellbeingState;
      const before = worst.get(key);
      if (!before || order[state] > order[before]) worst.set(key, state);
    }
    const week = Array.from({ length: 7 }, (_, i) => {
      const key = new Date(since.getTime() + i * DAY_MS).toISOString().slice(0, 10);
      return { day: key, state: worst.get(key) ?? null };
    });
    return {
      state: last.state as WellbeingState,
      at: last.recordedAt.toISOString(),
      heartRate: last.heartRate,
      pressure: `${last.systolic}/${last.diastolic}`,
      oxygen: last.oxygen,
      temperature: (last.temperatureTenths / 10).toFixed(1),
      week,
      bracelet: { connected: true, lastSync: last.recordedAt.toISOString() },
    };
  }

  // Her association: the state of each woman, nothing else; her location during an alert.
  private async associationWomen(actor: Actor) {
    const context = await this.access.context(actor);
    const organizationId = context.coordinatorOrganizationId;
    if (!organizationId) fail(403, 'FORBIDDEN', 'An approved association membership is required.');
    const women = await this.db.artisanProfile.findMany({
      where: { managements: { some: { organizationId, endedAt: null } } },
      select: { id: true, region: true, displayName: true },
      orderBy: { displayName: 'asc' },
      take: 200,
    });
    return { organizationId, women };
  }
  async association(actor: Actor): Promise<AssociationWellbeingView> {
    const { organizationId, women } = await this.associationWomen(actor);
    const latest = await this.refresh(women);
    const alerts = await this.db.artisaneWellbeingAlert.findMany({
      where: { organizationId, closedAt: null },
    });
    const alertOf = new Map(alerts.map((a) => [a.artisanProfileId, a]));
    const view = women.map((woman) => {
      const last = latest.get(woman.id);
      const alert = alertOf.get(woman.id);
      return {
        id: woman.id,
        name: woman.displayName,
        state: (last?.state as WellbeingState | undefined) ?? null,
        since: last?.recordedAt.toISOString() ?? null,
        alert: alert
          ? {
              id: alert.id,
              openedAt: alert.openedAt.toISOString(),
              acknowledged: Boolean(alert.acknowledgedAt),
              location: { latitude: alert.latitude, longitude: alert.longitude },
            }
          : null,
      };
    });
    // Danger first, then not okay, then fine.
    view.sort((a, b) => order[b.state ?? 'FINE'] - order[a.state ?? 'FINE']);
    return { women: view };
  }
  /** Open alerts for the banner on every page of the association. */
  async alerts(actor: Actor): Promise<WellbeingAlertView[]> {
    const { organizationId, women } = await this.associationWomen(actor);
    await this.refresh(women);
    const rows = await this.db.artisaneWellbeingAlert.findMany({
      where: { organizationId, closedAt: null },
      include: { artisanProfile: { select: { displayName: true } } },
      orderBy: { openedAt: 'asc' },
    });
    return rows.map((row) => ({
      id: row.id,
      name: row.artisanProfile.displayName,
      openedAt: row.openedAt.toISOString(),
      acknowledged: Boolean(row.acknowledgedAt),
      location: { latitude: row.latitude, longitude: row.longitude },
    }));
  }
  /** "I'm on it": the banner stops for this alert; the danger stays on the wellbeing page. */
  async acknowledge(actor: Actor, id: string) {
    const { organizationId } = await this.associationWomen(actor);
    const moved = await this.db.artisaneWellbeingAlert.updateMany({
      where: { id, organizationId, closedAt: null, acknowledgedAt: null },
      data: { acknowledgedAt: new Date(), acknowledgedById: actor.id },
    });
    if (moved.count !== 1) fail(404, 'NOT_FOUND', 'This alert is closed or already handled.');
    return { acknowledged: true };
  }
}
