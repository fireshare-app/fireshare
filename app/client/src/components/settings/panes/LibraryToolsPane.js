import React from 'react'
import Box from '@mui/material/Box'
import {
  SettingsPage,
  SettingsSection,
  SettingsCard,
  SettingRow,
  IconTile,
  Note,
  Pill,
  SButton,
  SETTINGS_COLORS as C,
} from '../SettingsUI'
import {
  CalendarIcon,
  CopyIcon,
  FolderMoveIcon,
  GamepadIcon,
  HistoryIcon,
  PlayCircleIcon,
  RefreshIcon,
  ImageIcon,
  SpinnerIcon,
  SwapIcon,
  VideoIcon,
  WarningIcon,
} from '../settingsIcons'
import RelinkMovedFilesDialog from '../RelinkMovedFilesDialog'
import { ImageService, VideoService, adminSSE } from '../../../services'

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`

const missingLabel = ({ videos, images }) => {
  const parts = []
  if (videos) parts.push(plural(videos, 'video', 'videos'))
  if (images) parts.push(plural(images, 'image', 'images'))
  return parts.join(' and ')
}

const errorText = (err, fallback) => {
  const data = err.response?.data
  return data?.error || (typeof data === 'string' && data) || fallback
}

function ToolRow({ icon, title, description, status, onRun, disabled }) {
  const running = status?.state === 'running'
  return (
    <SettingRow
      icon={
        <IconTile size={38} sx={{ display: { xs: 'none', sm: 'grid' } }}>
          {icon}
        </IconTile>
      }
      title={title}
      description={description}
    >
      {running ? (
        <Box
          component="span"
          role="status"
          sx={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 1,
            fontSize: 13,
            color: 'rgb(var(--fs-soft))',
            whiteSpace: 'nowrap',
          }}
        >
          <SpinnerIcon />
          {status.text || 'Running…'}
        </Box>
      ) : (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: '10px', flexShrink: 0 }}>
          {status?.text && (
            <Box
              component="span"
              role="status"
              sx={{ fontSize: 12.5, color: C.muted, textAlign: 'right', display: { xs: 'none', sm: 'inline' } }}
            >
              {status.text}
            </Box>
          )}
          <SButton size="sm" onClick={onRun} disabled={disabled}>
            Run
          </SButton>
        </Box>
      )}
    </SettingRow>
  )
}

export default function LibraryToolsPane({ canScanLibrary, canScanGames, missing, refreshMissing, onAlert }) {
  const [status, setStatus] = React.useState({})
  const [relinkOpen, setRelinkOpen] = React.useState(false)

  const set = (key, value) => setStatus((prev) => ({ ...prev, [key]: value }))

  // How much the library has lost track of is fetched by Settings, which also
  // shows it in the phone menu; ask again each time this page opens.
  React.useEffect(() => {
    if (canScanLibrary) refreshMissing()
  }, [canScanLibrary, refreshMissing])

  // The game scan runs in the background and reports over the admin stream.
  React.useEffect(() => {
    if (!canScanGames) return undefined
    let wasRunning = false
    return adminSSE.subscribeGameScan((data) => {
      if (data.is_running) {
        wasRunning = true
        set('games', {
          state: 'running',
          text: data.total ? `Scanning… ${data.current || 0} of ${data.total}` : 'Scanning…',
        })
      } else if (wasRunning) {
        wasRunning = false
        set('games', { state: 'done', text: 'Last run: finished just now' })
      }
    })
  }, [canScanGames])

  // Runs a tool, showing it as running until the request answers. `done` turns
  // the response into the "Last run" line; errors go to the snackbar.
  const run = async (key, request, done, runningText) => {
    set(key, { state: 'running', text: runningText })
    try {
      const res = await request()
      set(key, { state: 'done', text: done(res) })
    } catch (err) {
      set(key, null)
      onAlert({ open: true, type: 'error', message: errorText(err, 'That didn’t work. Try again in a moment.') })
    }
  }

  const scanGames = async () => {
    set('games', { state: 'running', text: 'Scanning…' })
    try {
      await VideoService.scanGames()
    } catch (err) {
      if (err.response?.status === 409) {
        onAlert({ open: true, type: 'warning', message: 'A game scan is already running.' })
      } else {
        set('games', null)
        onAlert({ open: true, type: 'error', message: errorText(err, 'Could not start the game scan.') })
      }
    }
  }

  // Faststart runs in the background, for as long as the library takes; its
  // progress is polled while this page is open, and picked up again on return.
  const faststartPoll = React.useRef(null)
  const showFaststart = React.useCallback((data, startedAt) => {
    const show = (value) => setStatus((prev) => ({ ...prev, faststart: value }))
    if (data.is_running) {
      show({
        state: 'running',
        text: data.total ? `Updating… ${data.current || 0} of ${data.total}` : 'Starting…',
      })
      return true
    }
    // Just started: the run may not have written its first progress yet.
    if (startedAt && !(data.finished_at * 1000 >= startedAt) && Date.now() - startedAt < 30000) {
      show({ state: 'running', text: 'Starting…' })
      return true
    }
    if (data.finished_at) {
      const parts = [`${plural(data.remuxed || 0, 'video', 'videos')} updated`]
      if (data.already) parts.push(`${data.already} already done`)
      if (data.skipped) parts.push(`${data.skipped} skipped`)
      if (data.failed) parts.push(`${data.failed} failed`)
      show({ state: 'done', text: `Last run: ${parts.join(', ')}` })
    }
    return false
  }, [])
  const pollFaststart = React.useCallback(
    (startedAt) => {
      clearTimeout(faststartPoll.current)
      VideoService.getFaststartStatus()
        .then((res) => {
          if (showFaststart(res.data, startedAt)) {
            faststartPoll.current = setTimeout(() => pollFaststart(startedAt), 2000)
          }
        })
        .catch(() => {
          faststartPoll.current = setTimeout(() => pollFaststart(startedAt), 5000)
        })
    },
    [showFaststart],
  )
  React.useEffect(() => {
    if (canScanLibrary) pollFaststart()
    return () => clearTimeout(faststartPoll.current)
  }, [canScanLibrary, pollFaststart])

  const startFaststart = async () => {
    const startedAt = Date.now()
    set('faststart', { state: 'running', text: 'Starting…' })
    try {
      await VideoService.startFaststart()
    } catch (err) {
      if (err.response?.status !== 409) {
        set('faststart', null)
        onAlert({ open: true, type: 'error', message: errorText(err, 'Could not start it. Try again in a moment.') })
        return
      }
    }
    pollFaststart(startedAt)
  }

  const missingCount = missing ? (missing.videos || 0) + (missing.images || 0) : 0

  return (
    <SettingsPage
      title="Library tools"
      description="Scans and repairs for when your library and the files on disk drift apart. Fireshare also scans on its own schedule; run one here to catch up right away."
    >
      <RelinkMovedFilesDialog
        open={relinkOpen}
        onClose={(changed) => {
          setRelinkOpen(false)
          if (changed) refreshMissing()
        }}
        alertHandler={onAlert}
      />

      {missingCount > 0 && (
        <Note
          tone="warn"
          icon={
            <IconTile tone="warn">
              <WarningIcon size={20} />
            </IconTile>
          }
          action={
            <SButton variant="warn" startIcon={<SwapIcon />} onClick={() => setRelinkOpen(true)}>
              Find moved files
            </SButton>
          }
        >
          <Box sx={{ fontSize: 14, fontWeight: 600 }}>
            {missingLabel(missing)} {missingCount === 1 ? 'is' : 'are'} missing from where{' '}
            {missingCount === 1 ? 'it was' : 'they were'}
          </Box>
          <Box sx={{ fontSize: 13, lineHeight: 1.5, color: 'rgb(var(--fs-soft))', mt: '3px' }}>
            If they were moved on disk outside Fireshare, it can find them by their contents and point their records at
            the new place. It reads every file that isn't indexed where it sits, so it can take a while.
          </Box>
        </Note>
      )}

      <SettingsSection title="Find new media">
        <SettingsCard>
          {canScanLibrary && (
            <ToolRow
              icon={<VideoIcon size={20} />}
              title="Scan for new videos"
              description="Add files in your video folders that aren't in the library yet."
              status={status.videos}
              onRun={() =>
                run(
                  'videos',
                  () => VideoService.scan(),
                  () => 'Started · new videos appear in a few minutes',
                  'Starting…',
                )
              }
            />
          )}
          {canScanLibrary && (
            <ToolRow
              icon={<ImageIcon size={20} />}
              title="Scan for new images"
              description="Add files in your image folders that aren't in the library yet."
              status={status.images}
              onRun={() =>
                run(
                  'images',
                  () => ImageService.scan(),
                  () => 'Started · new images appear in a few minutes',
                  'Starting…',
                )
              }
            />
          )}
          {canScanGames && (
            <ToolRow
              icon={<GamepadIcon size={20} />}
              title="Find games for untagged videos"
              description="Suggest a game for each folder of videos that don't have one. Suggestions show up in Folder rules."
              status={status.games}
              onRun={scanGames}
            />
          )}
        </SettingsCard>
      </SettingsSection>

      {canScanLibrary && (
        <SettingsSection title="Repair">
          <SettingsCard>
            <ToolRow
              icon={<CalendarIcon size={20} />}
              title="Fill in missing dates"
              description="Read a recording date from the filename of each video that doesn't have one."
              status={status.dates}
              onRun={() =>
                run(
                  'dates',
                  () => VideoService.scanDates(),
                  (res) =>
                    `Last run: ${plural(res.data.dates_extracted || 0, 'date', 'dates')} found in ${plural(
                      res.data.videos_scanned || 0,
                      'video',
                      'videos',
                    )}`,
                  'Scanning…',
                )
              }
            />
            <ToolRow
              icon={<HistoryIcon size={20} />}
              title={
                <>
                  Re-read every date
                  <Pill tone="warn">Overwrites</Pill>
                </>
              }
              description="Replace the date on every video and image with what its file says. Useful after renaming files."
              status={status.rescan}
              onRun={() =>
                run(
                  'rescan',
                  () => VideoService.rescanDates(),
                  () => 'Started · this can take a few minutes',
                  'Starting…',
                )
              }
            />
            <ToolRow
              icon={<FolderMoveIcon size={20} />}
              title="Tidy up folders"
              description="Work out again which folder each video and image belongs in, and remove folders left empty."
              status={status.folders}
              onRun={() =>
                run(
                  'folders',
                  () => VideoService.scanFolders(),
                  (res) =>
                    `Last run: ${plural(res.data.reassigned || 0, 'item', 'items')} moved, ${plural(
                      res.data.folders_removed || 0,
                      'folder',
                      'folders',
                    )} removed`,
                  'Tidying…',
                )
              }
            />
            <ToolRow
              icon={<RefreshIcon size={20} />}
              title="Rebuild processed files"
              description="For an emptied or new processed folder: link every video and image again, then make their posters, previews and transcodes. Runs in the background."
              status={status.rebuild}
              onRun={() =>
                run(
                  'rebuild',
                  () => VideoService.rebuildProcessed(),
                  (res) => {
                    const links = (res.data.video_links || 0) + (res.data.image_links || 0)
                    return links
                      ? `Started · ${plural(links, 'link', 'links')} put back, rebuilding the rest`
                      : 'Started · rebuilding anything missing'
                  },
                  'Starting…',
                )
              }
            />
            <ToolRow
              icon={<PlayCircleIcon size={20} />}
              title="Make videos start faster"
              description="Move each video's index to the start of its file, so it starts playing and seeks without loading the end first. Quality is untouched: nothing is re-encoded. Runs in the background."
              status={status.faststart}
              onRun={startFaststart}
            />
            <ToolRow
              icon={<CopyIcon size={20} />}
              title="Merge duplicate entries"
              description="Show each video and image once where the library lists the same file twice. Tags, games and views stay with the one kept. No files are deleted."
              status={status.duplicates}
              onRun={() =>
                run(
                  'duplicates',
                  () => VideoService.mergeDuplicates(),
                  (res) =>
                    res.data.videos || res.data.images
                      ? `Last run: merged ${plural(res.data.videos, 'video', 'videos')} and ${plural(
                          res.data.images,
                          'image',
                          'images',
                        )}`
                      : 'Last run: no duplicates',
                  'Merging…',
                )
              }
            />
            <ToolRow
              icon={<SwapIcon size={20} />}
              title="Find moved files"
              description="Find videos and images moved on disk outside Fireshare, and point their records at the new place."
              onRun={() => setRelinkOpen(true)}
            />
          </SettingsCard>
        </SettingsSection>
      )}
    </SettingsPage>
  )
}
