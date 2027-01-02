import React from 'react'
import { Reorder, useDragControls } from 'framer-motion'
import AddIcon from '@mui/icons-material/Add'
import CollectionsBookmarkIcon from '@mui/icons-material/CollectionsBookmark'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import FileUploadOutlinedIcon from '@mui/icons-material/FileUploadOutlined'
import LinkIcon from '@mui/icons-material/Link'
import MoreHorizIcon from '@mui/icons-material/MoreHoriz'
import PlayArrowRoundedIcon from '@mui/icons-material/PlayArrowRounded'
import ReplayIcon from '@mui/icons-material/Replay'
import SwapVertIcon from '@mui/icons-material/SwapVert'
import VideoLibraryOutlinedIcon from '@mui/icons-material/VideoLibraryOutlined'
import { IconBtn, SButton } from '../settings/SettingsUI'
import EmptyState from '../ui/EmptyState'
import UploaderMention from '../user/UploaderMention'
import CollectionVideoRow, { formatRemaining } from './CollectionVideoRow'
import { MenuButton } from './ListControls'
import { accessLabel, accessMode, collectionThumbnailUrl, placeholderGradient, pluralVideos } from './collectionAccess'
import './collection.css'

const squareSx = {
  width: 42,
  height: 42,
  borderRadius: '9px',
  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.18)',
  color: 'rgb(var(--fs-text))',
}

const formatTotal = (seconds) => {
  if (!seconds) return null
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${Math.max(1, minutes)} min`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return rest ? `${hours} hr ${rest} min` : `${hours} hr`
}

// A row picked up by its handle, so a finger on the rest of it still scrolls.
function ArrangeRow({ uuid, video, index, access }) {
  const controls = useDragControls()
  return (
    <Reorder.Item
      value={video.id}
      as="div"
      dragListener={false}
      dragControls={controls}
      initial={false}
      whileDrag={{
        scale: 1.01,
        boxShadow: '0 12px 28px rgba(0, 0, 0, 0.55)',
        zIndex: 2,
        backgroundColor: 'rgb(var(--fs-inset))',
      }}
      style={{ position: 'relative', borderRadius: 10, backgroundColor: 'rgb(var(--fs-inset) / 0)' }}
    >
      <CollectionVideoRow
        uuid={uuid}
        video={video}
        index={index}
        access={access}
        dragHandle={
          <div
            className="cl-grip"
            role="button"
            aria-label={`Drag to reorder ${video.info?.title || 'video'}`}
            onPointerDown={(e) => controls.start(e)}
          >
            <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
              <path d="M5 3h2v2H5zM9 3h2v2H9zM5 7h2v2H5zM9 7h2v2H9zM5 11h2v2H5zM9 11h2v2H9z" />
            </svg>
          </div>
        }
      />
    </Reorder.Item>
  )
}

/** What the collection is, where the viewer is with it, and playing it. */
function About({ collection, videos, playable, watchedCount, resume, onPlay, onCopyLink, onEdit }) {
  const thumb = collectionThumbnailUrl(collection)
  const { Icon: AccessIcon } = accessMode(collection.access)
  const total = formatTotal(videos.reduce((sum, v) => sum + (v.info?.duration || 0), 0))
  const allWatched = playable.length > 0 && watchedCount === playable.length
  const first = playable[0]
  const started = resume?.fraction > 0
  const left = started && formatRemaining((resume.video.info?.duration || 0) * (1 - resume.fraction))
  const [label, Icon, video] = allWatched
    ? ['Watch again', ReplayIcon, first]
    : resume
      ? [started ? 'Continue' : 'Play next', PlayArrowRoundedIcon, resume.video]
      : ['Play', PlayArrowRoundedIcon, first]
  const more = [
    resume &&
      first &&
      first.id !== resume.video.id && {
        label: 'Play from the start',
        icon: ReplayIcon,
        onClick: () => onPlay(first.id),
      },
    onEdit && { label: 'Edit collection', icon: EditOutlinedIcon, onClick: onEdit },
  ].filter(Boolean)

  return (
    <aside className="cl-about">
      <div
        className="cl-cover"
        style={thumb ? { backgroundImage: `url(${thumb})` } : { background: placeholderGradient(collection.uuid) }}
      >
        {!thumb && <CollectionsBookmarkIcon sx={{ fontSize: 52, color: 'rgb(var(--fs-text) / max(0.251, var(--fs-least, 0)))' }} />}
      </div>
      <div style={{ minWidth: 0 }}>
        <h1>{collection.title}</h1>
        <div className="cl-facts">
          <span>
            <AccessIcon />
            {accessLabel(collection)}
          </span>
          <span>{pluralVideos(playable.length)}</span>
          {total && <span>{total}</span>}
        </div>
        {collection.creator && (
          <div className="cl-by">
            By <UploaderMention uploader={collection.creator} size={20} sx={{ verticalAlign: 'middle' }} />
          </div>
        )}
        {videos.length > 0 && (
          <div className="cl-do">
            <SButton
              className="play"
              variant="primary"
              startIcon={<Icon />}
              disabled={!video}
              onClick={() => onPlay(video.id)}
              sx={{ height: 42, fontSize: 14, '& svg': { width: 20, height: 20 } }}
            >
              {label}
            </SButton>
            <IconBtn aria-label="Copy the collection’s link" title="Copy link" onClick={onCopyLink} sx={squareSx}>
              <LinkIcon />
            </IconBtn>
            {more.length > 0 && (
              <MenuButton button={IconBtn} label="More" items={more} align="right" sx={squareSx}>
                <MoreHorizIcon />
              </MenuButton>
            )}
          </div>
        )}
        {resume && (
          <div className="cl-next" title={resume.video.info?.title}>
            {left || 'Up next'}: <b>{resume.video.info?.title || 'Untitled'}</b>
          </div>
        )}
        {watchedCount > 0 && (
          <div className="cl-seen">
            <div className="line">
              <span>{allWatched ? 'All watched' : `${watchedCount} of ${playable.length} watched`}</span>
              <span>{Math.round((watchedCount / playable.length) * 100)}%</span>
            </div>
            <div className="bar">
              <i style={{ width: `${(watchedCount / playable.length) * 100}%` }} />
            </div>
          </div>
        )}
        {collection.description && <p className="cl-desc">{collection.description}</p>}
      </div>
    </aside>
  )
}

/**
 * The collection's page: what it is, and its videos beside that. `list` is the videos as
 * they are listed, or what there is in their place, and `controls` what goes over them.
 *
 * `manage` is for those who may change it: { add, upload, edit, arrange }, each a function
 * or nothing.
 */
export default function CollectionOverview({
  collection,
  videos,
  playable,
  watchedCount,
  resume,
  onPlay,
  onCopyLink,
  manage,
  controls,
  list,
  arranging,
}) {
  const { add, upload, edit, arrange } = manage
  const adding = add && upload
  return (
    <div className="cl-page">
      <About
        collection={collection}
        videos={videos}
        playable={playable}
        watchedCount={watchedCount}
        resume={resume}
        onPlay={onPlay}
        onCopyLink={onCopyLink}
        onEdit={edit}
      />
      <section className="cl-videos" aria-label="Videos">
        {videos.length === 0 ? (
          <EmptyState
            icon={CollectionsBookmarkIcon}
            title="This collection is empty"
            description={
              add
                ? `Add videos from your library${upload ? ' or upload new ones straight into it' : ''}.`
                : 'Videos added to this collection show up here.'
            }
            primaryAction={add && { label: 'Add videos', icon: AddIcon, onClick: add }}
            secondaryAction={upload && { label: 'Upload', icon: FileUploadOutlinedIcon, onClick: upload }}
          />
        ) : arranging ? (
          <>
            <div className="cl-arrange">
              <span>Drag the videos into the order you want.</span>
              {collection.manual_order && (
                <SButton size="sm" variant="ghost" onClick={arranging.onReset} disabled={arranging.saving}>
                  Back to date order
                </SButton>
              )}
              <SButton size="sm" variant="ghost" onClick={arranging.onCancel} disabled={arranging.saving}>
                Cancel
              </SButton>
              <SButton size="sm" variant="primary" onClick={arranging.onSave} disabled={arranging.saving}>
                {arranging.saving ? 'Saving…' : 'Save order'}
              </SButton>
            </div>
            <Reorder.Group axis="y" values={arranging.ids} onReorder={arranging.onChange} as="div" className="cl-list">
              {arranging.ids.map((id, i) => {
                const video = videos.find((v) => v.id === id)
                return video ? (
                  <ArrangeRow key={id} uuid={collection.uuid} video={video} index={i} access={collection.access} />
                ) : null
              })}
            </Reorder.Group>
          </>
        ) : (
          <>
            {controls(
              (arrange || add) && (
                <span className="manage">
                  {arrange && (
                    <SButton onClick={arrange} startIcon={<SwapVertIcon />}>
                      Arrange
                    </SButton>
                  )}
                  {adding ? (
                    <MenuButton
                      align="right"
                      startIcon={<AddIcon />}
                      items={[
                        { label: 'From the library', icon: VideoLibraryOutlinedIcon, onClick: add },
                        { label: 'Upload new ones', icon: FileUploadOutlinedIcon, onClick: upload },
                      ]}
                    >
                      Add videos
                    </MenuButton>
                  ) : (
                    add && (
                      <SButton onClick={add} startIcon={<AddIcon />}>
                        Add videos
                      </SButton>
                    )
                  )}
                </span>
              ),
            )}
            {list}
          </>
        )}
      </section>
    </div>
  )
}
