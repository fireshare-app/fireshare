import React from 'react'
import { createFilterOptions } from '@mui/material/Autocomplete'

// Tags can belong to a game. Tag fields and the Tags page group them by it, and a
// tag with no game is a general one.

export const GENERAL_GROUP = 'General'

export const tagGroup = (tag) => tag?.game?.name || GENERAL_GROUP

// Names are the same tag whatever their case, and a space is kept as an underscore.
export const tagKey = (name) => (name || '').trim().replace(/ /g, '_').toLowerCase()

// The library's tag of that name, or a new one: { name }, with no id until it is made.
export const tagNamed = (name, allTags) =>
  allTags.find((t) => tagKey(t.name) === tagKey(name)) || { name: name.trim() }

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

// What a tag field offers to make of a name no tag has, for media of a game: a general
// tag, as Enter makes, or one that belongs to the game. Nothing for media with no
// game, where there is no choice to make.
export const newTagOptions = (typed, tags, game) => {
  const name = typed.trim()
  if (!game || !name || name.includes(',') || tags.some((t) => tagKey(t.name) === tagKey(name))) return []
  return [
    { name, create: `Create “${name}” as a general tag` },
    { name, game_id: game.id, game, create: `Create “${name}” for ${game.name}` },
  ]
}

const matchingTags = createFilterOptions()

// The props a tag Autocomplete lists its options with. picked is the tags already in
// the field, and game the media's, whose tags come first. Tags are only grouped once
// one of them belongs to a game, so a library that doesn't use games sees the plain
// list it always has.
export const tagOptionProps = (allTags, picked, game) => {
  const tags = allTags.filter((t) => !picked.some((p) => p.id === t.id))
  const grouped = tags.some((t) => t.game)
  return {
    options: grouped ? sortTagsForGame(tags, game?.id) : tags,
    groupBy: grouped ? (option) => (option.create ? 'New tag' : tagGroup(option)) : undefined,
    filterOptions: (options, state) => [
      ...matchingTags(options, state),
      ...newTagOptions(state.inputValue, [...allTags, ...picked], game),
    ],
    renderOption: ({ key, ...props }, option) => (
      <li key={option.id ?? option.create} {...props}>
        {option.create || option.name}
      </li>
    ),
  }
}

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
