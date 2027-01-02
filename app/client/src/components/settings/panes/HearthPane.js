import React from 'react'
import Box from '@mui/material/Box'
import {
  SettingsPage,
  SettingsSection,
  SettingsCard,
  SettingRow,
  SwitchRow,
  SButton,
  IconBtn,
  TextInput,
  Segmented,
  SelectInput,
  Pill,
  monoSx,
  settingsLinkSx,
  SETTINGS_COLORS as C,
} from '../SettingsUI'
import { CopyIcon, InfoIcon } from '../settingsIcons'
import { HearthService } from '../../../services'
import { copyToClipboard } from '../../../common/utils'
import { useSettingLock } from '../../../common/settingLocks'
import {
  HEARTH_COMPOSE,
  HEARTH_DOCS,
  HEARTH_PORTS,
  HEARTH_RESTART,
  hearthDownloads,
  isIpAddress,
} from '../../../common/hearth'
import flame from '../../../assets/hearth.svg'

// Settings › Hearth: the desktop app. The switch for its rooms and how to get it; with them on,
// also what the server allows there. With ENABLE_HEARTH=false there is no such page.

const SIZES = [
  { value: '720p', label: '720p' },
  { value: '1080p', label: '1080p' },
  { value: '1440p', label: '1440p' },
  { value: '2160p', label: '4K' },
  { value: 'source', label: 'Source' },
]
const RATES = [15, 30, 60].map((n) => ({ value: n, label: `${n} fps` }))
const KEEP_DAYS = [0, 7, 30, 90, 365]
const KEEP_LABELS = { 0: 'Forever', 1: '1 day', 365: '1 year' }

function Hint({ children }) {
  return (
    <Box
      sx={{
        display: 'flex',
        gap: '10px',
        alignItems: 'flex-start',
        px: { xs: '16px', sm: '20px' },
        py: '12px',
        borderTop: `1px solid ${C.rowBorder}`,
        fontSize: 13,
        lineHeight: 1.5,
        color: C.muted,
        '& b': { color: 'rgb(var(--fs-text))' },
        '& a': settingsLinkSx,
        '& svg': { mt: '2px', flexShrink: 0 },
      }}
    >
      <InfoIcon size={16} />
      <Box>{children}</Box>
    </Box>
  )
}

function DownloadRow() {
  return (
    <SettingRow
      icon={<Box component="img" src={flame} alt="" sx={{ width: 38, height: 38, flexShrink: 0 }} />}
      title="Get Hearth"
      description="Open it, type this server’s address, and sign in with your Fireshare account."
      stack
    >
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
        {hearthDownloads().map(({ system, name, url }, n) => (
          <SButton key={system} component="a" href={url} rel="noopener noreferrer" variant={n === 0 ? 'primary' : undefined}>
            Download for {name}
          </SButton>
        ))}
      </Box>
    </SettingRow>
  )
}

function Snippet({ text, label }) {
  const [copied, setCopied] = React.useState(false)
  return (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'flex-start',
        mt: '10px',
        borderRadius: '9px',
        border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.16)',
        bgcolor: 'rgb(var(--fs-void) / 0.35)',
      }}
    >
      <Box component="pre" sx={{ ...monoSx, flex: 1, minWidth: 0, m: 0, p: '10px 12px', overflowX: 'auto', color: C.soft, lineHeight: 1.6 }}>
        {text}
      </Box>
      <IconBtn
        size={30}
        aria-label={copied ? 'Copied' : `Copy ${label}`}
        sx={{ m: '4px' }}
        onClick={() =>
          copyToClipboard(text).then(
            () => {
              setCopied(true)
              setTimeout(() => setCopied(false), 1500)
            },
            () => {},
          )
        }
      >
        <CopyIcon />
      </IconBtn>
    </Box>
  )
}

function PortsTable() {
  return (
    <Box
      component="table"
      sx={{ mt: '10px', borderCollapse: 'collapse', '& td': { p: '4px 16px 4px 0', verticalAlign: 'top' } }}
    >
      <tbody>
        {HEARTH_PORTS.map(({ port, protocol, use }) => (
          <tr key={port}>
            <Box component="td" sx={{ ...monoSx, color: 'rgb(var(--fs-text))', whiteSpace: 'nowrap' }}>
              {port} {protocol}
            </Box>
            <td>{use}</td>
          </tr>
        ))}
      </tbody>
    </Box>
  )
}

/** A whole number, kept in range when the field is left. `none` is what 0 is called. */
function NumberInput({ value, min, max, none, onChange, label, disabled, width = 120 }) {
  const [text, setText] = React.useState(null)
  const shown = none && !value ? '' : String(value)
  const commit = () => {
    if (text === null) return
    setText(null)
    const n = text.trim() === '' && none ? 0 : Math.round(Number(text))
    if (text.trim() === '' && !none) return
    if (Number.isFinite(n)) onChange(Math.min(Math.max(n, min), max))
  }
  return (
    <TextInput
      type="number"
      min={min}
      max={max}
      step={1}
      aria-label={label}
      placeholder={none}
      value={text ?? shown}
      disabled={disabled}
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === 'Enter' && commit()}
      sx={{ width: { xs: '100%', sm: width } }}
    />
  )
}

/** The switch for all of it, and what voice needs besides. There whether it is on or not. */
function HearthSwitch({ hearth, set, needsPorts }) {
  return (
    <SettingsSection title="Rooms, voice and screen sharing">
      <SettingsCard>
        <SwitchRow
          id="hearth-enabled"
          setting="hearth.enabled"
          title="Turn on Hearth"
          description="Gives the app text rooms, voice rooms, screen sharing and private messages. Off, people can still sign in, browse and upload with it, and your rooms and messages are kept."
          checked={hearth.enabled === true}
          onChange={(v) => set('enabled', v)}
        />
        {needsPorts && (
          <SettingRow
            title="Voice rooms need two open ports"
            description={
              <>
                Until both are open, <b>voice rooms and screen sharing won’t work</b>. Text rooms don’t need them. Add
                them to the fireshare service in docker-compose.yml, then run <code>{HEARTH_RESTART}</code>:
                <Snippet text={HEARTH_COMPOSE} label="the docker-compose lines" />
                <Box sx={{ mt: '12px' }}>
                  For people outside your network, also forward them in your router to the computer running Fireshare.
                </Box>
                <PortsTable />
              </>
            }
            sx={{ '& b': { color: 'rgb(var(--fs-text))' }, '& code': { ...monoSx, color: C.soft } }}
          />
        )}
        <Hint>
          <a href={`${HEARTH_DOCS}#ports-to-forward`} target="_blank" rel="noopener noreferrer">
            How to open the ports
          </a>{' '}
          is in the docs, with help for reverse proxies and tunnels. To take Hearth off this server altogether, set{' '}
          <b>ENABLE_HEARTH=false</b>.
        </Hint>
      </SettingsCard>
    </SettingsSection>
  )
}

// How often, and how many times, to ask for a voice server that was only just turned on.
const STARTING_EVERY = 3000
const STARTING_CHECKS = 10

function VoiceStatus({ voiceOn, justOn, onCheck }) {
  const [check, setCheck] = React.useState(null)
  // Checks left before a voice server that isn't there counts as not running.
  const [waits, setWaits] = React.useState(justOn ? STARTING_CHECKS : 0)
  const [checkedAt, setCheckedAt] = React.useState(null)
  const run = React.useCallback(() => {
    setCheck(null)
    // Long enough to see that it ran, as the answer is often there at once and the same.
    const seen = new Promise((resolve) => setTimeout(resolve, 600))
    HearthService.checkVoice()
      .then((r) => r.data)
      .catch(() => ({ running: false, error: 'The check could not run.' }))
      .then(async (result) => {
        await seen
        setCheck(result)
        setCheckedAt(new Date())
        onCheck(result)
      })
  }, [onCheck])
  React.useEffect(run, [run, voiceOn])
  const off = check?.voice === false
  const starting = waits > 0 && Boolean(check) && !off && !check.running
  React.useEffect(() => {
    if (!starting) return undefined
    const timer = setTimeout(() => {
      setWaits((n) => n - 1)
      run()
    }, STARTING_EVERY)
    return () => clearTimeout(timer)
  }, [starting, check, run])
  const direct = !off && check?.routes?.voice === 'direct'
  return (
    <SettingRow
      title="Voice server"
      description={
        <>
          {direct
            ? 'Not needed. Voice and shared screens go directly between people’s PCs (HEARTH_VOICE_ROUTE).'
            : check?.running
              ? 'Running. Hearth’s own check, under Settings › Hearth in the app, also tries the ports.'
              : starting || (waits > 0 && !check)
                ? 'Starting. This takes a few seconds.'
                : check
                  ? check.error
                  : 'Checking…'}
          {check && !starting && checkedAt && ` Checked at ${checkedAt.toLocaleTimeString()}.`}
        </>
      }
    >
      <Box sx={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
        {check && !starting && (
          <Pill tone={off || direct ? 'off' : check.running ? 'on' : 'warn'}>
            {off ? 'Off' : direct ? 'Direct' : check.running ? 'Running' : 'Not running'}
          </Pill>
        )}
        <SButton onClick={run} disabled={!check || starting}>
          {check && !starting ? 'Check' : 'Checking…'}
        </SButton>
      </Box>
    </SettingRow>
  )
}

export default function HearthPane({ on, draft, saved, patch, onOpenUsers }) {
  const ipLocked = Boolean(useSettingLock('hearth.public_ip'))
  // The last check: how voice and shared screens go, and the address the server finds.
  const [check, setCheck] = React.useState(null)
  // Whether it was off when this page opened: then its voice server is still starting.
  const [openedOff] = React.useState(!on)

  const hearth = draft.hearth || {}
  const set = (key, value) => patch('hearth', key, value)
  const voice = hearth.voice !== false
  const sharing = voice && hearth.screen_share !== false
  const personal = hearth.private_messages !== false
  const ip = hearth.public_ip || ''
  const badIp = Boolean(ip.trim()) && !isIpAddress(ip)
  const routes = check?.routes
  const directVoice = routes?.voice === 'direct'
  const keep = Number(hearth.keep_messages_days) || 0
  const mbps = hearth.share_mbps || 8

  const title = {
    title: 'Hearth',
    description:
      'Fireshare’s app for Windows, Mac and Linux: text rooms, voice and screen sharing with the people on your server, next to your library.',
  }
  const mainSwitch = <HearthSwitch hearth={hearth} set={set} needsPorts={voice && !directVoice} />

  if (!on) {
    return (
      <SettingsPage {...title}>
        {mainSwitch}
        <SettingsSection title="Get the app">
          <SettingsCard>
            <DownloadRow />
          </SettingsCard>
        </SettingsSection>
      </SettingsPage>
    )
  }

  return (
    <SettingsPage {...title}>
      {mainSwitch}

      <SettingsSection title="The app">
        <SettingsCard>
          <DownloadRow />
          <SettingRow
            title="Server name"
            description="What Hearth calls this server. Blank, it uses the name your shared links show."
            htmlFor="hearth-server-name"
            stack
            setting="hearth.server_name"
          >
            <TextInput
              id="hearth-server-name"
              maxLength={48}
              placeholder="Same as shared links"
              value={hearth.server_name || ''}
              onChange={(e) => set('server_name', e.target.value)}
              sx={{ width: { xs: '100%', sm: 240 } }}
            />
          </SettingRow>
          <SettingRow
            title="Let someone in"
            description="Give accounts a level in Hearth under Users: Member for rooms, voice and private messages, or Moderator or Manager."
          >
            <SButton onClick={onOpenUsers}>Open Users</SButton>
          </SettingRow>
        </SettingsCard>
      </SettingsSection>

      <SettingsSection title="Features" description="Text rooms are always there while Hearth is on.">
        <SettingsCard>
          <SwitchRow
            id="hearth-voice"
            setting="hearth.voice"
            title="Voice rooms"
            description="Off, voice rooms are hidden and anyone in one leaves. They come back when you turn this on."
            checked={voice}
            onChange={(v) => set('voice', v)}
          />
          <SwitchRow
            id="hearth-share"
            setting="hearth.screen_share"
            nested
            title="Screen sharing"
            description="People in a voice room can share a screen or a window."
            checked={sharing}
            disabled={!voice}
            onChange={(v) => set('screen_share', v)}
          />
          <SwitchRow
            id="hearth-invites"
            setting="hearth.invites"
            title="Invite links"
            description="Whoever has the Invite people permission can make links that create an account. Off, links already sent stop working too."
            checked={hearth.invites !== false}
            onChange={(v) => set('invites', v)}
          />
          <SwitchRow
            id="hearth-private"
            setting="hearth.private_messages"
            title="Private messages"
            description="Two people can write to each other, encrypted on their PCs. This server passes the messages on and can’t read them, and neither can you."
            checked={personal}
            onChange={(v) => set('private_messages', v)}
          />
        </SettingsCard>
      </SettingsSection>

      <SettingsSection
        title="Screen sharing quality"
        description="The most a shared screen can be. People can pick less in Hearth."
      >
        <SettingsCard>
          <SettingRow
            title="Size"
            description="Source is as large as the screen itself."
            stack
            disabled={!sharing}
            setting="hearth.share_size"
          >
            <Segmented
              label="Size"
              fullWidth="xs"
              value={hearth.share_size}
              onChange={(v) => set('share_size', v)}
              options={SIZES.map((o) => ({ ...o, disabled: !sharing }))}
              sx={{ '& button': { px: { xs: '6px', sm: '12px' } } }}
            />
          </SettingRow>
          <SettingRow title="Frame rate" stack disabled={!sharing} setting="hearth.share_fps">
            <Segmented
              label="Frame rate"
              fullWidth="xs"
              value={hearth.share_fps}
              onChange={(v) => set('share_fps', v)}
              options={RATES.map((o) => ({ ...o, disabled: !sharing }))}
            />
          </SettingRow>
          <SettingRow
            title="Bitrate"
            description="In Mbps, from 1 to 50. 8 suits 1080p at 60 fps."
            stack
            disabled={!sharing}
            setting="hearth.share_mbps"
          >
            <NumberInput
              label="Bitrate in Mbps"
              min={1}
              max={50}
              value={mbps}
              disabled={!sharing}
              onChange={(v) => set('share_mbps', v)}
            />
          </SettingRow>
          <Hint>
            {routes?.share === 'direct' ? (
              <>
                Everyone watching takes this much of the <b>upload</b> of the person sharing: at {mbps} Mbps, five people
                watching take <b>{mbps * 5} Mbps</b>. Your server sends nothing.
              </>
            ) : (
              <>
                Everyone watching through your server takes this much of its <b>upload</b>: at {mbps} Mbps, five people
                watching one screen take <b>{mbps * 5} Mbps</b>.
              </>
            )}
          </Hint>
        </SettingsCard>
      </SettingsSection>

      <SettingsSection title="Limits">
        <SettingsCard>
          <SettingRow
            title="People in a voice room"
            description="From 2 to 25. A room can have a lower limit of its own."
            stack
            disabled={!voice}
            setting="hearth.max_people"
          >
            <NumberInput
              label="People in a voice room"
              min={2}
              max={25}
              value={hearth.max_people || 10}
              disabled={!voice}
              onChange={(v) => set('max_people', v)}
            />
          </SettingRow>
          <SettingRow
            title="Screens shared at once"
            description="In every room together."
            stack
            disabled={!sharing}
            setting="hearth.max_shares"
          >
            <NumberInput
              label="Screens shared at once"
              min={0}
              max={100}
              none="No limit"
              value={hearth.max_shares || 0}
              disabled={!sharing}
              onChange={(v) => set('max_shares', v)}
            />
          </SettingRow>
          <SettingRow
            title="Keep messages for"
            description="Older ones are deleted, pinned ones too."
            htmlFor="hearth-keep"
            stack
            setting="hearth.keep_messages_days"
          >
            <SelectInput
              id="hearth-keep"
              value={String(keep)}
              onChange={(e) => set('keep_messages_days', Number(e.target.value))}
              sx={{ width: { xs: '100%', sm: 150 } }}
            >
              {[...new Set([...KEEP_DAYS, keep])]
                .sort((a, b) => (a || Infinity) - (b || Infinity))
                .map((days) => (
                  <option key={days} value={String(days)}>
                    {KEEP_LABELS[days] || `${days} days`}
                  </option>
                ))}
            </SelectInput>
          </SettingRow>
          <SettingRow
            title="Largest file in a private message"
            description="In MB. 0 allows text only."
            stack
            disabled={!personal}
            setting="hearth.private_upload_mb"
          >
            <NumberInput
              label="Largest file in a private message, in MB"
              min={0}
              max={10000}
              value={hearth.private_upload_mb ?? 100}
              disabled={!personal}
              onChange={(v) => set('private_upload_mb', v)}
            />
          </SettingRow>
          <SettingRow
            title="Private messages waiting"
            description="How much of what one person sent may wait on this server to be picked up, in MB, files included."
            stack
            disabled={!personal}
            setting="hearth.private_waiting_mb"
          >
            <NumberInput
              label="Private messages waiting, in MB"
              min={1}
              max={100000}
              value={hearth.private_waiting_mb || 500}
              disabled={!personal}
              onChange={(v) => set('private_waiting_mb', v)}
            />
          </SettingRow>
          <SettingRow
            title="Private files in a day"
            description="How much one person can send in files in 24 hours, in MB. A file counts once for each PC it goes to."
            stack
            disabled={!personal}
            setting="hearth.private_daily_mb"
          >
            <NumberInput
              label="Private files one person can send in a day, in MB"
              min={1}
              max={1000000}
              value={hearth.private_daily_mb || 1000}
              disabled={!personal}
              onChange={(v) => set('private_daily_mb', v)}
            />
          </SettingRow>
          <SettingRow
            title="Keep what isn’t picked up"
            description="Private messages are deleted once they’re delivered. The ones nobody picked up go after this many days, and their sender is told."
            stack
            disabled={!personal}
            setting="hearth.private_keep_days"
          >
            <NumberInput
              label="Days to keep private messages nobody picked up"
              min={1}
              max={90}
              value={hearth.private_keep_days || 14}
              disabled={!personal}
              onChange={(v) => set('private_keep_days', v)}
            />
          </SettingRow>
        </SettingsCard>
      </SettingsSection>

      <SettingsSection title="Connection">
        <SettingsCard>
          <VoiceStatus voiceOn={saved?.hearth?.voice !== false} justOn={openedOff} onCheck={setCheck} />
          {(!voice || directVoice) && (
            <Hint>
              {voice ? 'With voice going directly' : 'Without voice'}, Hearth needs no ports besides the one Fireshare is
              opened on.
            </Hint>
          )}
          {!directVoice && (
            <>
              <SettingRow
                title="Public IP address"
                description={
                  badIp ? (
                    <Box component="span" sx={{ color: C.danger }}>
                      That isn’t an IP address, so it isn’t saved.
                    </Box>
                  ) : (
                    <>
                      {check?.found_ip ? (
                        <>
                          This server finds <b>{check.found_ip}</b> by itself, and uses that when this is blank.{' '}
                        </>
                      ) : check && voice && check.found_ip === null ? (
                        'This server couldn’t find its address by itself just now. '
                      ) : (
                        'Found by itself when blank. '
                      )}
                      Set it if voice doesn’t connect. Restart Fireshare for a change to take effect.
                    </>
                  )
                }
                htmlFor="hearth-ip"
                stack
                disabled={!voice}
                setting="hearth.public_ip"
              >
                <TextInput
                  id="hearth-ip"
                  mono
                  error={badIp && !ipLocked}
                  placeholder="Automatic"
                  value={ip}
                  disabled={!voice}
                  onChange={(e) => set('public_ip', e.target.value.trim())}
                  sx={{ width: { xs: '100%', sm: 240 } }}
                />
              </SettingRow>
              <Hint>
                Voice doesn’t go through Cloudflare Tunnel or a web proxy.{' '}
                <a href={HEARTH_DOCS} target="_blank" rel="noopener noreferrer">
                  Read more in the docs
                </a>
              </Hint>
            </>
          )}
        </SettingsCard>
      </SettingsSection>
    </SettingsPage>
  )
}
