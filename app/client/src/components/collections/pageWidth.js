// The collection pages lay out by the width they are given, not the window's.
// The sidebar beside them is only hidden on a phone, so a narrow desktop window
// can leave them as little room as a phone has, and MUI's breakpoints (which go
// by the window) would still pick the wide layout. These queries stand in for
// them: put `pageContainer` on a page's outer box, then use PAGE_SM / PAGE_MD / PAGE_WIDE as
// keys in the sx of anything inside it (a container query never matches the
// container itself).
//
// Keep anything position: fixed (a Snackbar) outside that box: a container is the
// containing block for fixed descendants.

export const pageContainer = { containerType: 'inline-size', containerName: 'collection-page' }

export const pageAtLeast = (px) => `@container collection-page (min-width: ${px}px)`

export const PAGE_SM = pageAtLeast(600)
export const PAGE_MD = pageAtLeast(900)
// Room for the player and the collection's list side by side.
export const PAGE_WIDE = pageAtLeast(1100)
