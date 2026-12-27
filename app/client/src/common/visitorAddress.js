// What /api/admin/client-address says: `addresses` holds this browser's address for each
// number of trusted proxies, the first for none.

/** The most proxies this request's addresses account for. */
export const mostProxies = (seen) => seen.addresses.length - 1

/** The address Fireshare takes for this browser's with that many proxies trusted. */
export const addressBehind = (seen, count) => seen.addresses[Math.min(count, mostProxies(seen))]

/** What to say about a number higher than the proxies there are, or null. */
export const tooManyProxies = (seen, count) => {
  const most = mostProxies(seen)
  if (count <= most) return null
  return `Only ${most} ${most === 1 ? 'proxy' : 'proxies'} passed an address on. Use ${most}, or check that yours sends X-Forwarded-For. With a number that’s too high, visitors can fake their address.`
}
