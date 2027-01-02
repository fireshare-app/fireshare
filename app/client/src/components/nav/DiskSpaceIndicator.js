import * as React from 'react'
import { Box, IconButton, Typography } from '@mui/material'
import StorageIcon from '@mui/icons-material/Storage'
import RefreshIcon from '@mui/icons-material/Refresh'
import LightTooltip from '../ui/LightTooltip'
import { StatsService } from '../../services'

const actionIconSx = {
  p: 0.75,
  color: 'rgb(var(--fs-quiet, var(--fs-line) / 0.5))',
  borderRadius: '6px',
  '&:hover': {
    color: 'var(--fs-ink, #EBEBEB)',
    backgroundColor: 'rgb(var(--fs-line) / 0.1)',
  },
}

// The fill colour once a storage limit is set: blue, then amber from 90%, red when full.
const usageColor = (percent) => {
  if (percent == null || percent < 90) return 'rgb(var(--fs-accent-strong))'
  return percent < 100 ? 'var(--fs-warn, #FFA726)' : '#F44336'
}

const DiskSpaceIndicator = ({ open, visible }) => {
  const [usage, setUsage] = React.useState(null)
  const [refreshing, setRefreshing] = React.useState(false)

  const fetchFolderSize = React.useCallback(async (refresh = false) => {
    try {
      const data = await StatsService.getFolderSize(refresh)
      setUsage(data)
    } catch (error) {
      console.error('Error fetching folder size:', error)
    }
  }, [])

  React.useEffect(() => {
    if (visible) fetchFolderSize()
  }, [visible, fetchFolderSize])

  const handleRefresh = async (e) => {
    e.stopPropagation()
    setRefreshing(true)
    await fetchFolderSize(true)
    setRefreshing(false)
  }

  if (!visible) return null

  const loading = usage === null
  const limited = !loading && !!usage.limit_bytes
  const percent = limited ? usage.used_percent : null
  const color = usageColor(percent)
  const label = loading ? '—' : limited ? `${usage.size_pretty} / ${usage.limit_pretty}` : usage.size_pretty
  // The account's own storage limit, when it has one: shown under the library's.
  const account = !loading && usage.account?.limit_bytes ? usage.account : null
  const accountColor = usageColor(account?.used_percent)
  const accountLine = account
    ? `Your uploads: ${account.used_pretty} of ${account.limit_pretty} (${Math.round(account.used_percent)}%)`
    : null
  const diskLine = loading
    ? 'Loading disk usage…'
    : limited
      ? `Disk Usage: ${usage.size_pretty} of ${usage.limit_pretty} (${Math.round(percent)}%)`
      : `Disk Usage: ${usage.size_pretty}`
  // With an S3 bucket the library is on the disk and in the cloud together.
  const split = !loading && usage.cloud_bytes != null
  const lines = [
    split ? diskLine.replace('Disk Usage', 'Storage') : diskLine,
    split && `Disk: ${usage.disk_pretty}`,
    split && `Cloud: ${usage.cloud_pretty}`,
    accountLine,
  ].filter(Boolean)
  const tooltip = lines.map((line) => <div key={line}>{line}</div>)

  // A thin fill along the bottom edge shows how close the library is to its limit.
  const fillBar = limited && (
    <Box
      aria-hidden
      sx={{
        position: 'absolute',
        left: 0,
        bottom: 0,
        height: 2,
        width: `${Math.min(100, percent)}%`,
        bgcolor: color,
      }}
    />
  )

  if (!open) {
    return (
      <LightTooltip arrow title={tooltip} placement="right">
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            width: 42,
            height: 40,
            m: 1,
            border: '1px solid rgb(var(--fs-line) / 0.18)',
            borderRadius: '8px',
            color: 'rgb(var(--fs-quiet, var(--fs-line) / 0.5))',
            cursor: 'default',
            position: 'relative',
            overflow: 'hidden',
            '&:hover': {
              backgroundColor: 'rgb(var(--fs-line) / 0.08)',
              color: 'var(--fs-ink, #EBEBEB)',
            },
          }}
        >
          <StorageIcon
            fontSize="small"
            sx={{
              ...(loading && { opacity: 0.4 }),
              ...(percent >= 90 && { color }),
              ...(account?.used_percent >= 90 && { color: accountColor }),
            }}
          />
          {fillBar}
        </Box>
      </LightTooltip>
    )
  }

  return (
    <>
      {account && (
        <Box
          title={accountLine}
          sx={{
            width: 222,
            mx: 1,
            mt: 1,
            px: 1.25,
            py: 0.75,
            border: '1px solid rgb(var(--fs-line) / 0.18)',
            borderRadius: '8px',
            fontFamily: 'monospace',
            fontSize: 12,
            fontWeight: 600,
            userSelect: 'none',
          }}
        >
          <Box sx={{ display: 'flex', justifyContent: 'space-between', gap: 1, color: 'rgb(var(--fs-quiet, var(--fs-line) / 0.6))' }}>
            <span>Your uploads</span>
            <Box component="span" sx={{ color: accountColor, fontWeight: 700, whiteSpace: 'nowrap' }}>
              {account.used_pretty} / {account.limit_pretty}
            </Box>
          </Box>
          <Box
            role="progressbar"
            aria-label="Your uploads against your storage limit"
            aria-valuenow={Math.min(100, Math.round(account.used_percent))}
            aria-valuemin={0}
            aria-valuemax={100}
            sx={{ mt: 0.75, height: 3, borderRadius: 2, bgcolor: 'rgb(var(--fs-line) / 0.12)', overflow: 'hidden' }}
          >
            <Box sx={{ height: '100%', width: `${Math.min(100, account.used_percent)}%`, bgcolor: accountColor }} />
          </Box>
        </Box>
      )}
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          width: 222,
          height: 40,
          m: 1,
          border: '1px solid rgb(var(--fs-line) / 0.18)',
          borderRadius: '8px',
          overflow: 'hidden',
          position: 'relative',
        }}
      >
        {fillBar}
        {/* Left: icon + label + value */}
        <LightTooltip arrow title={tooltip} placement="top">
          <Box
            sx={{
              display: 'flex',
              alignItems: 'center',
              gap: 0.75,
              flex: 1,
              minWidth: 0,
              px: 1.25,
              height: '100%',
            }}
          >
            <StorageIcon sx={{ fontSize: 16, color: 'rgb(var(--fs-quiet, var(--fs-line) / 0.6))', flexShrink: 0 }} />
            {/* With a limit set, the used / limit text needs the room; the icon says what it is. */}
            {!limited && (
              <Typography
                sx={{
                  fontFamily: 'monospace',
                  fontWeight: 600,
                  fontSize: 12,
                  color: 'rgb(var(--fs-quiet, var(--fs-line) / 0.6))',
                  userSelect: 'none',
                  flexShrink: 0,
                }}
              >
                {split ? 'Storage' : 'Disk'}
              </Typography>
            )}
            <Typography
              sx={{
                fontFamily: 'monospace',
                fontWeight: 700,
                fontSize: 12,
                color: loading ? 'rgb(var(--fs-quiet, var(--fs-line) / 0.3))' : color,
                letterSpacing: limited ? 0 : '0.04em',
                userSelect: 'none',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
            >
              {label}
            </Typography>
          </Box>
        </LightTooltip>

        {/* Divider */}
        <Box sx={{ width: '1px', height: 24, bgcolor: 'rgb(var(--fs-line) / 0.12)', flexShrink: 0 }} />

        {/* Right: refresh */}
        <Box sx={{ display: 'flex', alignItems: 'center', px: 0.5 }}>
          <LightTooltip arrow title="Refresh">
            <IconButton
              aria-label="refresh-disk-usage"
              size="small"
              disabled={refreshing}
              sx={{
                ...actionIconSx,
                ...(refreshing && {
                  animation: 'spin 1s linear infinite',
                  '@keyframes spin': {
                    '0%': { transform: 'rotate(0deg)' },
                    '100%': { transform: 'rotate(360deg)' },
                  },
                }),
              }}
              onClick={handleRefresh}
            >
              <RefreshIcon sx={{ fontSize: 16 }} />
            </IconButton>
          </LightTooltip>
        </Box>
      </Box>
    </>
  )
}

export default DiskSpaceIndicator
