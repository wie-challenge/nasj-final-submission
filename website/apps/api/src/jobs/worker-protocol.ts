/**
 * Compatibility of persisted jobs and durable effects across worker handover.
 * Bump this version when either worker cannot safely resume the other's work,
 * including changes to persisted payloads, leases, retries or idempotency.
 */
export const workerProtocol = 'nasj-app-worker-v1';
