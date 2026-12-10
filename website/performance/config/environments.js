export const k6Image =
  'grafana/k6:1.5.0@sha256:2072ea9eafa596532d9aee0cc0e0a50cfb0e7fb703981a46179af5f4f22c5ea4';

export function integer(value, name, fallback, min, max) {
  if (value === undefined || value === '') return fallback;
  if (!/^\d+$/.test(value) || Number(value) < min || Number(value) > max) {
    throw new Error(`${name} must be an integer from ${min} to ${max}`);
  }
  return Number(value);
}

export function loopbackOrigin(value) {
  if (
    !/^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}$/.test(value) ||
    Number(value.split(':').at(-1)) > 65535
  ) {
    throw new Error('Performance targets must be explicit IPv4 loopback origins');
  }
  return value;
}

export const maximumVUs = 30;
