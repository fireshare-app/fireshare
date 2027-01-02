import React from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Menu from '@mui/material/Menu'
import MenuItem from '@mui/material/MenuItem'
import ChatBubbleOutlineIcon from '@mui/icons-material/ChatBubbleOutline'
import CloudOffIcon from '@mui/icons-material/CloudOff'
import CommentsDisabledOutlinedIcon from '@mui/icons-material/CommentsDisabledOutlined'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { loadUiConfig } from '../../common/uiConfig'
import { SButton, TextInput, menuItemSx, menuPaperSx } from '../settings/SettingsUI'
import { showToast } from '../../common/trash'
import { adminsOnly } from '../../common/website'
import { signupLabel } from '../../common/signup'
import { LIVE_COLORS as C, parseIso } from '../live/liveUi'
import Comment from './Comment'
import Composer from './Composer'

const SORTS = [
  ['newest', 'Newest'],
  ['oldest', 'Oldest'],
]
// The nickname a guest picked, which live chat keeps too.
const GUEST_NAME = 'live_guest_name'

function Note({ icon: Icon, title, body, action }) {
  return (
    <Box
      sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', textAlign: 'center', py: '40px', px: 2 }}
    >
      <Box
        sx={{
          width: 48,
          height: 48,
          borderRadius: '12px',
          display: 'grid',
          placeItems: 'center',
          bgcolor: 'rgb(var(--fs-accent) / 0.12)',
          color: C.link,
          mb: '14px',
        }}
      >
        <Icon />
      </Box>
      <Box sx={{ fontWeight: 700, fontSize: 15.5 }}>{title}</Box>
      <Box sx={{ fontSize: 13.5, color: C.muted, mt: '5px', maxWidth: 320, lineHeight: 1.55 }}>{body}</Box>
      {action && <Box sx={{ mt: '16px' }}>{action}</Box>}
    </Box>
  )
}

function SignIn({ collection }) {
  const navigate = useNavigate()
  const { pathname, search } = useLocation()
  const [signup, setSignup] = React.useState(null)
  React.useEffect(() => {
    loadUiConfig()
      .then((config) => setSignup(signupLabel(config.account_signup)))
      .catch(() => {})
  }, [])
  const closed = adminsOnly()
  return (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'center',
        gap: '12px',
        flexWrap: 'wrap',
        p: closed ? '12px 16px' : '12px 12px 12px 16px',
        borderRadius: '10px',
        border: `1px solid ${C.border}`,
        bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.03)',
        fontSize: 14,
        color: C.muted,
      }}
    >
      <Box sx={{ flex: '1 1 180px' }}>
        {closed
          ? 'Only administrators can comment here.'
          : collection
            ? 'Sign in to comment.'
            : 'Sign in to comment and react.'}
      </Box>
      {!closed && signup && (
        <SButton size="sm" onClick={() => navigate(`/request-account?next=${encodeURIComponent(pathname + search)}`)}>
          {signup}
        </SButton>
      )}
      {!closed && (
        <SButton
          size="sm"
          variant="primary"
          onClick={() => navigate(`/login?next=${encodeURIComponent(pathname + search)}`)}
        >
          Sign in
        </SButton>
      )}
    </Box>
  )
}

const span = (seconds) => {
  const [n, unit] =
    seconds >= 5400
      ? [Math.round(seconds / 3600), 'hour']
      : seconds > 60
        ? [Math.ceil(seconds / 60), 'minute']
        : [1, 'minute']
  return `${n} ${unit}${n === 1 ? '' : 's'}`
}

/** In the writing box's place for someone timed out or banned. */
function Stopped({ stopped, onOver, collection }) {
  const [, tick] = React.useState(0)
  const until = stopped.until ? parseIso(stopped.until).getTime() : null
  const left = until === null ? null : (until - Date.now()) / 1000
  React.useEffect(() => {
    if (left === null) return undefined
    if (left <= 0) {
      onOver()
      return undefined
    }
    const t = setTimeout(() => tick((n) => n + 1), Math.min(left * 1000 + 200, 15000))
    return () => clearTimeout(t)
  })
  return (
    <Box
      role="status"
      sx={{
        p: '14px 16px',
        borderRadius: '10px',
        border: '1px solid rgba(255, 220, 72, 0.35)',
        bgcolor: 'rgba(255, 220, 72, 0.07)',
        fontSize: 13.5,
        color: 'var(--fs-warn, #FFE58A)',
      }}
    >
      {left === null
        ? 'You’re banned from commenting. You can still read.'
        : `You’re timed out for ${span(Math.max(1, left))}. You can still read${collection ? '' : ' and react'}.`}
    </Box>
  )
}

function SortButton({ sort, onSort }) {
  const [anchor, setAnchor] = React.useState(null)
  return (
    <>
      <ButtonBase
        aria-haspopup="menu"
        aria-label={`Order: ${SORTS.find(([k]) => k === sort)[1]}`}
        onClick={(e) => setAnchor(e.currentTarget)}
        sx={{
          gap: '4px',
          height: 32,
          px: '10px',
          borderRadius: '8px',
          border: `1px solid ${C.border}`,
          fontFamily: 'inherit',
          fontSize: 13,
          fontWeight: 600,
          '&:hover, &.Mui-focusVisible': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.06)' },
        }}
      >
        {SORTS.find(([k]) => k === sort)[1]}
        <ExpandMoreIcon sx={{ fontSize: 18, color: C.muted }} />
      </ButtonBase>
      <Menu
        open={Boolean(anchor)}
        anchorEl={anchor}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        slotProps={{ paper: { sx: { ...menuPaperSx, minWidth: 130 } } }}
      >
        {SORTS.map(([k, label]) => (
          <MenuItem
            key={k}
            selected={k === sort}
            sx={menuItemSx()}
            onClick={() => {
              setAnchor(null)
              if (k !== sort) onSort(k)
            }}
          >
            {label}
          </MenuItem>
        ))}
      </Menu>
    </>
  )
}

const Skeleton = ({ size }) =>
  [0, 1, 2].map((i) => (
    <Box
      key={i}
      sx={{
        display: 'flex',
        gap: '12px',
        '& i': { display: 'block', bgcolor: 'rgb(var(--fs-line) / 0.09)', borderRadius: '5px' },
      }}
    >
      <Box component="i" sx={{ width: size, height: size, borderRadius: '50% !important' }} />
      <Box sx={{ flex: 1 }}>
        <Box component="i" sx={{ width: 130, height: 12, mt: '4px' }} />
        <Box component="i" sx={{ width: `${82 - i * 17}%`, height: 12, mt: '10px' }} />
      </Box>
    </Box>
  ))

/** A video's comments. `data` is useComments'; `onSeek(seconds)` moves the player to
 * a time in a comment, and `clock` is its play clock, for tagging one. `small` is the video
 * window's panel, whose tab is the heading: the comments scroll, and writing one stays under
 * them. `collection` is for the ones a video has in a collection, which aren't its own. */
export default function Comments({ data, small, duration, onSeek, clock, collection }) {
  const [replying, setReplying] = React.useState(null)
  const [guestName, setGuestName] = React.useState(() => localStorage.getItem(GUEST_NAME) || '')
  const [naming, setNaming] = React.useState(!guestName)
  const [loadingMore, setLoadingMore] = React.useState(false)
  // `me`: the account's name and picture; null for a guest.
  const { status, state, comments, total, stopped, sort, me } = data

  // Everyone in the threads, for completing @names.
  const names = React.useMemo(() => {
    const all = comments.flatMap((c) => [c, ...c.replies]).map((c) => c.name)
    return [...new Set(all)].filter((n) => n && n !== me?.name)
  }, [comments, me?.name])

  if (state === 'disabled') return null
  const ready = status === 'ready'
  const off = ready && state === 'off'
  const guest = !me
  // Signing in gets nobody but an administrator further.
  const closed = adminsOnly()
  const send = async (text, parentId) => {
    await data.add(text, { parentId, name: guest ? guestName.trim() : undefined })
    if (guest) {
      localStorage.setItem(GUEST_NAME, guestName.trim())
      setNaming(false)
    }
  }
  const more = async () => {
    setLoadingMore(true)
    await data
      .loadMore()
      .catch(() => showToast({ severity: 'error', message: 'The next comments couldn’t be loaded. Try again.' }))
    setLoadingMore(false)
  }
  const who = me || { name: guestName || 'Guest' }
  const ctx = {
    data,
    small,
    me: who,
    names,
    duration,
    onSeek,
    replying,
    setReplying,
    send,
    canReply: !stopped && !(guest && !guestName.trim()),
  }

  const writing =
    stopped === 'signin' ? (
      <SignIn collection={collection} />
    ) : stopped ? (
      <Stopped stopped={stopped} onOver={data.allowAgain} collection={collection} />
    ) : (
      <Composer
        who={who}
        size={small ? 28 : 34}
        names={names}
        ready={!guest || Boolean(guestName.trim())}
        onSend={(text) => send(text)}
        clock={clock}
        bar={small}
        {...(small && { placeholder: 'Write a comment, or 1:20 and a comment', action: 'Post' })}
        above={
          guest &&
          naming && (
            <TextInput
              value={guestName}
              aria-label="Your name"
              placeholder="Your name"
              maxLength={24}
              autoComplete="nickname"
              onChange={(e) => setGuestName(e.target.value)}
              onKeyDown={(e) => e.stopPropagation()}
              sx={{ mb: '8px' }}
            />
          )
        }
        note={
          guest &&
          (naming ? (
            `Comments from guests go under a name you pick.${closed ? '' : ' Sign in to edit or delete one later.'}`
          ) : (
            <>
              Commenting as {guestName}, a guest.{closed ? '' : ' Sign in to edit or delete it later.'}{' '}
              <Box
                component="button"
                type="button"
                onClick={() => setNaming(true)}
                sx={{ p: 0, border: 0, background: 'none', font: 'inherit', color: C.link, cursor: 'pointer' }}
              >
                Change name
              </Box>
            </>
          ))
        }
      />
    )

  const list = (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: small ? '18px' : '22px', color: 'rgb(var(--fs-text))' }}>
      {!small && (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Box component="h2" sx={{ m: 0, fontSize: 17, fontWeight: 700 }}>
              {ready && !off && total > 0 ? `${total.toLocaleString()} comment${total === 1 ? '' : 's'}` : 'Comments'}
            </Box>
            {collection && !off && (
              <Box sx={{ mt: '3px', fontSize: 13, color: C.muted }}>
                Only in this collection, apart from the video’s own comments.
              </Box>
            )}
          </Box>
          {!off && total > 1 && <SortButton sort={sort} onSort={data.setSort} />}
        </Box>
      )}
      {off ? (
        <Note
          icon={CommentsDisabledOutlinedIcon}
          title={collection ? 'Comments are off in this collection' : 'Comments are off for this video'}
          body={collection ? undefined : 'People can still react to it.'}
        />
      ) : status === 'failed' ? (
        <Note
          icon={CloudOffIcon}
          title="The comments couldn’t load"
          body="Check your connection and try again."
          action={<SButton onClick={data.retry}>Try again</SButton>}
        />
      ) : (
        <>
          {!small && writing}
          {status === 'loading' && <Skeleton size={small ? 28 : 34} />}
          {ready && comments.length === 0 && (
            <Note
              icon={ChatBubbleOutlineIcon}
              title="No comments yet"
              body={
                closed && stopped === 'signin'
                  ? undefined
                  : `Say something about it. ${
                      collection
                        ? 'A time like 0:19 becomes a link to that moment.'
                        : 'Start with a time like 0:19 to mark that moment.'
                    }`
              }
            />
          )}
          {ready && comments.map((c) => <Comment key={c.id} c={c} ctx={ctx} />)}
          {ready && data.more && (
            <SButton onClick={more} disabled={loadingMore} sx={{ alignSelf: 'center' }}>
              {loadingMore ? 'Loading…' : 'Show more comments'}
            </SButton>
          )}
        </>
      )}
    </Box>
  )
  if (!small) return list
  return (
    <>
      <div className="scroll">{list}</div>
      {!off && status !== 'failed' && <div className="write">{writing}</div>}
    </>
  )
}
