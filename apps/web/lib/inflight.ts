// Duplicate-submission guard shared by action buttons. No React here so it can be unit-tested.

/** Runs at most one call per key at a time. A second call for the same key while the first is still pending is dropped
 * (resolves to undefined) instead of sending the request again; once the first settles, the key can be used again. */
export function singleFlight() {
  const pending = new Set<string>();
  return {
    isPending: (key: string) => pending.has(key),
    async run<T>(key: string, fn: () => Promise<T>): Promise<T | undefined> {
      if (pending.has(key)) return undefined;
      pending.add(key);
      try { return await fn(); } finally { pending.delete(key); }
    },
  };
}
