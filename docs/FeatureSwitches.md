# Feature switches

Some features cost CPU, disk, or bandwidth that a given deployment may not want to pay
for, and they have no on/off control in Settings because most installs want them. These
environment variables turn such a feature off for the **whole server**, overriding every
Settings page, account, and room. They exist so an operator (for example a managed host
running different plans) can decide per deployment what is available.

Each switch is **on unless** its variable is set to `false`, `0`, `no`, or `off` (any
case). Set it and restart the container.

| Variable | Turns off | Default |
| --- | --- | --- |
| `ENABLE_LIVE_CLIPS` | Clipping live and saved streams. | on |
| `ENABLE_LIVE_POLLS` | Polls in live chat. | on |
| `ENABLE_AUDIO_TRACKS` | Letting viewers pick a video's [audio track](./Sharing.md#audio-tracks). | on |
| `ENABLE_SHARE_LINKS` | [Share links](./Sharing.md) that expire, and "Only links I create". | on |
| `ENABLE_LIVE_VODS` | Keeping streams as VODs. See [Live streaming](./LiveStreaming.md). | on |

## What happens when one is off

Turning a feature off stops new use of it and hides it everywhere in the UI, and the
server refuses the matching requests even if a client asks anyway — the server, not the
page, is the boundary. **What was already made while it was on is kept:**

- **Clips** stay as ordinary videos in the library.
- **Polls** from before stay in a saved stream's chat replay.
- **Audio tracks**: the tracks an owner ticked are remembered, so they come back if the
  feature is turned on again; viewers just can't pick one meanwhile.
- **Share links** keep working until they expire, and a video that is already
  links-only can still be switched back to "Anyone with the link". You just can't make a
  new link or newly restrict a video.
- **VODs** saved before stay until deleted.

## Hearth

`ENABLE_HEARTH=false` turns off [Hearth](./Hearth.md), Fireshare's app for Windows, Mac and Linux, for
the whole server. It works differently from the switches above: unset isn't on, and isn't off
either. Unset, an administrator turns its rooms on or off in the setup wizard or Settings, and
while they are off Hearth can still sign in and browse. `true` and `false` lock that switch. Its parts can be turned off one by one with
`HEARTH_VOICE`, `HEARTH_SCREEN_SHARE` and `HEARTH_INVITES`, which lock the controls in
Settings → Hearth.

## Settings vs. the environment

These are the features with no Settings control. Features that *do* have a Settings
control are locked from the environment instead — set the variable and the control is
shown disabled and can't be changed. See
[Settings set by the environment](./EnvironmentVariables.md#settings-set-by-the-environment).
Those include live lower qualities (`LIVE_QUALITIES`, `LIVE_QUALITY_SIZES`,
`LIVE_QUALITY_MAX` — worth setting to cap the CPU a stream's extra sizes use), comments
(`COMMENTS_ENABLED`, `GUESTS_CAN_COMMENT`, `BLOCKED_WORDS`), the trash
(`TRASH_RETENTION_DAYS`), the audio-track cache size (`AUDIO_TRACK_CACHE_GB`), and what
[Hearth](./Hearth.md#settings-and-limits) allows, such as how large a shared screen may be
(`HEARTH_SHARE_MAX_SIZE`).

> The video editor's tools (trim, speed, text, montage, save-as-new) have no switch of
> their own; editing is gated by the per-account **edit** permission.
