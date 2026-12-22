// Tags can belong to a game. Tag fields and the Tags page group them by it, and a
// tag with no game is a general one.

export const GENERAL_GROUP = 'General'

export const tagGroup = (tag) => tag?.game?.name || GENERAL_GROUP

const byName = (a, b) => (a.name || '').localeCompare(b.name || '', undefined, { sensitivity: 'base' })

// Tags in the order a tag field lists them for media of the game with gameId: that
// game's tags, then the general ones, then every other game's by game name. Tags of
// one group stay together, which a grouped Autocomplete needs.
export const sortTagsForGame = (tags, gameId) => {
  const rank = (tag) => (gameId != null && tag.game_id === gameId ? 0 : !tag.game ? 1 : 2)
  return [...tags].sort(
    (a, b) =>
      rank(a) - rank(b) || tagGroup(a).localeCompare(tagGroup(b), undefined, { sensitivity: 'base' }) || byName(a, b),
  )
}

// The options and groupBy props for a tag Autocomplete. Tags are only grouped once
// one of them belongs to a game, so a library that doesn't use games sees the plain
// list it always has.
export const tagOptionProps = (tags, gameId) =>
  tags.some((t) => t.game)
    ? {
        options: sortTagsForGame(tags, gameId),
        groupBy: (option) => (typeof option === 'string' ? '' : tagGroup(option)),
      }
    : { options: tags }

// The Tags page's sections: general tags first, then each game's by game name. One
// untitled section when no tag belongs to a game.
export const tagSections = (tags) => {
  const sorted = [...tags].sort(byName)
  if (!sorted.some((t) => t.game)) return [{ key: 'all', title: null, tags: sorted }]
  const general = sorted.filter((t) => !t.game)
  const games = new Map()
  sorted
    .filter((t) => t.game)
    .forEach((t) => {
      if (!games.has(t.game.id))
        games.set(t.game.id, { key: `game-${t.game.id}`, title: t.game.name, game: t.game, tags: [] })
      games.get(t.game.id).tags.push(t)
    })
  const gameSections = [...games.values()].sort((a, b) =>
    a.title.localeCompare(b.title, undefined, { sensitivity: 'base' }),
  )
  return [...(general.length ? [{ key: 'general', title: GENERAL_GROUP, tags: general }] : []), ...gameSections]
}
