import React from 'react'
import { Link } from 'react-router-dom'
import Box from '@mui/material/Box'
import UserAvatar from '../user/UserAvatar'
import { useHover } from '../../common/movingPicture'
import { LIVE_COLORS as C } from './liveUi'

// The panel under a live room's player and under a saved stream: the streamer's
// avatar, the title, who streamed and when, the game with its artwork, and the
// actions. Laid out like the Watch page's info panel, with the game as a block of
// its own rather than a chip, so its icon can be read at a glance.

/** The streamer's avatar; live, with a red ring and a LIVE tag under it. */
function StreamerAvatar({ streamer, live, play }) {
  const size = 56
  const avatar = <UserAvatar user={streamer} size={size} radius="50%" fontSize={22} play={play} />
  return (
    <Box
      sx={{
        position: 'relative',
        flexShrink: 0,
        width: size + 6,
        height: size + 6,
        display: 'grid',
        placeItems: 'center',
      }}
    >
      <Box
        sx={{
          borderRadius: '50%',
          p: '2px',
          background: live ? C.red : 'transparent',
          lineHeight: 0,
        }}
      >
        <Box sx={{ borderRadius: '50%', p: '1px', bgcolor: C.panel, lineHeight: 0 }}>
          {streamer?.username ? (
            <Box
              component={Link}
              to={`/profile/${streamer.username}`}
              aria-label={`${streamer.name}’s profile`}
              sx={{ lineHeight: 0, display: 'block', textDecoration: 'none' }}
            >
              {avatar}
            </Box>
          ) : (
            avatar
          )}
        </Box>
      </Box>
      {live && (
        <Box
          component="span"
          sx={{
            position: 'absolute',
            bottom: -6,
            left: '50%',
            transform: 'translateX(-50%)',
            px: '6px',
            borderRadius: '4px',
            bgcolor: C.red,
            border: `2px solid ${C.panel}`,
            color: '#fff',
            fontSize: 10.5,
            fontWeight: 800,
            letterSpacing: '0.06em',
            lineHeight: '15px',
          }}
        >
          LIVE
        </Box>
      )}
    </Box>
  )
}

/** The game, with its SteamGridDB icon when it has one, linking to its page when it has one. */
export function GameBlock({ name, game, label }) {
  const [broken, setBroken] = React.useState(false)
  React.useEffect(() => setBroken(false), [game?.icon_url])
  if (!name) return null
  const icon = !broken && game?.icon_url
  // Only a game the Games list shows this viewer has a page to open; one picked
  // just for streaming has no clips there, and its page would be empty.
  const linked = Boolean(game?.id && game?.listed)
  return (
    <Box
      component={linked ? Link : 'div'}
      to={linked ? `/games/${game.id}` : undefined}
      sx={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '12px',
        maxWidth: '100%',
        minWidth: 0,
        p: '6px 16px 6px 6px',
        borderRadius: '12px',
        border: `1px solid ${C.border}`,
        bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.03)',
        color: 'rgb(var(--fs-text))',
        textDecoration: 'none',
        transition: 'background-color 0.15s, border-color 0.15s',
        ...(linked && {
          '&:hover': { bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.07)', borderColor: 'rgb(var(--fs-line) / 0.22)' },
          '&:focus-visible': { outline: `2px solid ${C.link}`, outlineOffset: 2 },
        }),
      }}
    >
      {icon ? (
        <Box
          component="img"
          src={game.icon_url}
          alt=""
          onError={() => setBroken(true)}
          sx={{
            width: 44,
            height: 44,
            borderRadius: '8px',
            objectFit: 'cover',
            flexShrink: 0,
            bgcolor: 'rgb(var(--fs-card))',
          }}
        />
      ) : (
        <Box
          aria-hidden
          sx={{
            width: 44,
            height: 44,
            borderRadius: '8px',
            flexShrink: 0,
            display: 'grid',
            placeItems: 'center',
            bgcolor: C.raised,
            color: C.muted,
            fontSize: 18,
            fontWeight: 800,
          }}
        >
          {name.trim().charAt(0).toUpperCase()}
        </Box>
      )}
      <Box sx={{ minWidth: 0 }}>
        <Box
          sx={{ fontSize: 11.5, fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase', color: C.faint }}
        >
          {label}
        </Box>
        <Box
          sx={{
            fontSize: 16,
            fontWeight: 700,
            lineHeight: 1.3,
            whiteSpace: 'nowrap',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
          }}
        >
          {name}
        </Box>
      </Box>
    </Box>
  )
}

/** Muted facts under the name, separated by dots. */
function Facts({ items }) {
  const shown = items.filter(Boolean)
  return shown.map((item, i) => (
    <React.Fragment key={i}>
      <Box component="span" aria-hidden sx={{ color: 'rgb(var(--fs-text) / max(0.2, var(--fs-least, 0)))', mx: '8px' }}>
        ·
      </Box>
      {item}
    </React.Fragment>
  ))
}

export default function StreamHeader({
  title,
  streamer,
  live,
  facts = [],
  badge,
  game,
  gameName,
  gameLabel,
  actions,
  toolbar,
  children,
}) {
  const [overName, hover] = useHover()
  return (
    <Box sx={{ bgcolor: C.panel, borderTop: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)', px: { xs: 2, md: 3 }, pt: 2.5, pb: 2.5 }}>
      <Box
        sx={{
          display: 'flex',
          alignItems: 'flex-start',
          gap: { xs: 1.5, sm: 2 },
          flexWrap: 'wrap',
        }}
      >
        <Box sx={{ display: 'flex', gap: { xs: 1.5, sm: 2 }, flex: '1 1 420px', minWidth: 0 }}>
          <StreamerAvatar streamer={streamer} live={live} play={overName} />
          <Box sx={{ minWidth: 0, flex: 1, pt: '2px' }}>
            <Box
              component="h1"
              sx={{
                m: 0,
                fontSize: { xs: 18, sm: 21 },
                fontWeight: 900,
                lineHeight: 1.3,
                letterSpacing: '-0.02em',
                overflowWrap: 'anywhere',
              }}
            >
              {title}
            </Box>
            <Box
              sx={{
                mt: '4px',
                display: 'flex',
                alignItems: 'center',
                flexWrap: 'wrap',
                fontSize: 14,
                color: C.meta,
                rowGap: '4px',
              }}
            >
              {badge && <Box sx={{ mr: '10px', display: 'inline-flex' }}>{badge}</Box>}
              {streamer &&
                (streamer.username ? (
                  <Box
                    component={Link}
                    to={`/profile/${streamer.username}`}
                    {...hover}
                    sx={{
                      color: 'rgb(var(--fs-text))',
                      fontWeight: 700,
                      fontSize: 15,
                      textDecoration: 'none',
                      '&:hover': { color: C.link },
                    }}
                  >
                    {streamer.name}
                  </Box>
                ) : (
                  <Box component="span" {...hover} sx={{ color: 'rgb(var(--fs-text))', fontWeight: 700, fontSize: 15 }}>
                    {streamer.name}
                  </Box>
                ))}
              <Facts items={facts} />
            </Box>
          </Box>
        </Box>
        {/* The game sits on the right, level with the title, so the header stays two
            lines tall; on a narrow screen it wraps under the title. */}
        {gameName && (
          <Box sx={{ flexShrink: 0, maxWidth: '100%', alignSelf: 'center' }}>
            <GameBlock name={gameName} game={game} label={gameLabel} />
          </Box>
        )}
        {actions && (
          <Box
            sx={{
              display: 'flex',
              gap: '10px',
              flexWrap: 'wrap',
              alignSelf: 'center',
            }}
          >
            {actions}
          </Box>
        )}
      </Box>
      {(toolbar || children) && (
        <Box
          sx={{
            mt: 2.5,
            pt: 2.5,
            borderTop: `1px solid ${C.rowBorder}`,
            display: 'flex',
            flexDirection: 'column',
            gap: 2,
          }}
        >
          {/* The streamer's own controls: a row of their own, so they never crowd the title. */}
          {toolbar && (
            <Box sx={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center' }}>{toolbar}</Box>
          )}
          {children}
        </Box>
      )}
    </Box>
  )
}
