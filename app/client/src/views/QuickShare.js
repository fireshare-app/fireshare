import React from 'react'
import { Link as RouterLink, useNavigate } from 'react-router-dom'
import { Helmet } from 'react-helmet'
import { Box, ButtonBase, useMediaQuery, useTheme } from '@mui/material'
import BoltIcon from '@mui/icons-material/Bolt'
import CloseIcon from '@mui/icons-material/Close'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline'
import EmptyState from '../components/ui/EmptyState'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import { DisableDragDrop } from '../components/utils/GlobalDragDropOverlay'
import { IconBtn, SButton, Segmented, SETTINGS_COLORS as C } from '../components/settings/SettingsUI'
import DropCard from '../components/quick/DropCard'
import closedReasons from '../components/quick/closedReasons'
import { CopyButton, Thumb } from '../components/quick/quickUi'
import TitleInput from '../components/quick/TitleInput'
import UploadProgress from '../components/quick/UploadProgress'
import useDropAnywhere from '../components/quick/useDropAnywhere'
import useQuickUpload from '../components/quick/useQuickUpload'
import { QuickShareService } from '../services'
import {
  QUICK_SHARE_ADMIN_PATH,
  deletedIn,
  forget,
  forgetAll,
  keyOf,
  quickShareEmbedOnly,
  quickShareUrl,
  remembered,
  takes,
  views,
  withoutScheme,
} from '../common/quickShare'
import { confirmForGood, showToast } from '../common/trash'

/** Administrators go between uploading and everyone's uploads here. */
export function AdminTabs({ value, count }) {
  const navigate = useNavigate()
  return (
    <Segmented
      label="Quick Share"
      value={value}
      onChange={(tab) => navigate(tab === 'all' ? QUICK_SHARE_ADMIN_PATH : '/quick')}
      options={[
        { value: 'upload', label: quickShareEmbedOnly() ? 'Your uploads' : 'Upload' },
        { value: 'all', label: 'All uploads', count },
      ]}
    />
  )
}

export function Problem({ problem, onClose }) {
  return (
    <Box
      role="alert"
      sx={{
        display: 'flex',
        gap: '12px',
        alignItems: 'flex-start',
        p: '14px 10px 14px 16px',
        borderRadius: '12px',
        border: '1px solid rgba(255,122,134,0.45)',
        bgcolor: 'rgba(255,122,134,0.08)',
      }}
    >
      <ErrorOutlineIcon sx={{ fontSize: 20, color: C.danger, mt: '1px' }} />
      <Box sx={{ flex: 1, minWidth: 0, fontSize: 14, lineHeight: 1.5 }}>
        <Box className="qs-problem-title" sx={{ fontWeight: 700, overflowWrap: 'anywhere' }}>{problem.title}</Box>
        <Box className="qs-problem-text" sx={{ fontSize: 13, color: C.muted }}>{problem.text}</Box>
      </Box>
      <IconBtn onClick={onClose} aria-label="Dismiss" size={28}>
        <CloseIcon />
      </IconBtn>
    </Box>
  )
}

function YourUploads({ shares, onDelete, onRenamed }) {
  const [editing, setEditing] = React.useState(null)
  const phone = useMediaQuery(useTheme().breakpoints.down('sm'))
  return (
    <Box component="section">
      <Box component="h2" sx={{ m: 0, fontSize: 15, fontWeight: 600 }}>
        Your uploads
      </Box>
      <Box sx={{ mt: '2px', mb: '12px', fontSize: 13, color: C.muted }}>Only this browser remembers them.</Box>
      <Box sx={{ bgcolor: C.card, border: `1px solid ${C.cardBorder}`, borderRadius: '14px', overflow: 'hidden' }}>
        {shares.map((s) => (
          <Box
            key={s.code}
            sx={{
              display: 'flex',
              alignItems: 'center',
              gap: '12px',
              p: '10px 10px 10px 12px',
              borderTop: `1px solid ${C.rowBorder}`,
              '&:first-of-type': { borderTop: 0 },
            }}
          >
            {editing === s.code ? (
              <Box sx={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: '12px' }}>
                <Thumb src={s.poster} kind={s.kind} sx={{ width: 72, borderRadius: '6px' }} />
                <TitleInput
                  autoFocus
                  share={s}
                  onFocus={(e) => e.target.select()}
                  onSaved={(name) => onRenamed(s.code, name)}
                  onDone={() => setEditing((now) => (now === s.code ? null : now))}
                  sx={{ flex: 1, minWidth: 0 }}
                />
              </Box>
            ) : (
              <ButtonBase
                component={RouterLink}
                to={`/quick/${s.code}`}
                sx={{
                  flex: 1,
                  minWidth: 0,
                  gap: '12px',
                  justifyContent: 'flex-start',
                  borderRadius: '8px',
                  textAlign: 'left',
                  fontFamily: 'inherit',
                  '&:hover b': { textDecoration: 'underline' },
                  '&.Mui-focusVisible': { outline: `2px solid ${C.link}`, outlineOffset: 2 },
                }}
              >
                <Thumb src={s.poster} kind={s.kind} sx={{ width: 72, borderRadius: '6px' }} />
                <Box sx={{ minWidth: 0 }}>
                  <Box
                    component="b"
                    sx={{
                      display: 'block',
                      fontSize: 14,
                      fontWeight: 600,
                      whiteSpace: 'nowrap',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                    }}
                  >
                    {s.name}
                  </Box>
                  <Box sx={{ mt: '2px', fontSize: 12.5, lineHeight: 1.4, color: C.muted }}>
                    {s.status === 'ready'
                      ? [views(s.views), deletedIn(s.expires_at)].filter(Boolean).join(' · ')
                      : 'Not finished'}
                  </Box>
                </Box>
              </ButtonBase>
            )}
            {s.status === 'ready' && (
              <CopyButton
                url={quickShareUrl(s.code)}
                label={phone ? 'Copy' : 'Copy link'}
                aria-label={`Copy the link to ${s.name}`}
                size="sm"
                sx={{ minWidth: { xs: 86, sm: 98 }, height: { xs: 40, sm: 32 }, flexShrink: 0 }}
              />
            )}
            {/* On a phone there is no room: it is on the upload's own page. */}
            {!phone && (
              <IconBtn
                onClick={() => setEditing(s.code)}
                aria-label={`Change the title of ${s.name}`}
                title="Change title"
              >
                <EditOutlinedIcon />
              </IconBtn>
            )}
            <IconBtn onClick={() => onDelete(s)} aria-label={`Delete ${s.name}`} title="Delete">
              <DeleteOutlineIcon />
            </IconBtn>
          </Box>
        ))}
      </Box>
    </Box>
  )
}

// What is said in place of the list, where uploads are made on another site.
function NoUploads({ listed, site, onRetry }) {
  if (listed === null) return <LoadingSpinner />
  if (!listed)
    return (
      <EmptyState
        icon={BoltIcon}
        title="Couldn’t load your uploads"
        description="The server didn’t answer. Check your connection."
        primaryAction={{ label: 'Try again', onClick: onRetry }}
      />
    )
  return (
    <EmptyState
      icon={BoltIcon}
      title="No uploads yet"
      description="Videos and images you upload from this browser are listed here until they’re deleted."
      primaryAction={site ? { label: `Upload at ${withoutScheme(site)}`, href: site } : undefined}
    />
  )
}

/** The upload page: in the sidebar's frame, or on its own when it is all visitors see. Where only
 * the box on other sites takes uploads (embed_only), just the list of the visitor's own. */
export default function QuickShare({ isAdmin }) {
  const [info, setInfo] = React.useState(null)
  const [failed, setFailed] = React.useState(false)
  const [mine, setMine] = React.useState([])
  // Whether `mine` is known: null while it loads, false when it couldn't.
  const [listed, setListed] = React.useState(null)

  const load = React.useCallback(async () => {
    try {
      setInfo((await QuickShareService.info()).data)
      setFailed(false)
    } catch {
      setFailed(true)
    }
  }, [])
  const loadMine = React.useCallback(async () => {
    const asked = remembered()
    try {
      const data = asked.length ? (await QuickShareService.lookup(asked)).data : []
      // Only those asked about: an upload may have started since.
      const gone = asked.filter((s) => !data.some((d) => d.code === s.code))
      if (gone.length) forgetAll(gone.map((s) => s.code))
      setMine(data)
      setListed(true)
    } catch {
      setListed((known) => known || false)
    }
  }, [])
  React.useEffect(() => {
    load()
    loadMine()
  }, [load, loadMine])

  const { upload, problem, closed: refused, busy, start: send, reset, renamed, dismiss } = useQuickUpload()
  const start = React.useCallback((file) => send(file, info), [send, info])
  // Turned away as it began: ask again what is open.
  React.useEffect(() => {
    if (refused) load()
  }, [refused, load])
  // Uploads are made on another site: this page only lists them.
  const listOnly = Boolean(info?.embed_only)
  const open = Boolean(info?.enabled) && !listOnly && !info.closed && !upload

  // When the wait is over the page opens again by itself.
  const minutes = info?.closed?.minutes
  React.useEffect(() => {
    if (!minutes) return undefined
    const timer = setTimeout(load, Math.min(minutes, 60) * 60 * 1000)
    return () => clearTimeout(timer)
  }, [minutes, load])

  const over = useDropAnywhere(open, start)

  const another = () => {
    reset()
    load()
    loadMine()
  }
  const remove = async (share) => {
    const sure = await confirmForGood({
      title: `Delete “${share.name}”?`,
      body: 'Its link stops working now, for everyone. This can’t be undone.',
      action: 'Delete',
    })
    if (!sure) return
    const key = keyOf(share.code)
    // Without it the server answers as if the upload were gone, which it isn't.
    if (!key && !isAdmin) {
      showToast({ severity: 'error', message: 'This browser no longer has what it needs to delete it.' })
      return
    }
    try {
      await QuickShareService.remove(share.code, key)
    } catch (err) {
      if (err.response?.status !== 404) {
        showToast({ severity: 'error', message: 'It couldn’t be deleted. Try again.' })
        return
      }
    }
    forget(share.code)
    showToast({ message: `Deleted “${share.name}”.` })
    if (upload?.share?.code === share.code) another()
    else loadMine()
  }

  if (failed)
    return (
      <EmptyState
        framed={false}
        icon={BoltIcon}
        title="Couldn’t open Quick Share"
        description="The server didn’t answer. Check your connection."
        primaryAction={{ label: 'Try again', onClick: load }}
      />
    )
  if (!info) return <LoadingSpinner />
  if (!info.enabled)
    return (
      <EmptyState
        framed={false}
        icon={BoltIcon}
        title="Quick Share is off"
        description={
          isAdmin
            ? 'Turn it on to let people upload a video or image without an account.'
            : 'This server isn’t taking uploads without an account.'
        }
        primaryAction={
          isAdmin ? { label: 'Open settings', to: '/settings?tab=quick' } : { label: 'Back to home', to: '/' }
        }
        sx={{ py: { xs: 10, sm: 16 } }}
      />
    )

  const closed = !listOnly && info.closed && !upload && closedReasons(info)
  const others = mine.filter((s) => s.code !== upload?.share?.code)
  return (
    <DisableDragDrop>
      <Helmet>
        <title>Quick Share</title>
      </Helmet>
      {isAdmin && (
        <Box sx={{ display: 'flex', justifyContent: 'flex-end', mb: { xs: 2, sm: '-14px' }, px: { xs: 2, sm: 0 } }}>
          <AdminTabs value="upload" />
        </Box>
      )}
      <Box
        sx={{
          maxWidth: 680,
          mx: 'auto',
          px: { xs: 2, sm: 0 },
          pb: 4,
          display: 'flex',
          flexDirection: 'column',
          gap: 3,
          color: 'rgb(var(--fs-text))',
        }}
      >
        <Box sx={{ textAlign: 'center' }}>
          <Box
            component="h1"
            sx={{ m: 0, fontSize: { xs: 24, sm: 28 }, fontWeight: 700, letterSpacing: '-0.015em', lineHeight: 1.35 }}
          >
            Quick Share
          </Box>
          <Box sx={{ mt: '6px', fontSize: 14, lineHeight: 1.55, color: C.muted }}>
            {listOnly
              ? 'What you uploaded from this browser.'
              : `Upload ${info.accept === 'images' ? 'an' : 'a'} ${takes(info.accept)} and get a link to share. No account needed.`}
          </Box>
          {listOnly && others.length > 0 && info.upload_site && (
            <SButton component="a" href={info.upload_site} variant="primary" sx={{ mt: 2 }}>
              Upload at {withoutScheme(info.upload_site)}
            </SButton>
          )}
        </Box>
        {problem && <Problem problem={problem} onClose={dismiss} />}
        {upload ? (
          <UploadProgress
            upload={upload}
            onAnother={another}
            onDelete={() => remove(upload.share)}
            onRenamed={renamed}
          />
        ) : listOnly ? (
          others.length === 0 && <NoUploads listed={listed} site={info.upload_site} onRetry={loadMine} />
        ) : closed ? (
          <EmptyState {...closed} />
        ) : (
          <DropCard info={info} over={over} onFile={start} />
        )}
        {others.length > 0 && (
          <YourUploads
            shares={busy ? others.filter((s) => s.status === 'ready') : others}
            onDelete={remove}
            onRenamed={(code, name) => setMine((list) => list.map((s) => (s.code === code ? { ...s, name } : s)))}
          />
        )}
      </Box>
    </DisableDragDrop>
  )
}
