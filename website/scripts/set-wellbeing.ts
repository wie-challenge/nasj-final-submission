// Demonstration: changes what one artisane's bracelet reports.
// pnpm wellbeing:set <login email or exact name> <FINE|NOT_OK|DANGER>
// The alert opens (or closes) the next time her association's pages refresh, within 20 seconds.
import { loadConfig } from '../apps/api/src/config/env.js';
import { PrismaService } from '../apps/api/src/database/prisma.service.js';
import {
  homeOf,
  reading,
  stateOf,
  type Scenario,
} from '../apps/api/src/modules/market/wellbeing.service.js';

const [who, scenario] = process.argv.slice(2).filter((value) => value !== '--');
if (!who || !['FINE', 'NOT_OK', 'DANGER'].includes(scenario ?? '')) {
  console.error('Usage: pnpm wellbeing:set <login email or exact name> <FINE|NOT_OK|DANGER>');
  process.exit(1);
}
const config = loadConfig();
if (!config.WELLBEING_DEMO_ENABLED) {
  console.error('Set WELLBEING_DEMO_ENABLED=true first: this is for demonstrations only.');
  process.exit(1);
}
const db = new PrismaService(config);
try {
  const women = await db.artisanProfile.findMany({
    where: who.includes('@') ? { user: { email: who.toLowerCase() } } : { displayName: who },
    select: { id: true, region: true, displayName: true },
  });
  const [woman] = women;
  if (!woman || women.length > 1) {
    console.error(`${women.length} artisanes match "${who}"; use her login email.`);
    process.exitCode = 1;
  } else {
    const vitals = reading(scenario as Scenario);
    await db.artisaneVitals.create({
      data: {
        artisanProfileId: woman.id,
        ...vitals,
        state: stateOf(vitals),
        scenario: scenario as Scenario,
        ...homeOf(woman.region, woman.id),
      },
    });
    console.log(`${woman.displayName}: ${scenario}`);
  }
} finally {
  await db.$disconnect();
}
