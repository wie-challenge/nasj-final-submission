export function advancedGate({ approved, qualification }) {
  const reasons = [];
  if (!approved) reasons.push('Explicit PERF_APPROVE_ADVANCED=yes approval is required.');
  if (qualification?.eligible !== true) {
    reasons.push(
      ...(qualification?.reasons ?? ['Read-only runner preflight did not qualify this host.']),
    );
  }
  return { allowed: reasons.length === 0, reasons };
}
