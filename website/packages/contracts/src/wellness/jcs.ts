import { createHash } from 'node:crypto';

/**
 * RFC 8785 JSON Canonicalization Scheme (JCS) serializer for the value domain used by
 * wellness events: null, booleans, strings, safe integers, arrays and plain objects.
 * ECMAScript JSON.stringify supplies the JCS string and number serialization; object keys
 * are sorted by UTF-16 code units, which is exactly what Array.prototype.sort does.
 */
export function canonicalJson(value: unknown): string {
  if (value === null) return 'null';
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  if (typeof value === 'string') return JSON.stringify(value);
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) throw new TypeError('JCS does not permit non-finite numbers');
    if (Number.isInteger(value) && !Number.isSafeInteger(value)) {
      throw new TypeError('JCS wellness digest does not permit integers outside the safe range');
    }
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return `[${value.map((item) => canonicalJson(item === undefined ? null : item)).join(',')}]`;
  }
  if (typeof value === 'object') {
    const record = value as Record<string, unknown>;
    const members: string[] = [];
    for (const key of Object.keys(record).sort()) {
      const member = record[key];
      if (member === undefined) continue;
      members.push(`${JSON.stringify(key)}:${canonicalJson(member)}`);
    }
    return `{${members.join(',')}}`;
  }
  throw new TypeError(`JCS cannot serialize ${typeof value}`);
}

export function sha256HexUtf8(text: string): string {
  return createHash('sha256').update(text, 'utf8').digest('hex');
}

export function canonicalDigest(value: unknown): string {
  return sha256HexUtf8(canonicalJson(value));
}
