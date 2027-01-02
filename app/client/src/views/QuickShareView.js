import React from 'react'
import { useParams } from 'react-router-dom'
import { Helmet } from 'react-helmet'
import { Box, Dialog } from '@mui/material'
import DownloadIcon from '@mui/icons-material/Download'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import FlagOutlinedIcon from '@mui/icons-material/FlagOutlined'
import HourglassEmptyIcon from '@mui/icons-material/HourglassEmpty'
import LinkOffIcon from '@mui/icons-material/LinkOff'
import SpeedIcon from '@mui/icons-material/Speed'
import WifiOffIcon from '@mui/icons-material/WifiOff'
import EmptyState from '../components/ui/EmptyState'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import VideoJSPlayer from '../components/player/VideoJSPlayer'
import { DisableDragDrop } from '../components/utils/GlobalDragDropOverlay'
import { IconBtn, SButton, Segmented, SETTINGS_COLORS as C } from '../components/settings/SettingsUI'
import { CopyButton, StandalonePage } from '../components/quick/quickUi'
import TitleInput from '../components/quick/TitleInput'
import { dialogPaperSx } from '../common/modalStyles'
import { deletedIn, keyOf, quickShareUrl, uploadAction, views } from '../common/quickShare'
import { showToast } from '../common/trash'
import { QuickShareService } from '../services'

const POLL_MS = 3000
const MIME = { mp4: 'video/mp4', m4v: 'video/mp4', mov: 'video/mp4', webm: 'video/webm' }
const REASONS = ['Harmful or illegal', 'Shows me or my work', 'Spam', 'Something else']

function ReportDialog({ code, open, onClose }) {
  const [reason, setReason] = React.useState(REASONS[0])
  const [busy, setBusy] = React.useState(false)
  const send = async () => {
    setBusy(true)
    try {
      await QuickShareService.report(code, reason)
      showToast({ message: 'Reported. The people who run this server will see it.' })
      onClose()
    } catch {
      showToast({ severity: 'error', message: 'The report wasn’t sent. Try again.' })
    }
    setBusy(false)
  }
  return (
    <Dialog
      open={open}
      onClose={onClose}
      aria-labelledby="report-title"
      PaperProps={{ sx: { ...dialogPaperSx, backgroundImage: 'none', width: 420, maxWidth: '100%', m: 2, p: { xs: 3, sm: 4 }, color: 'rgb(var(--fs-text))' } }}
    >
      <Box component="h2" id="report-title" sx={{ m: 0, fontSize: 20, fontWeight: 800, lineHeight: 1.35 }}>
        What’s wrong with it?
      </Box>
      <Box sx={{ fontSize: 14, color: 'rgb(var(--fs-text) / max(0.702, var(--fs-least, 0)))', lineHeight: 1.6, mt: 1, mb: 2.5 }}>
        This goes to the people who run this server. The uploader isn’t told.
      </Box>
      <Segmented
        label="Reason"
        fullWidth
        value={reason}
        onChange={setReason}
        options={REASONS.map((r) => ({ value: r, label: r }))}
        sx={{ flexDirection: 'column', '& button': { flex: 'none', height: 40, justifyContent: 'flex-start' } }}
      />
      <Box sx={{ display: 'flex', gap: 1.5, mt: 3 }}>
        <SButton sx={{ flex: 1 }} onClick={onClose}>
          Cancel
        </SButton>
        <SButton variant="primary" sx={{ flex: 1 }} onClick={send} disabled={busy}>
          Send report
        </SButton>
      </Box>
    </Dialog>
  )
}

function Message(props) {
  return (
    <Box sx={{ flex: 1, display: 'grid', placeItems: 'center', px: 2 }}>
      <EmptyState framed={false} {...props} sx={{ maxWidth: 560 }} />
    </Box>
  )
}

function Media({ share }) {
  const [broken, setBroken] = React.useState(false)
  if (share.kind === 'image')
    return broken ? (
      <Message icon={LinkOffIcon} title="This image couldn’t be shown" description="Your browser may not open this kind of image. You can still download it." />
    ) : (
      <Box
        component="img"
        src={share.media}
        alt={share.name}
        onError={() => setBroken(true)}
        sx={{ display: 'block', maxWidth: '100%', maxHeight: { xs: '75vh', sm: 'calc(100vh - 210px)' }, mx: 'auto', borderRadius: { xs: 0, sm: '14px' } }}
      />
    )
  const ratio = share.width && share.height ? share.width / share.height : 16 / 9
  return (
    // As large as fits with the name and buttons still in view.
    <Box
      sx={{
        width: '100%',
        maxWidth: { sm: `calc((100vh - 210px) * ${ratio})` },
        maxHeight: { xs: '75vh', sm: 'none' },
        aspectRatio: String(ratio),
        mx: 'auto',
        overflow: 'hidden',
        bgcolor: '#000',
      }}
    >
      <VideoJSPlayer
        sources={[{ src: share.media, type: MIME[share.media.split('.').pop()], label: 'Original' }]}
        poster={share.poster || undefined}
        preload="metadata"
        playsinline
        fill
        style={{ borderRadius: 0 }}
      />
    </Box>
  )
}

/** What a quick share's link opens. */
export default function QuickShareView() {
  const { code } = useParams()
  const [share, setShare] = React.useState(null)
  const [failure, setFailure] = React.useState(null)
  const [reporting, setReporting] = React.useState(false)
  const [editing, setEditing] = React.useState(false)

  const load = React.useCallback(async () => {
    try {
      setShare((await QuickShareService.get(code)).data)
      setFailure(null)
    } catch (err) {
      setFailure(err.response?.status === 404 ? 'gone' : 'offline')
    }
  }, [code])
  React.useEffect(() => {
    setShare(null)
    load()
  }, [load])

  // Still on its way: look again until it is there.
  const waiting = !failure && share && share.status !== 'ready'
  React.useEffect(() => {
    if (!waiting) return undefined
    const timer = setInterval(load, POLL_MS)
    return () => clearInterval(timer)
  }, [waiting, load])

  const showing = !failure && share?.status === 'ready' && !share.paused
  React.useEffect(() => {
    if (!showing) return
    // Once for each visit, not for each reload.
    const seen = `quick_seen_${code}`
    try {
      if (sessionStorage.getItem(seen)) return
      sessionStorage.setItem(seen, '1')
    } catch {
      // Storage is off: count it.
    }
    QuickShareService.addView(code)
      .then(() => setShare((s) => s && { ...s, views: s.views + 1 }))
      .catch(() => {})
  }, [showing, code])

  const upload = uploadAction('Upload your own')
  let body
  if (failure === 'gone')
    body = (
      <Message
        icon={LinkOffIcon}
        title="This link has ended"
        description="Quick shares are deleted after a while. Ask whoever sent it for a new one."
        primaryAction={upload || { label: 'Back to home', to: '/' }}
      />
    )
  else if (failure)
    body = (
      <Message
        icon={WifiOffIcon}
        title="Couldn’t open this link"
        description="The server didn’t answer. Check your connection."
        primaryAction={{ label: 'Try again', onClick: load }}
      />
    )
  else if (!share) body = <LoadingSpinner />
  else if (waiting)
    body = <Message icon={HourglassEmptyIcon} title="Almost ready" description={`This ${share.kind} is still being ${share.status === 'processing' ? 'processed' : 'uploaded'}. It opens here by itself.`} />
  else if (share.paused)
    body = (
      <Message
        icon={SpeedIcon}
        title={`This ${share.kind} is taking a break`}
        description={
          share.paused === 'day'
            ? 'So many people opened it that it reached today’s limit. It’s back tomorrow.'
            : 'Quick Share has reached this month’s limit. It’s back next month.'
        }
      />
    )
  else
    body = (
      <Box sx={{ width: '100%', maxWidth: 1180, mx: 'auto', px: { xs: 0, sm: 3 }, pt: { xs: 0, sm: 2 }, pb: 4 }}>
        <Media share={share} />
        <Box sx={{ display: 'flex', flexDirection: { xs: 'column', sm: 'row' }, alignItems: { xs: 'stretch', sm: 'center' }, gap: 2, mt: '18px', px: { xs: 2, sm: 0 } }}>
          <Box sx={{ flex: 1, minWidth: 0 }}>
            {editing ? (
              <TitleInput
                autoFocus
                share={share}
                onFocus={(e) => e.target.select()}
                onSaved={(name) => setShare((s) => s && { ...s, name })}
                onDone={() => setEditing(false)}
                sx={{ height: 40, fontSize: 16, maxWidth: 560 }}
              />
            ) : (
              <Box sx={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                <Box component="h1" sx={{ m: 0, minWidth: 0, fontSize: 20, fontWeight: 700, lineHeight: 1.35, overflowWrap: 'anywhere' }}>
                  {share.name}
                </Box>
                {keyOf(code) && (
                  <IconBtn onClick={() => setEditing(true)} aria-label="Change the title" title="Change title">
                    <EditOutlinedIcon />
                  </IconBtn>
                )}
              </Box>
            )}
            <Box sx={{ mt: '4px', fontSize: 13.5, color: C.muted }}>{[views(share.views), deletedIn(share.expires_at)].filter(Boolean).join(' · ')}</Box>
          </Box>
          <Box sx={{ display: 'flex', gap: '8px', '& > *': { height: { xs: 44, sm: 36 } } }}>
            <CopyButton url={quickShareUrl(code)} variant="primary" sx={{ flex: { xs: 1, sm: 'none' }, minWidth: 112 }} />
            <SButton component="a" href={`${share.media}?download`} download startIcon={<DownloadIcon />} sx={{ flex: { xs: 1, sm: 'none' } }}>
              Download
            </SButton>
            <SButton variant="ghost" onClick={() => setReporting(true)} startIcon={<FlagOutlinedIcon />}>
              Report
            </SButton>
          </Box>
        </Box>
        <ReportDialog code={code} open={reporting} onClose={() => setReporting(false)} />
      </Box>
    )
  return (
    <DisableDragDrop>
      <Helmet>
        <title>{showing ? share.name : 'Quick Share'}</title>
        <meta name="robots" content="noindex, nofollow" />
      </Helmet>
      <StandalonePage action={upload}>{body}</StandalonePage>
    </DisableDragDrop>
  )
}
