import http from 'k6/http';
import { check } from 'k6';
import { Counter, Trend } from 'k6/metrics';

const success = new Counter('successful_operations');
const businessSuccess = new Counter('successful_business_operations');
const checkoutSuccess = new Counter('checkout_operations');
const quotationSuccess = new Counter('quotation_operations');
const capacitySuccess = new Counter('capacity_reservation_operations');
const expectedConflicts = new Counter('expected_business_conflicts');
const unexpectedFailures = new Counter('unexpected_failures');
const degraded = new Counter('expected_degradations');
const rateLimited = new Counter('rate_limited_requests');
const latency = new Trend('successful_duration', true);
const degradationLatency = new Trend('degradation_duration', true);

export function request(
  origin,
  path,
  journey,
  {
    method = 'GET',
    data,
    status = 200,
    headers = {},
    degradation = status >= 400,
    businessOperation = false,
    operation,
    expectedConflict,
    valid = () => true,
  } = {},
) {
  const response = http.request(
    method,
    origin + path,
    data === undefined ? null : JSON.stringify(data),
    {
      headers: { Origin: origin, 'Content-Type': 'application/json', ...headers },
      tags: { journey, name: path },
      timeout: '5s',
      redirects: 0,
      responseCallback: http.expectedStatuses(
        ...(expectedConflict ? [status, expectedConflict] : [status]),
      ),
    },
  );
  const labels = { journey, operation: operation ?? 'unspecified' };
  expectedConflicts.add(0, labels);
  unexpectedFailures.add(0, labels);
  degraded.add(0, { journey });
  const passed = check(
    response,
    {
      [`${method} ${path} returned ${status} and expected data`]: (res) => {
        if (res.status !== status && res.status !== expectedConflict) return false;
        try {
          return valid(res);
        } catch {
          return false;
        }
      },
    },
    { journey },
  );
  rateLimited.add(Number(response.status === 429), { journey });
  const conflict = passed && expectedConflict && response.status === expectedConflict;
  if (conflict) {
    expectedConflicts.add(1, { journey, operation: operation ?? 'unspecified' });
  } else if (passed && degradation) {
    degraded.add(1, { journey });
    degradationLatency.add(response.timings.duration, { journey });
  } else if (passed) {
    success.add(1, { journey });
    latency.add(response.timings.duration, { journey });
    if (businessOperation) {
      businessSuccess.add(1, { journey, operation: operation ?? 'unspecified' });
      if (operation === 'checkout') checkoutSuccess.add(1, { journey });
      if (operation === 'quotation') quotationSuccess.add(1, { journey });
      if (operation === 'capacity_reservation') capacitySuccess.add(1, { journey });
    }
  } else {
    unexpectedFailures.add(1, labels);
    console.error(
      `Unexpected ${method} ${path}: status=${response.status} body=${response.body?.slice(0, 500) ?? ''}`,
    );
  }
  return passed ? response : null;
}
