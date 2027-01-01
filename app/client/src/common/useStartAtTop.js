import React from 'react'

/**
 * For a page that is drawn with its content at once: the page before it may have been
 * scrolled down, and the place would be kept. Before any layout effect, in which the cards
 * find out whether they are in view.
 */
export default function useStartAtTop() {
  React.useInsertionEffect(() => {
    document.querySelector('main')?.scrollTo(0, 0)
  }, [])
}
