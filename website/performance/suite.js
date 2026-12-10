import { sleep } from 'k6';
import exec from 'k6/execution';
import { loopbackOrigin } from './config/environments.js';
import { thresholds } from './config/thresholds.js';
import { selectProfile } from './profiles/index.js';
import { signIn } from './scenarios/authentication.js';
import { capacityJourney, commercialReads, quotationJourney } from './scenarios/commercial.js';
import { dhmad } from './scenarios/dhmad.js';
import { request } from './scenarios/http.js';
import { marketplace } from './scenarios/marketplace.js';
import { inventoryJourney } from './scenarios/inventory.js';
import { nasouj } from './scenarios/nasouj.js';

const profile = __ENV.PERF_PROFILE;
const { options: workload, maxVUs } = selectProfile(profile, __ENV);
const fixture = JSON.parse(open('/fixture/session.json'));
const web = loopbackOrigin(fixture.web);
loopbackOrigin(fixture.api);
if (fixture.accounts.length !== maxVUs)
  throw new Error('A synthetic account is required for each VU');

export const options = {
  maxRedirects: 0,
  noCookiesReset: true,
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
  scenarios: { journeys: { ...workload, gracefulStop: '5s' } },
  thresholds: {
    ...thresholds(__ENV),
    ...(__ENV.PERF_ARRIVAL_RATE ? { dropped_iterations: ['count==0'] } : {}),
  },
};

let buyer;
let operator;
let finance;
let artisan;
const selectedJourneys = (__ENV.PERF_JOURNEYS || 'read').split(',').map((value) => value.trim());

export default function () {
  const buyerIndex = __ENV.PERF_MARKETPLACE_SAME_BUYER === 'yes' ? 0 : exec.vu.idInTest - 1;
  if (!buyer) buyer = signIn(web, fixture.accounts[buyerIndex]);
  if (buyer) {
    const iteration = exec.vu.iterationInScenario;
    if (selectedJourneys.includes('read')) {
      if (profile === 'smoke' || iteration % 8 === 0) {
        if (!fixture.apiOnly)
          request(web, '/', 'frontend', { valid: (res) => res.body.includes('NASJ') });
        request(web, '/api/health/ready', 'readiness', {
          valid: (res) => res.json('status') === 'ready',
        });
        if (!finance) finance = signIn(web, fixture.actors.finance);
        if (finance) dhmad(web, finance);
        nasouj(web, buyer, fixture.assistant);
      }
      commercialReads(web);
    }
    if (selectedJourneys.includes('marketplace'))
      marketplace(web, buyer, fixture, buyerIndex % 3, iteration);
    if (selectedJourneys.includes('commercial')) {
      if (!operator) operator = signIn(web, fixture.actors.operator);
      if (!finance) finance = signIn(web, fixture.actors.finance);
      if (operator && finance) quotationJourney(web, fixture, buyer, operator, finance, iteration);
      if (!artisan) artisan = signIn(web, fixture.actors.artisan);
      if (operator && artisan) capacityJourney(web, fixture, operator, artisan, iteration);
    }
    if (selectedJourneys.includes('inventory')) {
      if (!operator) operator = signIn(web, fixture.actors.operator);
      if (operator) inventoryJourney(web, fixture, operator);
    }
  }
  if (profile !== 'smoke' && !__ENV.PERF_ARRIVAL_RATE) sleep(1);
}

export function handleSummary(data) {
  return {
    '/reports/k6.json': JSON.stringify(
      {
        profile,
        assistant: fixture.assistant,
        apiOnly: fixture.apiOnly,
        ...data,
      },
      null,
      2,
    ),
  };
}
