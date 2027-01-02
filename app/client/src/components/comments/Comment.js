import React from 'react'
import { Link } from 'react-router-dom'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import Divider from '@mui/material/Divider'
import IconButton from '@mui/material/IconButton'
import Menu from '@mui/material/Menu'
import MenuItem from '@mui/material/MenuItem'
import BlockIcon from '@mui/icons-material/Block'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import MoreVertIcon from '@mui/icons-material/MoreVert'
import TimerOutlinedIcon from '@mui/icons-material/TimerOutlined'
import { SButton, menuItemSx, menuPaperSx } from '../settings/SettingsUI'
import { showToast } from '../../common/trash'
import { CommentService } from '../../services'
import { Avatar, LIVE_COLORS as C, RoleBadge, ago, longDate, parseIso } from '../live/liveUi'
import { MessageText, mentionKey } from '../live/emotes'
import Composer from './Composer'
import { refusalOf } from './useComments'

const TIMEOUTS = [
  [600, '10 minutes'],
  [3600, '1 hour'],
  [86400, '1 day'],
]
const MONTH_MS = 30 * 86400 * 1000
const TIME_RE = /^((?:\d{1,2}:)?\d{1,2}:\d{2})([.,!?:;)]*)$/

const secondsOf = (time) => time.split(':').reduce((total, part) => total * 60 + Number(part), 0)

/** How long ago, or the date once that is easier to place. */
const when = (at) => {
  const d = parseIso(at)
  return d && Date.now() - d.getTime() > MONTH_MS ? longDate(at) : ago(at)
}

/** A comment's text: emotes and @names as in live chat, and times that jump there. */
function CommentText({ text, duration, onSeek }) {
  return (
    <MessageText
      text={text}
      word={(word, key) => {
        const m = onSeek && word.match(TIME_RE)
        if (!m || (duration && secondsOf(m[1]) > duration)) return null
        return (
          <React.Fragment key={key}>
            <Box
              component="button"
              type="button"
              onClick={() => onSeek(secondsOf(m[1]))}
              sx={{
                p: 0,
                border: 0,
                background: 'none',
                font: 'inherit',
                fontWeight: 600,
                color: C.link,
                cursor: 'pointer',
                fontVariantNumeric: 'tabular-nums',
                '&:hover, &:focus-visible': { textDecoration: 'underline' },
              }}
            >
              {m[1]}
            </Box>
            {m[2]}
          </React.Fragment>
        )
      }}
    />
  )
}

function CommentMenu({ c, onEdit, onDelete, onRestrict }) {
  const [anchor, setAnchor] = React.useState(null)
  if (!c.can_edit && !c.can_delete && !c.can_restrict) return null
  const item = (icon, text, action, danger) => (
    <MenuItem
      key={text}
      sx={menuItemSx(danger)}
      onClick={() => {
        setAnchor(null)
        action()
      }}
    >
      {icon}
      {text}
    </MenuItem>
  )
  const rule = (key) => <Divider key={key} sx={{ my: '5px !important', mx: '4px', borderColor: 'rgb(var(--fs-line) / 0.14)' }} />
  const byIp = c.role === 'guest' ? ' (by IP)' : ''
  return (
    <>
      <IconButton
        className="more"
        size="small"
        aria-label={`More for ${c.name}’s comment`}
        aria-haspopup="menu"
        onClick={(e) => setAnchor(e.currentTarget)}
        sx={{
          p: '2px',
          my: '-3px',
          color: anchor ? '#fff' : C.muted,
          opacity: anchor ? 1 : 0,
          '&:focus-visible': { opacity: 1 },
          '@media (hover: none)': { opacity: 1 },
        }}
      >
        <MoreVertIcon sx={{ fontSize: 18 }} />
      </IconButton>
      <Menu
        open={Boolean(anchor)}
        anchorEl={anchor}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        slotProps={{ paper: { sx: { ...menuPaperSx, minWidth: 0 } } }}
      >
        {c.can_edit && item(<EditOutlinedIcon />, 'Edit', onEdit)}
        {c.can_delete && item(<DeleteOutlineIcon />, c.can_edit ? 'Delete' : 'Delete comment', onDelete, c.can_edit)}
        {c.can_restrict && [
          rule('rule'),
          <Box
            key="heading"
            sx={{
              px: '10px',
              pt: '5px',
              pb: '3px',
              fontSize: 11.5,
              fontWeight: 700,
              letterSpacing: '0.06em',
              color: C.faint,
              textTransform: 'uppercase',
            }}
          >
            Time out{byIp}
          </Box>,
          ...TIMEOUTS.map(([seconds, label]) => item(<TimerOutlinedIcon />, label, () => onRestrict(seconds, label))),
          rule('rule2'),
          item(<BlockIcon />, `Ban ${c.name}${byIp}`, () => onRestrict(null), true),
        ]}
      </Menu>
    </>
  )
}

/** One comment, or a reply (`thread` is then the comment it stands under). `ctx` is what
 * the list hands every one: its data, `onSeek`, `duration`, who is writing, and which one is
 * being answered. */
export default function Comment({ c, thread, ctx }) {
  const { data, small, me, names, canReply, replying, setReplying } = ctx
  const [mode, setMode] = React.useState(null)
  const [busy, setBusy] = React.useState(false)
  const failed = (text) => (e) => showToast({ severity: 'error', message: refusalOf(e, text).text })
  const size = thread || small ? 28 : 34

  const remove = async () => {
    setBusy(true)
    await data.remove(c.id).catch(failed('The comment couldn’t be deleted. Try again.'))
    setBusy(false)
    setMode(null)
  }
  const restrict = (seconds, label) =>
    data
      .restrict(c.id, seconds)
      .then((r) => {
        const gone = r.removed ? ` Their ${r.removed === 1 ? 'comment' : `${r.removed} comments`} here went with it.` : ''
        showToast({
          message: seconds === null ? `${c.name} is banned.${gone}` : `${c.name} is timed out for ${label}.`,
          action: {
            label: seconds === null ? 'Lift the ban' : 'Undo',
            onClick: () => CommentService.liftRestriction(r.id).catch(failed('That couldn’t be undone. Try again.')),
          },
        })
      })
      .catch(failed('That didn’t work. Try again.'))

  const under = thread || c
  const answering = replying?.under === under.id && !thread
  const replies = c.replies?.length > 0 || answering
  return (
    <Box
      component="article"
      aria-label={c.deleted ? 'A deleted comment' : `${c.name}’s comment`}
      sx={{
        display: 'flex',
        gap: '12px',
        alignItems: 'flex-start',
        '& > div > div:hover > div > .more': { opacity: 1 },
      }}
    >
      {c.deleted ? (
        <Box sx={{ width: size, height: size, borderRadius: '50%', bgcolor: 'rgb(var(--fs-line) / 0.09)', flexShrink: 0 }} />
      ) : (
        <Avatar name={c.name} src={c.avatar_url} size={size} />
      )}
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Box>
          {c.deleted ? (
            <Box sx={{ fontSize: 14, color: C.faint, lineHeight: `${size}px` }}>This comment was deleted.</Box>
          ) : (
            <>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: '7px', fontSize: 13.5, minHeight: 20 }}>
                {c.role !== 'user' && (
                  <Box sx={{ mr: '-5px' }}>
                    <RoleBadge role={c.role} />
                  </Box>
                )}
                <Box
                  {...(c.username ? { component: Link, to: `/u/${c.username}` } : {})}
                  sx={{
                    fontWeight: 700,
                    color: 'inherit',
                    textDecoration: 'none',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                    ...(c.username && { '&:hover': { textDecoration: 'underline' } }),
                  }}
                >
                  {c.name}
                </Box>
                {c.uploader && (
                  <Box
                    sx={{
                      px: '7px',
                      height: 18,
                      lineHeight: '17px',
                      borderRadius: '5px',
                      fontSize: 11,
                      fontWeight: 700,
                      color: 'rgb(var(--fs-pale))',
                      bgcolor: 'rgb(var(--fs-raised))',
                      border: '1px solid rgb(var(--fs-edge))',
                      boxSizing: 'border-box',
                      flexShrink: 0,
                    }}
                  >
                    {ctx.collection ? 'Creator' : 'Uploader'}
                  </Box>
                )}
                <Box
                  title={parseIso(c.at)?.toLocaleString()}
                  sx={{ color: C.faint, fontSize: 12.5, whiteSpace: 'nowrap' }}
                >
                  {when(c.at)}
                  {c.edited && ' · edited'}
                </Box>
                <Box sx={{ flex: 1 }} />
                <CommentMenu
                  c={c}
                  onEdit={() => setMode('edit')}
                  onDelete={() => setMode('delete')}
                  onRestrict={restrict}
                />
              </Box>
              {mode === 'edit' ? (
                <Box sx={{ mt: '8px' }}>
                  <Composer
                    open
                    value={c.text}
                    action="Save"
                    placeholder="Edit your comment"
                    names={names}
                    onCancel={() => setMode(null)}
                    onSend={(text) => data.edit(c.id, text).then(() => setMode(null))}
                  />
                </Box>
              ) : (
                <Box
                  sx={{
                    mt: '3px',
                    fontSize: 14.5,
                    lineHeight: 1.5,
                    color: 'rgb(var(--fs-bright))',
                    overflowWrap: 'anywhere',
                    whiteSpace: 'pre-wrap',
                  }}
                >
                  <CommentText text={c.text} duration={ctx.duration} onSeek={ctx.onSeek} />
                </Box>
              )}
              {mode === 'delete' && (
                <Box
                  role="alertdialog"
                  aria-label="Delete this comment?"
                  sx={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '8px',
                    flexWrap: 'wrap',
                    mt: '10px',
                    p: '10px 10px 10px 14px',
                    borderRadius: '10px',
                    bgcolor: 'rgba(255, 122, 134, 0.07)',
                    border: '1px solid rgba(255, 122, 134, 0.3)',
                    fontSize: 13.5,
                  }}
                >
                  <Box sx={{ flex: '1 1 110px' }}>Delete this comment?</Box>
                  <SButton size="sm" variant="ghost" onClick={() => setMode(null)}>
                    Keep it
                  </SButton>
                  <SButton size="sm" variant="danger" disabled={busy} onClick={remove}>
                    Delete
                  </SButton>
                </Box>
              )}
              {!mode && canReply && !under.deleted && (
                <ButtonBase
                  onClick={() => setReplying({ under: under.id, to: thread ? c.name : null, name: c.name })}
                  sx={{
                    mt: '5px',
                    ml: '-6px',
                    px: '6px',
                    height: 24,
                    borderRadius: '6px',
                    fontFamily: 'inherit',
                    fontSize: 12.5,
                    fontWeight: 600,
                    color: C.muted,
                    '&:hover, &.Mui-focusVisible': { color: '#fff', bgcolor: 'rgba(255,255,255,0.06)' },
                  }}
                >
                  Reply
                </ButtonBase>
              )}
            </>
          )}
        </Box>
        {replies && (
          <Box
            sx={{
              mt: '14px',
              pl: '14px',
              ml: small ? '-24px' : '-28px',
              borderLeft: '2px solid rgb(var(--fs-line) / 0.13)',
              display: 'flex',
              flexDirection: 'column',
              gap: '16px',
            }}
          >
            {c.replies.map((r) => (
              <Comment key={r.id} c={r} thread={c} ctx={ctx} />
            ))}
            {answering && (
              <Composer
                key={replying.name}
                who={me}
                size={28}
                open
                value={replying.to ? `@${replying.to.replace(/\s+/g, '')} ` : ''}
                placeholder={`Reply to ${replying.name}…`}
                action="Reply"
                names={[replying.name, ...names.filter((n) => mentionKey(n) !== mentionKey(replying.name))]}
                onCancel={() => setReplying(null)}
                onSend={(text) => ctx.send(text, c.id).then(() => setReplying(null))}
              />
            )}
          </Box>
        )}
      </Box>
    </Box>
  )
}
