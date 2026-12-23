// The search box of the Home, Videos and Images pages: "Search title, game, or #tag".

// An image, and a video edited on the page, holds its game. A listed video only has
// its game's name.
const gameNameOf = (media) => (media.game !== undefined ? media.game?.name : media.game_name) || ''

// Whether a video or image matches what was typed: its title or its game has the text
// in it, and it carries every #tag.
export const mediaSearch = (searchText) => {
  const typed = (searchText || '').toLowerCase()
  const tagNames = (typed.match(/#\w+/g) || []).map((t) => t.slice(1))
  const text = typed.replace(/#\w+/g, '').trim()
  return (media) =>
    ((media.info?.title || '').toLowerCase().includes(text) || gameNameOf(media).toLowerCase().includes(text)) &&
    tagNames.every((tagName) =>
      (media.tags || []).some((t) => [t.name, t.name.replace(/_/g, ' ')].some((n) => n.toLowerCase() === tagName)),
    )
}
