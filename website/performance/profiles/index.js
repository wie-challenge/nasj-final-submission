import { integer, maximumVUs } from '../config/environments.js';
import { smoke } from './smoke.js';
import { load } from './load.js';
import { stress } from './stress.js';
import { spike } from './spike.js';
import { soak } from './soak.js';
import { breakpoint } from './breakpoint.js';
import { advancedGate } from '../scripts/advanced-gate.js';

const profiles = { smoke, load, stress, spike, soak, breakpoint };

export function selectProfile(name, env) {
  if (!Object.hasOwn(profiles, name)) throw new Error('Unknown performance profile');
  const { vus, stages, ...options } = profiles[name];
  const maxVUs = integer(env.PERF_MAX_VUS, 'PERF_MAX_VUS', vus, 1, vus);
  if (maxVUs > maximumVUs) throw new Error('Global VU ceiling exceeded');
  if (!['smoke', 'load'].includes(name)) {
    const gate = advancedGate({ approved: env.PERF_APPROVE_ADVANCED === 'yes' });
    if (!gate.allowed) throw new Error(gate.reasons.join(' '));
  }
  const arrivalRate = integer(env.PERF_ARRIVAL_RATE, 'PERF_ARRIVAL_RATE', 0, 1, 100);
  if (arrivalRate) {
    if (name !== 'load') throw new Error('Arrival-rate mode requires the load profile');
    return {
      maxVUs,
      options: {
        executor: 'constant-arrival-rate',
        rate: arrivalRate,
        timeUnit: '1s',
        preAllocatedVUs: maxVUs,
        duration: load.duration,
      },
    };
  }
  if (!stages) return { maxVUs, options: { ...options, vus: maxVUs } };
  return {
    maxVUs,
    options: {
      ...options,
      startVUs: 1,
      stages: stages.map(([duration, fraction]) => ({
        duration,
        target: Math.ceil(maxVUs * fraction),
      })),
    },
  };
}
