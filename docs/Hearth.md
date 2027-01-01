# Hearth

Hearth is Fireshare's app for Windows, Mac and Linux. It opens your server in an app of its own: videos, images, profiles and uploads, and, with Hearth turned on for the server, text rooms, voice and screen sharing with the people on it.

Download Hearth for [Windows](https://github.com/fireshare-app/hearth/releases/latest/download/Hearth-Windows-x64.exe), [Mac](https://github.com/fireshare-app/hearth/releases/latest/download/Hearth-macOS.dmg) or [Linux](https://github.com/fireshare-app/hearth/releases/latest/download/Hearth-Linux-x64.tar.gz), type your server's address, and sign in with your Fireshare account. The Mac and Linux versions are early builds, and [can't do everything yet](https://github.com/fireshare-app/hearth#2-install-the-app).

The server decides what Hearth may do there: whether it has rooms at all, which features it has, and how large and how heavy a shared screen may be. Set those in **Settings → Hearth** on the website, or with [environment variables](#settings-and-limits).

## On, unset or off

You don't need a variable to use Hearth: an administrator turns it on with the switch in **Settings → Hearth**, or in the setup wizard. `ENABLE_HEARTH` decides it for the whole server instead, and locks the switch:

| `ENABLE_HEARTH` | What it means |
| --- | --- |
| `true` | On. Hearth has text rooms, voice and screen sharing, and **Settings → Hearth** has its settings. |
| *(unset)* | The switch in **Settings → Hearth** decides, and it starts off. While it's off, signing in, browsing and uploading work in Hearth, but there are no rooms. Turning it off later disconnects everyone, and keeps the rooms and messages. |
| `false` | Off. Hearth can't sign in to this server, invite links stop working, and the setup wizard and Settings don't mention it. Rooms, messages and signed-in devices are kept for when it's turned on again. |

`1`, `yes` and `on` work as `true`, and `0`, `no` and `off` as `false`. Fireshare refuses to start with anything else.

## Turning it on

1. Turn on **Settings → Hearth → Turn on Hearth**, or the same switch in the setup wizard. Text rooms work within a few seconds, without a restart.
2. Add the two ports to `docker-compose.yml`. **Until they're open, voice rooms and screen sharing won't work:**

   ```yaml
   services:
     fireshare:
       ports:
         - "8080:80"
         - "7882:7882/udp"
         - "7881:7881"
   ```

3. [Forward the same two ports](#ports-to-forward) in your router, if people join from outside your network.
4. Restart with `docker compose up -d`.
5. Open Hearth as an administrator, and add your rooms with the **+** beside **Rooms** and **Voice**.

**Server settings → Limits** in the app, for administrators and whoever may change the limits, checks the connection, best while you're in a voice room. **Settings → Hearth** on the website shows whether the voice server is running, and the public address the server finds.

Accounts need [permissions for Hearth](./Users.md#hearth). In **Settings → Users**, pick **Member** under Hearth for someone who reads, writes, talks, shares their screen and sends private messages. Existing accounts have none of these until you give them.

### Ports to forward

| Port | For |
| --- | --- |
| `7882` UDP | Voice, and shared screens for those who can't get them [directly](#directly-or-through-the-server) |
| `7881` TCP | The same, for people whose network blocks UDP |
| Fireshare's own port | Everything else, including messages. Voice joins through it, under `/_voice/` |

Each has to be open twice: published on the container, under `ports:`, and forwarded in your router to the computer running Fireshare. Text rooms need neither `7882` nor `7881`, so a server with `HEARTH_VOICE=false` can leave both closed. So can one with `HEARTH_VOICE_ROUTE=direct`.

### Use HTTPS

Put Fireshare behind HTTPS before inviting anyone from outside your network: passwords, messages and the keys to voice travel through that address. The app refuses to sign in over plain HTTP except to an address on your own network, and says so there. Voice and shared screens themselves are always encrypted, between each person and your server or between two people's PCs.

### Behind a reverse proxy

Messages use a WebSocket at `/_hearth/`, and joining voice uses one at `/_voice/`. Most proxies pass WebSockets through already. If rooms say they can't connect, make sure yours forwards the `Upgrade` and `Connection` headers.

Ports `7882` and `7881` aren't HTTP and don't go through a web proxy: they have to reach the container directly. Where that isn't possible, but your proxy can pass on plain TCP, voice can go [through the proxy](#voice-through-a-tls-proxy) instead.

**Cloudflare Tunnel and similar tunnels only carry web traffic, so voice and screen sharing aren't expected to work through them.** The rest of the app does. With `HEARTH_VOICE_ROUTE=direct` neither goes through your server, and a tunnel is enough.

### Voice through a TLS proxy

For a server that is reached on port 443 only. `HEARTH_TURN_DOMAIN` turns on the relay (TURN) built into LiveKit, the voice server: Hearth then connects to port 443 of that name over TLS, and voice goes through that one connection.

```yaml
environment:
  - ENABLE_HEARTH=true
  - HEARTH_TURN_DOMAIN=turn.example.com
```

It takes:

- **A host name of its own**, such as `turn.example.com`, that leads to your proxy. It can't be the one Fireshare is opened at: both are on port 443, and the name is how the proxy tells them apart.
- **A certificate for that name** which people's PCs trust, on the proxy.
- **A proxy that ends TLS for that name and passes on what is inside as plain TCP** to port `5349` of the container. It isn't HTTP, so an ordinary web proxy rule doesn't work. Traefik (a TCP router), HAProxy (`mode tcp`) and nginx (its `stream` module) can do it. Don't turn on the PROXY protocol towards `5349`.

**The public port has to be 443.** LiveKit always sends the apps there, and it can't be changed. Port `5349` is only for the proxy: what arrives there isn't encrypted by TLS, so don't publish it to the internet.

With Traefik, in its dynamic configuration, beside the router Fireshare has already:

```yaml
tcp:
  routers:
    hearth-voice:
      rule: "HostSNI(`turn.example.com`)"
      entryPoints: [websecure]
      service: hearth-voice
      tls:
        certResolver: letsencrypt
  services:
    hearth-voice:
      loadBalancer:
        servers:
          - address: "fireshare:5349"
```

Connections last as long as someone is in voice, so give the proxy no short limit on idle or long ones.

The relay takes only people the server has let into a voice room, and passes their traffic to the voice server and nowhere else. Voice stays encrypted between each person and your server. Ports `7882` and `7881` still work for whoever can reach them, and `7882` is the better way: over TCP, voice can stutter on a connection that loses packets.

**This is for voice.** Hearth sends a shared screen to the server over UDP `7882` only, so where that port is closed, set `HEARTH_SHARE_ROUTE=direct` to have screens go straight between people's PCs. With `HEARTH_VOICE_ROUTE=direct` there is no voice server, and `HEARTH_TURN_DOMAIN` does nothing.

### If voice doesn't connect

The server finds its public address by itself when it starts. Set **Settings → Hearth → Public IP address**, or `HEARTH_PUBLIC_IP`, when that goes wrong, for example with several public addresses. If only people on your own network use it, set it to this machine's address there (such as `192.168.1.20`).

People on the same network as the server connect through your router's public address, which some routers don't allow from inside. Running the container with `network_mode: host` lets Hearth use the local address as well.

## Only Hearth, without the website

If people are to use your server through Hearth, close the website to everyone but administrators: pick **Hearth only** in the setup wizard, or **Administrators only** and **A page about Hearth** under **Settings → Access**. On the container that is `WEBSITE_ACCESS=admins` and `WEBSITE_FRONT_PAGE=hearth`.

Links you share still open for anyone, and Quick Share stays on if it is. People can still sign in on the website to change their password and two-factor sign-in, which Hearth can't. [What else changes](./Security.md#administrators-only).

### The page about Hearth

It is what people see at your server's address: the server's name and picture, where to get Hearth, and the address to type into it. It has a sign-in link, a link to get an account if you [let people do that](./Security.md#new-accounts), and a link to Quick Share if that is on.

**Settings → Access → Invite link on the page** (`HEARTH_PAGE_INVITE`) puts a [permanent invite link](#inviting-people) on it. Anyone who opens your server's address can then make an account, and you don't approve them. The page stops showing the link when it is turned off or deleted, when its maker loses the permission for it, or when invite links are turned off.

## Directly, or through the server

A shared screen can go straight from the PC that shares it to those who watch, and voice straight between everyone in a room. The server then only introduces the apps to each other, with a few kilobytes for each connection. Two variables decide it, read when Fireshare starts:

| Variable | For | Default |
| --- | --- | --- |
| `HEARTH_SHARE_ROUTE` | Shared screens | `prefer-direct` |
| `HEARTH_VOICE_ROUTE` | Voice | `server` |

| Value | What it means |
| --- | --- |
| `server` | Everything goes through the server. |
| `prefer-direct` | Directly wherever two PCs can connect, and through the server for the rest. |
| `direct` | Only directly. Nothing goes through the server, and people whose PCs can't connect don't see or hear each other. Hearth says who that is. |

**What it saves.** Through the server, each person watching takes a shared screen's full bitrate, 8 Mbps by default, from the server's upload. Directly, the server sends nothing.

**What it asks of the person sharing.** Their own upload carries one copy for each person watching. With `prefer-direct`, 4 people get it directly and anyone beyond that gets it through the server. With `direct` there is no such limit, so set `HEARTH_SHARE_MAX_MBPS` with home connections in mind. Hearth lowers the bitrate when most of those watching lose much of it.

**IP addresses.** People who are connected directly can see each other's IP address. Hearth says so in the room and before sharing. Choose `server` where the people in a room shouldn't know that of each other.

**Who can't connect.** Most home networks allow it. Some mobile, company and shared networks don't, and there is no fallback for them with `direct`.

**`HEARTH_VOICE_ROUTE=direct`** turns LiveKit, the voice server inside Fireshare, off altogether. No voice ports are needed, which makes it the choice for hosts that only pass web traffic. Shared screens then go directly too, and Fireshare refuses to start with `HEARTH_SHARE_ROUTE` set to anything else. With `prefer-direct`, voice still goes to the server once from each person, and comes back only to those who aren't connected directly.

Everyone needs a version of Hearth that can connect directly. An older one goes through the server, and with `direct` it is told to update.

```yaml
environment:
  - ENABLE_HEARTH=true
  - HEARTH_VOICE_ROUTE=direct   # and with it, shared screens
```

## Updating Fireshare and Hearth

They don't have to be updated together. Hearth asks each server what it can do every time it connects, and leaves out what an older one doesn't have. **Settings → This server** in Hearth tells administrators when updating Fireshare would add something.

Only when a version of one can't work with the other at all does Hearth say so, in place of that server, and who has to update: the person with the app, or whoever runs the server. Your other servers go on working. It looks again every minute, so an updated server comes back by itself.

## Settings and limits

An administrator changes these in **Settings → Hearth** on the website. Anyone with the **Change Hearth's limits** permission can also change the limits in the app, under **Server settings → Limits**. A setting whose variable is set is locked in both places, and says so.

**Features**

| Variable | Setting | Values | Default |
| --- | --- | --- | --- |
| `ENABLE_HEARTH` | **Turn on Hearth**: rooms, voice, screen sharing and private messages. As a variable, `false` also [keeps the app out](#on-unset-or-off). | true / false | `false` |
| `HEARTH_VOICE` | **Voice rooms.** Off, voice rooms are hidden, anyone in one leaves, and there is no screen sharing. They come back when it's turned on again. | true / false | `true` |
| `HEARTH_SCREEN_SHARE` | **Screen sharing** | true / false | `true` |
| `HEARTH_INVITES` | **Invite links.** Off, none can be made, and the ones already sent don't work until it's on again. | true / false | `true` |
| `HEARTH_PRIVATE_MESSAGES` | **[Private messages](#private-messages)** | true / false | `true` |

**Limits**

| Variable | Setting | Values | Default |
| --- | --- | --- | --- |
| `HEARTH_SHARE_MAX_SIZE` | **Size**: the largest picture a shared screen may have. `source` is as large as the screen itself. | `720p`, `1080p`, `1440p`, `2160p` (or `4k`), `source` | `1080p` |
| `HEARTH_SHARE_MAX_FPS` | **Frame rate**: the most frames a second | `15`, `30`, `60` | `60` |
| `HEARTH_SHARE_MAX_MBPS` | **Bitrate**: the most a shared screen sends, in Mbps | `1` to `50` | `8` |
| `HEARTH_MAX_SHARES` | **Screens shared at once**, in every room together | `0` to `100`, `0` for no limit | `0` |
| `HEARTH_MAX_PEOPLE` | **People in a voice room.** A room can have a lower limit of its own. | `2` to `25` | `10` |
| `HEARTH_KEEP_MESSAGES_DAYS` | **Keep messages for** this many days. Older ones are deleted for good. | `0` to `3650`, `0` keeps them | `0` |
| `HEARTH_MAX_PRIVATE_UPLOAD_MB` | **Largest file in a private message**, in MB | `0` to `10000`, `0` for text only | `100` |
| `HEARTH_MAX_PRIVATE_WAITING_MB` | **Waiting for each person**: how many MB of private messages and files one person sent may wait on the server | `1` to `100000` | `500` |
| `HEARTH_MAX_PRIVATE_DAILY_MB` | **Private files in a day**: how many MB one person can send in files in 24 hours. A file counts once for each PC it goes to. | `1` to `1000000` | `1000` |
| `HEARTH_PRIVATE_KEEP_DAYS` | **Keep what isn't picked up** for this many days. Private messages nobody picked up are deleted then, and their sender is told. | `1` to `90` | `14` |

**Server**

| Variable | Setting | Values | Default |
| --- | --- | --- | --- |
| `HEARTH_SERVER_NAME` | **Server name**: what Hearth calls this server | text, up to 48 characters | `SHARE_SITE_NAME` |
| `HEARTH_PUBLIC_IP` | **Public IP address** voice reaches this server on. Read when Fireshare starts. | an IP address | *(found)* |
| `HEARTH_STUN_SERVERS` | *(no control)* The STUN servers that find public addresses | comma-separated | `stun.cloudflare.com:3478` |
| `HEARTH_TURN_DOMAIN` | *(no control)* The host name for [voice through a TLS proxy](#voice-through-a-tls-proxy) on port 443 | a host name | *(off)* |
| `HEARTH_SHARE_ROUTE` | *(no control)* How [shared screens](#directly-or-through-the-server) go | `server`, `prefer-direct`, `direct` | `prefer-direct` |
| `HEARTH_VOICE_ROUTE` | *(no control)* How [voice](#directly-or-through-the-server) goes | `server`, `prefer-direct`, `direct` | `server` |

For example, a server on a slow connection that has voice but keeps shared screens small:

```yaml
environment:
  - ENABLE_HEARTH=true
  - HEARTH_SHARE_MAX_SIZE=720p
  - HEARTH_SHARE_MAX_FPS=30
  - HEARTH_SHARE_MAX_MBPS=3
  - HEARTH_MAX_SHARES=2
```

People pick a size and frame rate when they start sharing, from the ones the server allows. A new limit applies to the next share, not one that is already going.

**Size, frame rate and bitrate are kept to by Hearth itself**, on the PC that shares: the server tells it the limits, but doesn't measure what arrives. Someone with a changed copy of the app could send more. The server does enforce everything else here: who may share, how many screens and people there are, and which features are on. A lower limit on screens or people doesn't end what is already going.

### How much upload it takes

Each shared screen goes to your server once and from there to everyone watching: at 8 Mbps with four people watching, the server sends 32 Mbps. Lower the bitrate if your upload can't keep up. Voice is about 0.05 Mbps for each person speaking, for each person listening.

How much a screen sends at most, before the bitrate limit:

| Size | 30 fps or less | 60 fps |
| --- | --- | --- |
| 720p | 3 Mbps | 4.5 Mbps |
| 1080p | 6 Mbps | 9 Mbps |
| 1440p | 10 Mbps | 15 Mbps |
| 4K | 16 Mbps | 24 Mbps |

The built-in limit of 8 Mbps is low for 1440p and 4K, so raise the bitrate along with the size. `source` goes by the size of what is shared, and is never wider than 4096 pixels.

## Private messages

Two people on the server can write to each other and send files privately. The message is encrypted on the PC it is written on, once for each PC it goes to, and only those can open it. **Your server passes it on and can't read it**, and neither can you.

A message waits on the server until the PC it is for picks it up, and what is in it is deleted then. What nobody picks up is deleted after `HEARTH_PRIVATE_KEEP_DAYS`. The conversation itself is only on people's own PCs, encrypted there as well: it isn't in your backups, and a new PC starts without the older messages.

**Files.** A file is encrypted on the sender's PC before it is uploaded, and its name, type and key are inside the encrypted message. Your server stores one encrypted file, whoever it is for, in `private_files` in the processed folder. It is deleted once every PC it is for has downloaded it: those of the person it was sent to, and the sender's other ones. It is also deleted when it wasn't picked up in time, when its sender is banned, and when an upload is given up on for a day.

Hearth downloads files by itself and keeps them encrypted on the PC. Nothing opens by itself, and your server can't scan them for viruses, as it can't read them.

These limits are counted by the server, not by the app:

- **The largest file**: `HEARTH_MAX_PRIVATE_UPLOAD_MB`. `MAX_UPLOAD_SIZE_GB` holds as well.
- **What waits**: `HEARTH_MAX_PRIVATE_WAITING_MB`, from the start of an upload. A PC that is hardly ever on keeps its files waiting.
- **What someone sends in a day**: `HEARTH_MAX_PRIVATE_DAILY_MB`. A 100 MB file to someone with two PCs counts as 200 MB, because each one downloads it. Parts that are sent again after a lost connection count again.
- **The server's storage**: files that wait count towards `STORAGE_LIMIT_GB`, and none are taken when the disk is almost full.

Both people need a version of Hearth that has files. An older one shows a message that says to update.

**What you can see.** Who writes to whom, when, about how much, and which PCs have picked it up. Files are padded, so their size isn't exact either. That is in the database, not on a page.

**What still works.** Someone who is timed out or banned can't send any messages or files, and a ban deletes what they sent that is still waiting. Anyone can block someone else, who isn't told. The blocked words can't apply, since nothing on the server can read the words.

**New PCs.** Each PC has keys of its own. Someone who signs in on a second one approves it from the first, and the people they write to go on without noticing. A PC that turns up without that gets nothing until whoever writes has checked it is really theirs, because it could also be somebody who got into the account. Two people can compare a code in Hearth to be sure that nobody is in between, and that includes the server.

Messages are encrypted with [vodozemac](https://github.com/matrix-org/vodozemac), the Matrix project's implementation of Olm. Files are encrypted with XChaCha20-Poly1305 in the STREAM construction, from [RustCrypto](https://github.com/RustCrypto).

## Inviting people

Administrators, and accounts given the **Invite people** permission, make invite links in Hearth under **Invite people**. Permanent links take **Make permanent links** too, and stop working when their maker loses it. Whoever opens one picks a username of 5 to 20 characters and a password, and is in: there is nothing for you to approve.

- A temporary link works for 7 days and one account unless you choose otherwise, up to 30 days and 25 accounts.
- A permanent link ends with a text you choose, such as `https://clips.example.com/join#our-crew`. It works for any number of people until you turn it off, and you can turn it on again. Anyone who guesses the text can join, so pick one that isn't obvious, or turn the link off while you don't need it.
- New accounts are a **Member** in Hearth and an **Uploader** in the library: they use rooms and voice, share their screen, send private messages, upload, and edit and delete their own uploads. They don't see private media. You can pick something else for a link, and an administrator can change an account later. An invite can't give a permission its maker doesn't have, and never administrator, managing rooms, Hearth's limits, moderating, inviting, or editing or deleting other people's media.
- Revoke a link in the same place. Administrators can disable the accounts it made at the same time.
- At most 5 accounts an hour can be made from one network, with any kind of link.

**Without an invite.** You can also let people create an account themselves, right away or after you approve it, under [**Settings → Access → New accounts**](./Security.md#new-accounts). Hearth then offers **New account** to anyone who types your server's address. Someone you have to approve sees that they're waiting, and is signed in by itself once you do. This needs a version of Hearth newer than 0.0.6-beta. Older ones can only sign in.
- Anyone with the link can use it, so send it only to the people it is for. The code comes after a `#` in the address, which browsers don't send to servers, so it stays out of logs.

`LOGIN_IP_WHITELIST` applies to invites and to signing in from the app.

## Profiles and status

People change their display name, picture and banner in the app, with **Edit profile** on their own profile. They show on the website too.

A profile picture can be an animated GIF, PNG or WebP of up to 5 MB. It moves on that person's profile, and elsewhere in the app while the mouse is on their message or their name. One with very many or very large frames is kept as a still picture.

Clicking your own name at the bottom left sets your status: online, away, or appear offline. Someone who appears offline can still read and write, and is still shown in a voice room they join. The app also shows someone as away by itself once they haven't touched their PC for 10 minutes, or as long as they choose in the app's settings, and as online again when they're back. With the app open on several PCs, that takes all of them.

## Files sent to a room

A clip or picture dropped, pasted or uploaded in a room is posted there and added to the library, public unless whoever uploads it picks **Private**. With **Keep it out of the website** ticked before sending, it's marked **chat only** instead: it's seen in the app by whoever may use rooms, and the website leaves it out of Home, Videos, Images, games, tags, folders, feeds and profiles, whoever is signed in. A link to it still opens, and new-video webhooks wait.

A file the server has already isn't sent again: the one that's there is posted, with the title it has.

Administrators find the chat-only ones on the website under **Hearth Shares** in the sidebar, which is there while rooms are on. **Show in Library**, in a card's menu or for several at once, adds them to Home, Videos and Images. The File Manager marks them **Chat only** and does the same. Uploading the same file to the library does it too, for whoever may edit it.

Deleting one takes it out of Hearth too, including the chats it was posted in, so the website asks first.

## Game capture

The app can record games and the screen. Recordings stay on the PC until they're uploaded, and each person picks one of their servers as the home server for it. That one gives the app the names and covers of games, for which it needs a **SteamGridDB** key under **Settings**, and gets their clips. It also keeps each account's own capture settings (quality, rules for games, uploads), so another PC starts with the same. Folders, devices and hotkeys stay on the PC.

What people upload to a room in Hearth is public, unless they pick **Private** for it. What was on the server before keeps the privacy it has. Clips recorded with Hearth are public or private as the person chose, and other uploads follow the server's own setting for new videos and images unless they pick one. Making uploads public takes the permission to edit one's own uploads. Without it, they follow the server's setting.

## Moderation

Accounts with the **Moderate rooms** permission can delete messages, take someone out of voice, and time out or ban them, which also applies to live chat and comments. **Moderate live chat** is a separate permission and doesn't cover rooms. Blocked words apply to rooms. Moderators, and anyone who may manage rooms, can pin up to 50 messages in each room. Anyone in a room can react to messages, and mention someone with @ and their username, which notifies them.

Messages are kept until someone deletes them, or for as many days as **Keep messages for** says. Pinned ones go then too. They are stored on your server and are not end-to-end encrypted: whoever runs the server can read them.

## Signed-in devices

Each PC signs in once and stays signed in until it goes 60 days unused, or a year passes. The app lists an account's devices under **Settings**, where each can be signed out. Changing the password, turning on two-factor authentication, or disabling the account signs out every device at once, and takes them out of voice.

A device can do what its account can do in the app and nothing more: it can't change server settings, manage users or passwords, or make upload tokens, even for an administrator.
