import { integer } from './environments.js';

export function thresholds(env) {
  const p95 = integer(env.PERF_P95_MS, 'PERF_P95_MS', 750, 50, 10000);
  const assistantP95 = integer(env.PERF_ASSISTANT_P95_MS, 'PERF_ASSISTANT_P95_MS', 2500, 50, 10000);
  const errors = integer(env.PERF_ERROR_PERCENT, 'PERF_ERROR_PERCENT', 1, 0, 5);
  return {
    checks: ['rate==1'],
    http_req_failed: [
      errors === 0 ? 'rate==0' : `rate<=${errors / 100}`,
      {
        threshold: 'rate<0.15',
        abortOnFail: true,
        delayAbortEval: '5s',
      },
    ],
    http_req_duration: [
      {
        threshold: 'p(99)<5000',
        abortOnFail: true,
        delayAbortEval: '10s',
      },
    ],
    successful_duration: [`p(95)<${p95}`],
    'successful_duration{journey:marketplace}': [`p(95)<${p95}`],
    'successful_duration{journey:commercial}': [`p(95)<${p95}`],
    'degradation_duration{journey:nasouj}': [`p(95)<${assistantP95}`],
  };
}
