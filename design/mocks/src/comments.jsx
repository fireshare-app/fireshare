import React from 'react'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import IconButton from '@mui/material/IconButton'
import EmojiEmotionsOutlinedIcon from '@mui/icons-material/EmojiEmotionsOutlined'
import ChatBubbleOutlineIcon from '@mui/icons-material/ChatBubbleOutline'
import CommentsDisabledOutlinedIcon from '@mui/icons-material/CommentsDisabledOutlined'
import MoreVertIcon from '@mui/icons-material/MoreVert'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import TimerOutlinedIcon from '@mui/icons-material/TimerOutlined'
import BlockIcon from '@mui/icons-material/Block'
import CloseIcon from '@mui/icons-material/Close'
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import DownloadIcon from '@mui/icons-material/Download'
import VisibilityIcon from '@mui/icons-material/Visibility'
import { labelSx } from '@app/common/modalStyles'
import { Avatar, LIVE_COLORS as C, RoleBadge, stamp } from '@app/components/live/liveUi'
import { SButton, SettingRow, SettingsCard, SettingsPage, SettingsSection, SwitchRow, TextInput } from '@app/components/settings/SettingsUI'
import { SwitchRow as EdSwitch, Segmented as EdSeg } from '@app/components/editor/ui'
import { Ed } from './editor'
import { LIBRARY, LibraryPage, SettingsScreen } from './library'
import { scene } from './scene'
import { GameChip, Player, Pop, Reactions, ShareButton, URL_, WatchPage, noop } from './watch'

const BOTH = ['desktop', 'phone']
const THREAD = [
  { id: 1, who: 'kestrel', when: '2 hours ago', text: 'You can hear the exact moment they realize at 0:19. Nobody even turned around', replies: [
    { id: 2, who: 'mika', op: true, when: '2 hours ago', text: 'I was reloading and accepted my fate' },
    { id: 3, who: 'Juno', when: 'An hour ago', text: '@mika the scream at 0:22 says otherwise' },
  ] },
  { id: 4, who: 'pixelpat', when: '3 hours ago', text: 'No armor, one grenade, three people. That is not a plan, that is a coin toss.', edited: true },
  { id: 5, who: 'bramble', role: 'guest', when: '5 hours ago', text: 'Came from the stream, still laughing' },
  { id: 6, who: 'tamsin', when: 'Yesterday', text: 'Save this one for the montage' },
]

/** Times in a comment jump the player there; names light up as they do in chat. */
const Rich = ({ text }) => text.split(/(\d?\d:\d\d|@\w+)/).map((p, i) => (/^\d?\d:\d\d$/.test(p) ? <Box key={i} component="a" sx={{ color: C.link, fontWeight: 600, cursor: 'pointer', fontVariantNumeric: 'tabular-nums', '&:hover': { textDecoration: 'underline' } }}>{p}</Box> : /^@/.test(p) ? <b key={i}>{p}</b> : p))

function Composer({ who = 'nova', value = '', placeholder = 'Add a comment…', open, action = 'Comment', error, onCancel, note, size = 34, autoGuest }) {
  const [text, setText] = React.useState(value)
  const [focus, setFocus] = React.useState(false)
  const show = open || focus || text
  return (
    <Box sx={{ display: 'flex', gap: '12px', alignItems: 'flex-start' }}>
      {who && <Avatar name={who} size={size} />}
      <Box sx={{ flex: 1, minWidth: 0 }}>
        {autoGuest}
        <Box sx={{ borderRadius: '10px', border: `1px solid ${error ? '#FF7A86' : open || focus ? '#3399FF' : 'rgba(255,255,255,0.16)'}`, bgcolor: 'rgba(255,255,255,0.04)', p: '9px 6px 7px 12px' }}>
          <Box component="textarea" aria-label={placeholder} placeholder={placeholder} rows={show ? 2 : 1} value={text} onChange={(e) => setText(e.target.value)} onFocus={() => setFocus(true)} onBlur={() => setFocus(false)}
            sx={{ display: 'block', width: '100%', p: 0, border: 0, outline: 0, resize: 'none', bgcolor: 'transparent', color: '#fff', font: 'inherit', fontSize: 14.5, lineHeight: 1.45, '&::placeholder': { color: C.faint, opacity: 1 } }} />
          {show && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', mt: '6px' }}>
              <IconButton size="small" aria-label="Emotes" sx={{ color: C.muted, ml: '-6px' }}><EmojiEmotionsOutlinedIcon sx={{ fontSize: 20 }} /></IconButton>
              <Box sx={{ flex: 1 }} />
              {text.length > 700 && <Box sx={{ fontSize: 12, color: C.faint }}>{1000 - text.length}</Box>}
              <SButton size="sm" variant="ghost" onClick={onCancel || (() => setText(''))}>Cancel</SButton>
              <SButton size="sm" variant="primary" disabled={!text.trim()}>{action}</SButton>
            </Box>
          )}
        </Box>
        {(error || note) && <Box role={error ? 'alert' : undefined} sx={{ display: 'flex', gap: '6px', mt: '7px', fontSize: 12.5, lineHeight: 1.5, color: error ? C.danger : C.faint, '& svg': { fontSize: 16, mt: '1px' } }}>{error && <ErrorOutlineIcon />}{error || note}</Box>}
      </Box>
    </Box>
  )
}

function Comment({ c, small, menuFor, mode, reply }) {
  const editing = mode === 'edit' && c.id === 4
  const removing = mode === 'delete' && c.id === 4
  const menu = menuFor?.[c.id]
  return (
    <Box sx={{ display: 'flex', gap: '12px', alignItems: 'flex-start', '& .more': { opacity: menu ? 1 : 0 }, '&:hover > div > div > .more': { opacity: 1 } }}>
      <Avatar name={c.who} size={reply || small ? 28 : 34} />
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: '7px', fontSize: 13.5, position: 'relative', minHeight: 20 }}>
          {c.role && <Box sx={{ mr: '-5px' }}><RoleBadge role={c.role} /></Box>}
          <Box sx={{ fontWeight: 700 }}>{c.who}</Box>
          {c.op && <Box sx={{ px: '7px', height: 18, lineHeight: '17px', borderRadius: '5px', fontSize: 11, fontWeight: 700, color: '#99CCF3', bgcolor: '#132F4C', border: '1px solid #265D97' }}>Uploader</Box>}
          <Box sx={{ color: C.faint, fontSize: 12.5, whiteSpace: 'nowrap' }}>{c.when}{c.edited && ' · edited'}</Box>
          <Box sx={{ flex: 1 }} />
          <IconButton className="more" size="small" aria-label={`More for ${c.who}'s comment`} sx={{ p: '2px', my: '-3px', color: menu ? '#fff' : C.muted, '@media (hover: none)': { opacity: 1 } }}><MoreVertIcon sx={{ fontSize: 18 }} /></IconButton>
          {menu && <Pop items={menu} sx={{ top: 26, right: 0 }} />}
        </Box>
        {editing ? (
          <Box sx={{ mt: '8px' }}><Composer who={null} open value={c.text} action="Save" placeholder="Edit your comment" /></Box>
        ) : (
          <Box sx={{ mt: '3px', fontSize: 14.5, lineHeight: 1.5, color: '#E7EBF0', overflowWrap: 'anywhere' }}><Rich text={c.text} /></Box>
        )}
        {removing && (
          <Box sx={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap', mt: '10px', p: '10px 10px 10px 14px', borderRadius: '10px', bgcolor: 'rgba(255, 122, 134, 0.07)', border: '1px solid rgba(255, 122, 134, 0.3)', fontSize: 13.5 }}>
            <Box sx={{ flex: '1 1 110px' }}>Delete this comment?</Box>
            <SButton size="sm" variant="ghost">Keep it</SButton>
            <SButton size="sm" variant="danger">Delete</SButton>
          </Box>
        )}
        {!editing && !removing && <ButtonBase sx={{ mt: '5px', ml: '-6px', px: '6px', height: 24, borderRadius: '6px', fontFamily: 'inherit', fontSize: 12.5, fontWeight: 600, color: C.muted, '&:hover': { color: '#fff', bgcolor: 'rgba(255,255,255,0.06)' } }}>Reply</ButtonBase>}
        {(c.replies || (mode === 'reply' && c.id === 4)) && (
          <Box sx={{ mt: '14px', pl: '14px', ml: small ? '-24px' : '-28px', borderLeft: '2px solid rgba(194, 224, 255, 0.13)', display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {c.replies?.map((r) => <Comment key={r.id} c={r} reply small={small} menuFor={menuFor} mode={mode} />)}
            {mode === 'reply' && c.id === 4 && <Composer size={28} open value="Worked out better than the plan " placeholder="Reply to pixelpat…" action="Reply" />}
          </Box>
        )}
      </Box>
    </Box>
  )
}

const Gone = ({ icon: Icon, title, body }) => (
  <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', textAlign: 'center', py: '40px', px: 2 }}>
    <Box sx={{ width: 48, height: 48, borderRadius: '12px', display: 'grid', placeItems: 'center', bgcolor: 'rgba(51,153,255,0.12)', color: C.link, mb: '14px' }}><Icon /></Box>
    <Box sx={{ fontWeight: 700, fontSize: 15.5 }}>{title}</Box>
    <Box sx={{ fontSize: 13.5, color: C.muted, mt: '5px', maxWidth: 320, lineHeight: 1.55 }}>{body}</Box>
  </Box>
)

const SignIn = () => (
  <Box sx={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap', p: '12px 12px 12px 16px', borderRadius: '10px', border: `1px solid ${C.border}`, bgcolor: 'rgba(255,255,255,0.03)', fontSize: 14, color: C.muted }}>
    <Box sx={{ flex: '1 1 180px' }}>Sign in to comment and react.</Box>
    <SButton size="sm" variant="primary">Sign in</SButton>
  </Box>
)

const MENUS = {
  own: { 4: [[<EditOutlinedIcon />, 'Edit'], [<DeleteOutlineIcon />, 'Delete', { danger: true }]] },
  mod: { 5: [[<DeleteOutlineIcon />, 'Delete comment'], '-', 'TIME OUT (BY IP)', [<TimerOutlinedIcon />, '10 minutes'], [<TimerOutlinedIcon />, '1 hour'], [<TimerOutlinedIcon />, '1 day'], '-', [<BlockIcon />, 'Ban bramble (by IP)', { danger: true }]] },
}

export function Comments({ state = 'default', small, head = true }) {
  const list = THREAD
  const top = {
    signedout: <SignIn />,
    guest: <Composer who="bramble" open value="Heard this from the next room" note="Commenting as bramble, a guest. Sign in to edit or delete it later." />,
    blocked: <Composer open value="that was absolute g4rbage" error="That comment has a word this server blocks. Change it and try again." />,
    timeout: <Box sx={{ p: '14px 16px', borderRadius: '10px', border: '1px solid rgba(255, 220, 72, 0.35)', bgcolor: 'rgba(255, 220, 72, 0.07)', fontSize: 13.5, color: '#FFE58A' }}>You’re timed out for 8 minutes. You can still read and react.</Box>,
  }[state] || <Composer />
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: small ? '18px' : '22px', color: '#fff' }}>
      {head && (
        <Box sx={{ display: 'flex', alignItems: 'center' }}>
          <Box component="h2" sx={{ m: 0, flex: 1, fontSize: 17, fontWeight: 700 }}>{['empty', 'off'].includes(state) ? 'Comments' : state === 'loading' ? 'Comments' : '6 comments'}</Box>
          {!['empty', 'off', 'loading'].includes(state) && <ButtonBase sx={{ gap: '4px', height: 32, px: '10px', borderRadius: '8px', border: `1px solid ${C.border}`, fontFamily: 'inherit', fontSize: 13, fontWeight: 600 }}>Newest<ExpandMoreIcon sx={{ fontSize: 18, color: C.muted }} /></ButtonBase>}
        </Box>
      )}
      {state === 'off' ? <Gone icon={CommentsDisabledOutlinedIcon} title="Comments are off for this video" body="People can still react to it." /> : (
        <>
          {top}
          {state === 'empty' && <Gone icon={ChatBubbleOutlineIcon} title="No comments yet" body="Say something about it. Type a time like 0:19 to link that moment." />}
          {state === 'loading' && [0, 1, 2].map((i) => (
            <Box key={i} sx={{ display: 'flex', gap: '12px', '& i': { display: 'block', bgcolor: 'rgba(194,224,255,0.09)', borderRadius: '5px' } }}>
              <Box component="i" sx={{ width: 34, height: 34, borderRadius: '50% !important' }} />
              <Box sx={{ flex: 1 }}><Box component="i" sx={{ width: 130, height: 12, mt: '4px' }} /><Box component="i" sx={{ width: `${82 - i * 17}%`, height: 12, mt: '10px' }} /></Box>
            </Box>
          ))}
          {!['empty', 'loading'].includes(state) && list.map((c) => <Comment key={c.id} c={c.id === 4 && ['own', 'edit', 'delete'].includes(state) ? { ...c, who: 'nova' } : c} small={small} mode={state} menuFor={MENUS[state]} />)}
        </>
      )}
    </Box>
  )
}

const Section = ({ children }) => <Box sx={{ bgcolor: C.page, px: { xs: 2, sm: 3 }, py: { xs: 2.5, sm: 4 } }}><Box sx={{ maxWidth: 820, mx: 'auto' }}>{children}</Box></Box>

function WatchComments({ phone, state }) {
  const none = ['empty', 'loading'].includes(state)
  return (
    <WatchPage
      phone={phone}
      signedOut={['signedout', 'guest'].includes(state)}
      comments={state === 'off' ? null : none ? 0 : 6}
      reactions={<Reactions key={state} small={phone} open={state === 'react'} start={state === 'empty' ? {} : ['signedout', 'guest'].includes(state) ? { '🔥': [18], '😂': [6], '😮': [4] } : undefined} disabled={state === 'signedout'} />}
      below={<Section><Comments key={state} state={state} /></Section>}
    />
  )
}

// ── In the video modal ──

const actionBtn = { width: 34, height: 34, borderRadius: '8px', border: '1px solid #FFFFFF26', bgcolor: '#FFFFFF0D', color: '#FFFFFFB3', display: 'grid', placeItems: 'center' }

export function VideoModal({ phone, tab: first = 'video', state = 'default' }) {
  const [tab, setTab] = React.useState(first)
  const tabs = [['video', 'Now playing'], ['comments', 'Comments', state === 'empty' ? 0 : 6]]
  const body = (
    <>
      <Box sx={{ flexShrink: 0, display: 'flex', alignItems: 'center', px: 2.5, borderBottom: '1px solid #FFFFFF14' }}>
        {tabs.map(([k, label, n]) => (
          <ButtonBase key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} sx={{ height: 58, mr: '18px', gap: '6px', fontFamily: 'inherit', fontSize: 13.5, fontWeight: 700, color: tab === k ? '#fff' : '#FFFFFF80', borderBottom: `2px solid ${tab === k ? '#3399FF' : 'transparent'}`, mb: '-1px', '&:hover': { color: '#fff' } }}>
            {label}{n > 0 && <Box component="span" sx={{ fontWeight: 600, color: tab === k ? '#99CCF3' : 'inherit' }}>{n}</Box>}
          </ButtonBase>
        ))}
        <Box sx={{ flex: 1 }} />
        <IconButton size="small" aria-label="Close" sx={{ color: '#FFFFFF80', bgcolor: '#FFFFFF14', borderRadius: '8px', width: 30, height: 30 }}><CloseIcon sx={{ fontSize: 17 }} /></IconButton>
      </Box>
      <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', p: '16px 20px' }}>
        {tab === 'comments' ? <Comments small head={false} state={state} /> : (
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            <Box>
              <Box sx={{ fontWeight: 900, fontSize: 21, letterSpacing: '-0.03em', lineHeight: 1.3 }}>One grenade, three down</Box>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: '10px', mt: '4px', fontSize: 14, color: '#FFFFFF55', whiteSpace: 'nowrap' }}>214 views<span>|</span>Dec 21, 2026<span>|</span><Box sx={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: 13, fontWeight: 600, color: '#fff' }}><Avatar name="mika" size={20} />mika</Box></Box>
            </Box>
            <GameChip />
            <Reactions small />
            <Box sx={{ fontSize: 14, lineHeight: 1.6 }}>Last ring, no armor, and exactly one grenade left. Clipped straight from Nova’s stream.</Box>
            <Box>
              <Box sx={{ ...labelSx, mb: '6px' }}>Suggested</Box>
              {LIBRARY.slice(3, 7).map((v) => (
                <Box key={v.title} sx={{ display: 'flex', gap: 1.5, p: 1, mx: -1, borderRadius: '8px', '&:hover': { bgcolor: '#FFFFFF0D' } }}>
                  <Box sx={{ position: 'relative', width: 120, flexShrink: 0, aspectRatio: '16 / 9', borderRadius: '6px', overflow: 'hidden' }}>
                    <Box component="img" src={scene(v.game, v.n)} alt="" sx={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />
                    <Box sx={{ position: 'absolute', right: 4, bottom: 4, px: '4px', borderRadius: '3px', bgcolor: '#000000BF', fontSize: 11, fontWeight: 600, fontFamily: 'monospace' }}>{stamp(v.duration).slice(3)}</Box>
                  </Box>
                  <Box sx={{ minWidth: 0 }}>
                    <Box sx={{ fontSize: 13, fontWeight: 600, lineHeight: 1.35 }}>{v.title}</Box>
                    <Box sx={{ fontSize: 12, color: '#FFFFFF66', mt: '3px' }}>{v.date}</Box>
                  </Box>
                </Box>
              ))}
            </Box>
          </Box>
        )}
      </Box>
      <Box sx={{ flexShrink: 0, display: 'flex', alignItems: 'center', gap: '8px', p: '14px 20px', borderTop: '1px solid #FFFFFF14' }}>
        <Box sx={actionBtn}><VisibilityIcon sx={{ fontSize: 20 }} /></Box>
        <Box sx={actionBtn}><DownloadIcon sx={{ fontSize: 20 }} /></Box>
        <ShareButton />
        <Box sx={{ flex: 1 }} />
        <ButtonBase sx={{ ...actionBtn, width: 'auto', px: '12px', display: 'flex', gap: '6px', color: '#fff', fontFamily: 'inherit', fontSize: 13.5, fontWeight: 600 }}><EditOutlinedIcon sx={{ fontSize: 18 }} />Edit</ButtonBase>
      </Box>
    </>
  )
  return (
    <LibraryPage
      phone={phone}
      over={
        <Box sx={{ position: 'fixed', inset: 0, zIndex: 1300, bgcolor: 'rgba(0,0,0,0.7)', display: 'grid', placeItems: phone ? 'stretch' : 'center', color: '#fff' }}>
          <Box role="dialog" aria-label="One grenade, three down" sx={{ display: 'flex', flexDirection: phone ? 'column' : 'row', bgcolor: '#041223', borderRadius: phone ? 0 : '8px', overflow: 'hidden', boxShadow: '0 25px 60px rgba(0,0,0,0.8)', ...(phone ? { height: '100%' } : { width: 1248, height: 507 }) }}>
            <Box sx={{ position: 'relative', flexShrink: 0, ...(phone ? { aspectRatio: '16 / 9' } : { width: 902, height: '100%' }) }}><Player phone={phone} playing /></Box>
            <Box sx={{ flex: 1, minWidth: 0, minHeight: 0, display: 'flex', flexDirection: 'column', borderLeft: phone ? 0 : '1px solid #FFFFFF14' }}>{body}</Box>
          </Box>
        </Box>
      }
    />
  )
}

// ── Settings ──

export function CommentSettings({ phone, state }) {
  const [on, setOn] = React.useState(state !== 'off')
  const [guests, setGuests] = React.useState(false)
  return (
    <SettingsScreen phone={phone} active="comments">
      <SettingsPage title="Comments & chat" description="What people can say under videos and in live chat.">
        <SettingsSection title="Comments">
          <SettingsCard>
            <SwitchRow id="c-on" title="Comments on videos" description="Anyone who can watch a video can read its comments. Each video can also turn them off." checked={on} onChange={setOn} />
            <SwitchRow id="c-guest" nested title="Guests can comment" description="Signed-out visitors comment under a nickname, and are timed out and banned by IP address." checked={guests} onChange={setGuests} disabled={!on} />
          </SettingsCard>
        </SettingsSection>
        <BlockedWords state={state} />
        <SettingsSection title="Moderation" description="Uploaders moderate their own videos, and streamers their own chat.">
          <SettingsCard>
            <SettingRow title="Timed out and banned" description="One list for comments and live chat. 2 people are on it."><SButton>View</SButton></SettingRow>
            <SettingRow title="Who moderates everything" description="Give an account the Moderate comments permission in Users."><SButton>Open Users</SButton></SettingRow>
          </SettingsCard>
        </SettingsSection>
      </SettingsPage>
    </SettingsScreen>
  )
}

function BlockedWords() {
  const [words, setWords] = React.useState(['garbage', 'trash player', 'uninstall', 'freeloader'])
  const [text, setText] = React.useState('')
  const add = () => { if (text.trim()) setWords([...words, text.trim().toLowerCase()]); setText('') }
  return (
    <SettingsSection title="Blocked words" description="For comments and live chat. A message with one isn’t sent, and its writer is told why. Moderators aren’t checked.">
      <SettingsCard sx={{ p: { xs: '16px', sm: '20px' } }}>
        <Box component="form" onSubmit={(e) => { e.preventDefault(); add() }} sx={{ display: 'flex', gap: '10px' }}>
          <TextInput placeholder="Add a word or phrase" aria-label="Add a word or phrase" value={text} onChange={(e) => setText(e.target.value)} />
          <SButton type="submit" sx={{ height: 38 }}>Add</SButton>
        </Box>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: '8px', mt: '14px' }}>
          {words.map((w) => (
            <Box key={w} sx={{ display: 'inline-flex', alignItems: 'center', height: 30, pl: '11px', pr: '3px', borderRadius: '8px', bgcolor: '#132F4C', border: '1px solid #265D97', fontSize: 13, fontWeight: 600 }}>
              {w}
              <IconButton size="small" aria-label={`Remove ${w}`} onClick={() => setWords(words.filter((x) => x !== w))} sx={{ p: '3px', ml: '4px', color: C.muted }}><CloseIcon sx={{ fontSize: 15 }} /></IconButton>
            </Box>
          ))}
        </Box>
        <Box sx={{ mt: '14px', fontSize: 12.5, color: C.faint, lineHeight: 1.5 }}>Matches whole words in any case, and simple swaps such as g4rbage. “Trashed” isn’t caught by “trash”.</Box>
      </SettingsCard>
    </SettingsSection>
  )
}

/** The editor's Access panel, with what viewers may do under it. */
export function AccessPanel({ audio, comments = true, tracks }) {
  const [say, setSay] = React.useState(comments)
  const [pick, setPick] = React.useState(Boolean(audio))
  const [offer, setOffer] = React.useState([true, false, false])
  return (
    <>
      <div className="e-ih"><h2>Access</h2></div>
      <div className="e-ib">
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>Who can see it</div>
          <EdSeg label="Visibility" value="public" onChange={noop} options={[['public', 'Public feed'], ['private', 'Private']]} />
          <span style={{ fontSize: 12.5, color: '#FFFFFF99', lineHeight: 1.5 }}>Shows on the public feed and its game and tag pages. Changes apply when you save.</span>
        </div>
        <div className="sec">
          <div className="lbl" style={{ margin: 0 }}>Link</div>
          <div className="linkf tc" style={{ flex: 'none' }}><span className="grow">{URL_}</span></div>
        </div>
        <div className="hr2" />
        <div className="sec" style={{ gap: 14 }}>
          <div className="lbl" style={{ margin: 0 }}>What viewers can do</div>
          <EdSwitch label="Comment on it" hint={say ? 'You can delete any comment here.' : 'Comments already made are hidden, not deleted.'} on={say} onChange={setSay} />
          {tracks && <EdSwitch label="Choose the audio track" hint={pick ? 'Viewers find the tracks you tick in the player’s settings.' : 'This recording has 3 tracks. Viewers hear only Game.'} on={pick} onChange={setPick} />}
          {tracks && pick && (
            <div className="sec" style={{ gap: 8 }}>
              {[['Game', 'Stereo, plays first'], ['Mic', 'Mono'], ['Discord', 'Stereo']].map(([n, d], i) => (
                <button key={n} type="button" role="checkbox" aria-checked={offer[i]} className={`pick1${offer[i] ? ' on' : ''}`} disabled={!i} onClick={() => setOffer(offer.map((x, k) => (k === i ? !x : x)))}>
                  <span className={`tickbox${offer[i] ? ' on' : ''}`} />
                  <span className="grow"><span style={{ display: 'block', fontSize: 13.5, fontWeight: 600 }}>{n}</span><span style={{ display: 'block', fontSize: 11.5, color: '#FFFFFF80', marginTop: 1 }}>{d}</span></span>
                </button>
              ))}
              <span style={{ fontSize: 12.5, color: '#FFFFFF99', lineHeight: 1.5 }}>Listen to a voice track before you share it. It can hold more than you remember saying.</span>
            </div>
          )}
        </div>
      </div>
    </>
  )
}

export const COMMENTS = [
  {
    id: 'comments', title: 'Comments, Watch page', sizes: BOTH, height: { desktop: 1720, phone: 1330 },
    note: 'The first screen stays as it is today; comments start just below it. Reactions, comments and Share take the row where the link box was. Reactions and the comment box work.',
    states: [['default', 'Signed in'], ['react', 'Reacting'], ['signedout', 'Signed out'], ['guest', 'As a guest', 'Only when an administrator lets guests comment.'], ['empty', 'None yet'], ['loading', 'Loading'], ['off', 'Turned off']],
    render: (p) => <WatchComments {...p} />,
  },
  {
    id: 'comment-write', title: 'Reply, edit, delete', sizes: BOTH, height: { desktop: 1720, phone: 1420 },
    note: 'Everything happens in place, without another dialog.',
    states: [['reply', 'Reply'], ['own', 'Your own menu'], ['edit', 'Edit'], ['delete', 'Delete'], ['mod', 'Moderator’s menu', 'The uploader, moderators and administrators see this. It has the same choices as live chat.'], ['blocked', 'Blocked word', 'The text stays, so it can be fixed.'], ['timeout', 'Timed out']],
    render: (p) => <WatchComments {...p} />,
  },
  {
    id: 'comment-modal', title: 'Comments, video window', sizes: BOTH,
    note: 'The panel’s “Now playing” title becomes the first of two tabs, so the video keeps playing beside the comments.',
    states: [['video', 'Now playing'], ['comments', 'Comments'], ['empty', 'None yet']],
    render: ({ phone, state }) => <VideoModal key={state} phone={phone} tab={state === 'video' ? 'video' : 'comments'} state={state === 'empty' ? 'empty' : 'default'} />,
  },
  {
    id: 'comment-settings', title: 'Comments & chat settings', sizes: BOTH, height: { desktop: 1000, phone: 1260 },
    note: 'A new Settings page. The blocked words list serves comments and live chat alike. Try adding one.',
    states: [['default', 'Default'], ['off', 'Comments off']],
    render: (p) => <CommentSettings key={p.state} {...p} />,
  },
  {
    id: 'comment-video', title: 'Comments on one video', sizes: ['desktop', 'narrow'],
    note: 'In the editor’s Access panel, with the video’s other viewer choices.',
    states: [['on', 'On'], ['off', 'Off']],
    render: ({ state }) => <Ed key={state} tool="access" panel={<AccessPanel comments={state === 'on'} />} />,
  },
]
