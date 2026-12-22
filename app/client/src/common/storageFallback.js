// An embedded player runs inside another site's page, where a browser that blocks
// third-party storage throws on the first touch of localStorage, and a sandboxed frame
// always does. Nothing of the app is worth failing for there: it remembers for as long as
// the page is open instead.
const memory = () => {
  const items = new Map()
  return {
    getItem: (key) => (items.has(String(key)) ? items.get(String(key)) : null),
    setItem: (key, value) => void items.set(String(key), String(value)),
    removeItem: (key) => void items.delete(String(key)),
    clear: () => items.clear(),
    key: (n) => [...items.keys()][n] ?? null,
    get length() {
      return items.size
    },
  }
}

for (const name of ['localStorage', 'sessionStorage']) {
  try {
    window[name].getItem('')
  } catch {
    try {
      Object.defineProperty(window, name, { value: memory(), configurable: true })
    } catch {}
  }
}
