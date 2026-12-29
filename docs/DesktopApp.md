# The Desktop App

Fireshare for Windows opens your server in an app of its own: videos, images, profiles and uploads, and, with rooms turned on, text rooms, voice and screen sharing with the people on your server.

Signing in, browsing and uploading work with any Fireshare server that has this version or later. Rooms are off until you turn them on.

## Inviting people

Administrators, and accounts given the **Invite people** permission, make invite links in the app under **Invite people**. Whoever opens one picks a username and password and is in: there is nothing for you to approve.

- A link works for 7 days and one account unless you choose otherwise, up to 30 days and 25 accounts.
- You pick what the new accounts may do. An invite can't give a permission its maker doesn't have, and never administrator, managing rooms, moderating, inviting, or editing or deleting other people's media.
- Revoke a link in the same place. Administrators can disable the accounts it made at the same time.
- Anyone with the link can use it, so send it only to the people it is for. The code comes after a `#` in the address, which browsers don't send to servers, so it stays out of logs.

`LOGIN_IP_WHITELIST` applies to invites and to signing in from the app.

## Turning rooms on

```yaml
services:
  fireshare:
    ports:
      - "8080:80"
      - "7882:7882/udp"
      - "7881:7881"
    environment:
      - ENABLE_ROOMS=true
```

Forward the same two ports to this machine in your router if people join from outside your network. Then restart the container, open the app as an administrator, and add your rooms with the **+** beside **Rooms** and **Voice**. **Settings → Rooms on this server** checks the connection, best while you're in a voice room.

| Port | For |
| --- | --- |
| `7882` UDP | Voice and shared screens |
| `7881` TCP | The same, for people whose network blocks UDP |
| Fireshare's own port | Everything else, including messages. Voice joins through it, under `/_voice/` |

Accounts need the **Use rooms** permission, and **Share their screen** to share. Existing accounts don't have either until you give it to them.

### Use HTTPS

Put Fireshare behind HTTPS before inviting anyone from outside your network: passwords, messages and the keys to voice travel through that address. The app refuses to sign in over plain HTTP except to an address on your own network, and says so there. Voice and shared screens themselves are always encrypted between each person and your server.

### Behind a reverse proxy

Messages use a WebSocket at `/_rooms/`, and joining voice uses one at `/_voice/`. Most proxies pass WebSockets through already. If rooms say they can't connect, make sure yours forwards the `Upgrade` and `Connection` headers.

Ports `7882` and `7881` aren't HTTP and don't go through a web proxy: they have to reach the container directly.

**Cloudflare Tunnel and similar tunnels only carry web traffic, so voice and screen sharing aren't expected to work through them.** The rest of the app does.

### If voice doesn't connect

The server finds its public address by itself when it starts. Set `ROOMS_PUBLIC_IP` when that goes wrong, for example with several public addresses. If only people on your own network use it, set it to this machine's address there (such as `192.168.1.20`).

People on the same network as the server connect through your router's public address, which some routers don't allow from inside. Running the container with `network_mode: host` lets the app use the local address as well.

## How much upload it takes

Each shared screen goes to your server once and from there to everyone watching: at 8 Mbps with four people watching, the server sends 32 Mbps. Lower **Highest screen share quality** under **Settings → Rooms on this server** if your upload can't keep up. Voice is about 0.05 Mbps for each person speaking, for each person listening.

## Profiles and status

People change their display name, picture and banner in the app, with **Edit profile** on their own profile. They show on the website too.

Clicking your own name at the bottom left sets your status: online, away, or appear offline. Someone who appears offline can still read and write, and is still shown in a voice room they join.

## Files sent to a room

A clip or picture dropped, pasted or uploaded in a room is posted there and marked **chat only**. It's seen in the app, and the website leaves it out of Home, Videos, Images, games, tags, folders, feeds and profiles, whoever is signed in. A link to it still opens, and new-video webhooks wait. Whoever uploads can turn this off for a file with **Keep it out of the website** before sending it, or on for a file sent from the Upload page, where it's off to begin with.

A file the server has already isn't sent again: the one that's there is posted, with the title it has.

Administrators find them on the website under **Desktop Shares** in the sidebar, which is there while rooms are on. **Show in Library**, in a card's menu or for several at once, adds them to Home, Videos and Images. The File Manager marks them **Chat only** and does the same. Uploading the same file to the library does it too, for whoever may edit it.

Deleting one takes it out of the desktop app too, including the chats it was posted in, so the website asks first.

## Moderation

**Moderate live chat** covers rooms too. Moderators can delete messages, take someone out of voice, and time out or ban them, which also applies to live chat and comments. Blocked words apply to rooms. Moderators, and anyone who may manage rooms, can pin up to 50 messages in each room. Anyone in a room can react to messages.

Messages are kept until someone deletes them, or for as many days as **Keep messages for** says. Pinned ones go then too. They are stored on your server and are not end-to-end encrypted: whoever runs the server can read them.

## Signed-in devices

Each PC signs in once and stays signed in until it goes 60 days unused, or a year passes. The app lists an account's devices under **Settings**, where each can be signed out. Changing the password, turning on two-factor authentication, or disabling the account signs out every device at once, and takes them out of voice.

A device can do what its account can do in the app and nothing more: it can't change server settings, manage users or passwords, or make upload tokens, even for an administrator.
