import React from 'react'
import { Box, GlobalStyles } from '@mui/material'
import BoltIcon from '@mui/icons-material/Bolt'
import { SETTINGS_COLORS as C } from '../components/settings/SettingsUI'
import EmptyState from '../components/ui/EmptyState'
import DropCard, { embeddedPanelSx } from '../components/quick/DropCard'
import UploadProgress from '../components/quick/UploadProgress'
import closedReasons from '../components/quick/closedReasons'
import useDropAnywhere from '../components/quick/useDropAnywhere'
import useQuickUpload from '../components/quick/useQuickUpload'
import { QUICK_SHARE_PATH } from '../common/quickShare'
import { QuickShareService } from '../services'
import { Problem } from './QuickShare'

/** The upload box other sites put in their pages (Settings → Quick Share → On your own sites).
 * It fills its frame, and shows only itself: the page behind it is the other site's. */
export default function QuickShareEmbed() {
  const [info, setInfo] = React.useState(null)
  const [failed, setFailed] = React.useState(false)
  const load = React.useCallback(async () => {
    try {
      setInfo((await QuickShareService.info()).data)
      setFailed(false)
    } catch {
      setFailed(true)
    }
  }, [])
  const { upload, problem, closed: refused, start: send, cancel, reset, dismiss } = useQuickUpload()
  React.useEffect(() => {
    load()
  }, [load, refused])
  // The page around the box can't see what is chosen in it. Told that a file is too large, it can
  // offer something else. Any address will do: browsers show the box only on the approved sites.
  React.useEffect(() => {
    if (problem?.tooLarge && window.parent !== window)
      window.parent.postMessage({ type: 'fireshare:quick-share', event: 'refused', reason: 'size', ...problem.tooLarge }, '*')
  }, [problem])
  // Opened by its own address, it would be the upload page that embed_only takes away.
  const misplaced = Boolean(info?.embed_only) && window.parent === window
  React.useEffect(() => {
    if (misplaced) window.location.replace(QUICK_SHARE_PATH)
  }, [misplaced])
  // When the wait is over the box opens again by itself.
  const minutes = info?.closed?.minutes
  React.useEffect(() => {
    if (!minutes) return undefined
    const timer = setTimeout(load, Math.min(minutes, 60) * 60 * 1000)
    return () => clearTimeout(timer)
  }, [minutes, load])
  const start = React.useCallback((file) => send(file, info, true), [send, info])
  const another = () => {
    reset()
    // The last one may have been the most this visitor can upload for now.
    load()
  }
  const open = Boolean(info?.enabled) && !info.closed && !upload && !misplaced
  const over = useDropAnywhere(open, start)

  let body = null
  if (misplaced) body = null
  else if (upload) body = <UploadProgress embedded upload={upload} onCancel={cancel} onAnother={another} />
  else if (failed || (info && !open)) {
    let why = { icon: BoltIcon, title: 'Uploads are off', description: 'This server isn’t taking uploads right now.' }
    if (failed)
      why = {
        icon: BoltIcon,
        title: 'Couldn’t load the upload box',
        description: 'The server didn’t answer. Check your connection.',
        primaryAction: { label: 'Try again', onClick: load },
      }
    else if (info.enabled) why = closedReasons(info)
    body = (
      <Box className="qs-panel qs-closed" sx={{ ...embeddedPanelSx, border: `1px solid ${C.cardBorder}` }}>
        <EmptyState {...why} framed={false} names="qs" sx={{ py: 4 }} />
      </Box>
    )
  } else if (info) body = <DropCard embedded info={info} over={over} onFile={start} />
  return (
    <>
      <GlobalStyles
        styles={{
          'html, body': { background: 'transparent !important', colorScheme: 'normal' },
        }}
      />
      {/* The administrator's own. After every other style, so the same specificity is enough. */}
      {info?.embed_css && <style>{info.embed_css}</style>}
      <Box component="main" className="qs" sx={{ minHeight: '100vh', display: 'flex', flexDirection: 'column', gap: '10px', color: 'rgb(var(--fs-text))' }}>
        {problem && (
          <Box className="qs-problem" sx={{ borderRadius: '12px', bgcolor: C.card }}>
            <Problem problem={problem} onClose={dismiss} />
          </Box>
        )}
        {body}
      </Box>
    </>
  )
}
