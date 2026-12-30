import React from 'react'
import DeleteIcon from '@mui/icons-material/Delete'
import LibraryAddIcon from '@mui/icons-material/LibraryAdd'
import LinkIcon from '@mui/icons-material/Link'
import LocalOfferIcon from '@mui/icons-material/LocalOffer'
import { GameService, ImageService, TagService } from '../../services'
import { countItems, deleteMedia } from '../../common/trash'
import { mediaTitle } from '../../common/utils'
import SelectionToolbar from './SelectionToolbar'
import LinkGameDialog from './LinkGameDialog'
import TagMediaDialog from './TagMediaDialog'

const NONE = []

// A page's own edits put the game itself on a video, and its list only the game's id.
const gameIdOf = (media) => (media.game !== undefined ? media.game?.id : media.game_id) ?? null

const reasonOf = (err) => (typeof err?.response?.data === 'string' ? err.response.data : '')

/**
 * SelectionToolbar for videos and images: link them to a game, tag them, or delete them.
 *
 * selection: from useMediaSelection.
 * videos, images: everything the page has loaded, which the selection is looked up in.
 * onShowInLibrary: puts the selected ones in the library; resolves true once it has.
 * onChanged: called once the selected media has changed, for the page to load it again.
 */
const MediaSelectionToolbar = ({ selection, videos = NONE, images = NONE, can, alertHandler, onChanged, onShowInLibrary }) => {
  const [dialog, setDialog] = React.useState(null)
  // Kept as it was when the dialog opened, so the title holds while it fades out.
  const [what, setWhat] = React.useState('')
  // The game everything selected is of, or null.
  const [gameId, setGameId] = React.useState(null)
  const { videoIds, imageIds } = selection

  const items = React.useMemo(
    () => [
      ...videos
        .filter((v) => videoIds.has(v.video_id))
        .map((v) => ({ type: 'video', id: v.video_id, title: mediaTitle(v), gameId: gameIdOf(v), chatOnly: v.info?.chat_only })),
      ...images
        .filter((img) => imageIds.has(img.image_id))
        .map((img) => ({ type: 'image', id: img.image_id, title: mediaTitle(img), gameId: gameIdOf(img), chatOnly: img.info?.chat_only })),
    ],
    [videos, images, videoIds, imageIds],
  )

  const openDialog = (name) => {
    setWhat(countItems(items))
    setGameId(items.every((i) => i.gameId === items[0].gameId) ? items[0].gameId : null)
    setDialog(name)
  }

  const finish = () => {
    setDialog(null)
    selection.stop()
    onChanged()
  }

  const linkToGame = async (game) => {
    const results = await Promise.allSettled(
      items.map((i) =>
        i.type === 'video' ? GameService.linkVideoToGame(i.id, game.id) : ImageService.linkGame(i.id, game.id),
      ),
    )
    const refused = items.filter((_, i) => results[i].status === 'rejected')
    if (refused.length === 0) {
      alertHandler({ open: true, type: 'success', message: `Linked ${countItems(items)} to ${game.name}` })
      finish()
      return
    }
    // Some may not be this user's to change. Those stay selected, with the reason.
    const { reason } = results.find((r) => r.status === 'rejected')
    console.error('Error linking to game:', reason)
    alertHandler({
      open: true,
      type: 'error',
      message: `Couldn’t link ${countItems(refused)} to ${game.name}. ${reasonOf(reason)}`.trim(),
    })
    setDialog(null)
    selection.selectItems(refused)
    if (refused.length < items.length) onChanged()
  }

  const addTags = async (tags) => {
    const ids = (type) => items.filter((i) => i.type === type).map((i) => i.id)
    try {
      for (const tag of tags) {
        const tagId = tag.id ?? (await TagService.findOrCreateTag(tag)).data.id
        await TagService.bulkAssign(tagId, { videoIds: ids('video'), imageIds: ids('image') })
      }
    } catch (err) {
      console.error('Error tagging:', err)
      alertHandler({ open: true, type: 'error', message: reasonOf(err) || `Couldn’t tag ${countItems(items)}.` })
      return
    }
    const names = tags.map((t) => t.name).join(', ')
    alertHandler({ open: true, type: 'success', message: `Tagged ${countItems(items)} with "${names}"` })
    finish()
  }

  const remove = async () => {
    const gone = await deleteMedia(items)
    if (gone.length > 0) finish()
  }

  const actions = [
    onShowInLibrary && {
      label: 'Show in Library',
      Icon: LibraryAddIcon,
      onClick: async () => (await onShowInLibrary(items)) && selection.stop(),
    },
    // Images take manage_games to link; a video's owner may link it without.
    (videos.length > 0 || can('manage_games')) && {
      label: 'Link',
      Icon: LinkIcon,
      onClick: () => openDialog('link'),
    },
    can('manage_tags') && { label: 'Tag', Icon: LocalOfferIcon, onClick: () => openDialog('tag') },
    { label: 'Delete', Icon: DeleteIcon, danger: true, onClick: remove },
  ].filter(Boolean)

  return (
    <>
      <SelectionToolbar selection={selection} actions={actions} />
      <LinkGameDialog
        open={dialog === 'link'}
        what={what}
        onClose={() => setDialog(null)}
        onLink={linkToGame}
        alertHandler={alertHandler}
      />
      <TagMediaDialog
        open={dialog === 'tag'}
        what={what}
        gameId={gameId}
        onClose={() => setDialog(null)}
        onTag={addTags}
        alertHandler={alertHandler}
      />
    </>
  )
}

export default MediaSelectionToolbar
