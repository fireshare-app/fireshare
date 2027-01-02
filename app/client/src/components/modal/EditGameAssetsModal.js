import React from 'react'
import { Box, Button, CircularProgress, Modal, Stack, Typography, IconButton } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import CheckIcon from '@mui/icons-material/Check'
import { GameService } from '../../services'

// ─── Style constants ──────────────────────────────────────────────────────────

const modalSx = {
  position: 'absolute',
  top: '50%',
  left: '50%',
  transform: 'translate(-50%, -50%)',
  width: 700,
  height: 560,
  maxWidth: '95vw',
  maxHeight: '90vh',
  bgcolor: 'rgb(var(--fs-panel))',
  border: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
  borderRadius: '12px',
  boxShadow: '0 16px 48px #00000099',
  display: 'flex',
  flexDirection: 'column',
  overflow: 'hidden',
}

const ALL_TABS = [
  {
    type: 'banner',
    label: 'Banner',
    aspectRatio: '16 / 5',
    gridCols: 'repeat(auto-fill, minmax(240px, 1fr))',
    fit: 'cover',
    pool: 'heroes',
  },
  {
    type: 'hero',
    label: 'Thumbnail',
    aspectRatio: '16 / 5',
    gridCols: 'repeat(auto-fill, minmax(240px, 1fr))',
    fit: 'cover',
    pool: 'heroes',
  },
  {
    type: 'logo',
    label: 'Logo',
    aspectRatio: '3 / 2',
    gridCols: 'repeat(auto-fill, minmax(160px, 1fr))',
    fit: 'contain',
    pool: 'logos',
  },
  {
    type: 'icon',
    label: 'Icon',
    aspectRatio: '1 / 1',
    gridCols: 'repeat(auto-fill, minmax(110px, 1fr))',
    fit: 'cover',
    pool: 'icons',
  },
]

const BANNER_TABS = ALL_TABS.filter((t) => t.type !== 'hero') // Banner, Logo, Icon
const CARD_TABS = ALL_TABS.filter((t) => t.type !== 'banner') // Thumbnail, Logo, Icon

// ─── Tab bar item ─────────────────────────────────────────────────────────────

const TabItem = ({ tab, isActive, onClick }) => (
  <Box
    onClick={onClick}
    sx={{
      px: 2,
      py: 1.5,
      cursor: 'pointer',
      fontSize: 12,
      fontWeight: 600,
      letterSpacing: '0.08em',
      textTransform: 'uppercase',
      color: '#bdbdbdb3',
      borderBottom: '2px solid',
      borderColor: isActive ? 'rgb(var(--fs-accent))' : 'transparent',
      transition: 'color 0.15s ease, border-color 0.15s ease',
      '&:hover': { color: 'rgb(var(--fs-text))' },
      userSelect: 'none',
    }}
  >
    {tab.label}
  </Box>
)

// ─── Main component ───────────────────────────────────────────────────────────

const EditGameAssetsModal = ({ game, open, onClose, onSaved, bannerOnly = false }) => {
  const TABS = bannerOnly ? BANNER_TABS : CARD_TABS
  const [activeTabIndex, setActiveTabIndex] = React.useState(0)
  const [options, setOptions] = React.useState(null)
  const [loadingOptions, setLoadingOptions] = React.useState(false)
  const [pendingSelections, setPendingSelections] = React.useState({})
  const [saving, setSaving] = React.useState(false)

  React.useEffect(() => {
    if (open && game) {
      setActiveTabIndex(0)
      setPendingSelections({})
      setOptions(null)
      setLoadingOptions(true)
      GameService.getGameAssetOptions(game.steamgriddb_id)
        .then((res) => setOptions(res.data))
        .catch((err) => {
          console.error('Failed to fetch asset options:', err)
          setOptions({ heroes: [], logos: [], icons: [] })
        })
        .finally(() => setLoadingOptions(false))
    }
  }, [open, game])

  const handleSave = async () => {
    if (Object.keys(pendingSelections).length === 0) {
      onClose()
      return
    }
    setSaving(true)
    try {
      await Promise.all(
        Object.entries(pendingSelections).map(([assetType, url]) =>
          GameService.updateGameAsset(game.steamgriddb_id, assetType, url),
        ),
      )
      onSaved()
    } catch (err) {
      console.error('Failed to save asset changes:', err)
    } finally {
      setSaving(false)
    }
  }

  const getOptionsForTab = (tabIndex) => {
    if (!options) return []
    return options[TABS[tabIndex].pool] || []
  }

  const activeTab = TABS[activeTabIndex]
  const currentOptions = getOptionsForTab(activeTabIndex)
  const hasPendingChanges = Object.keys(pendingSelections).length > 0

  return (
    <Modal open={open} onClose={onClose}>
      <Box className="fs-window" sx={modalSx}>
        {/* ── Header ── */}
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            px: 3,
            py: 2.5,
            borderBottom: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
            flexShrink: 0,
          }}
        >
          <Typography variant="h6" sx={{ fontWeight: 800, color: 'rgb(var(--fs-text))' }}>
            Edit {game?.name}
          </Typography>
          <IconButton
            onClick={onClose}
            size="small"
            sx={{ color: 'rgb(var(--fs-text) / max(0.4, var(--fs-least, 0)))', '&:hover': { color: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)' } }}
          >
            <CloseIcon fontSize="small" />
          </IconButton>
        </Box>

        {/* ── Tab bar ── */}
        <Box
          sx={{
            display: 'flex',
            borderBottom: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
            px: 1,
            flexShrink: 0,
          }}
        >
          {TABS.map((tab, i) => (
            <TabItem key={tab.type} tab={tab} isActive={activeTabIndex === i} onClick={() => setActiveTabIndex(i)} />
          ))}
        </Box>

        {/* ── Content area ── */}
        <Box sx={{ flex: 1, overflow: 'auto', p: 3 }}>
          {loadingOptions ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: 180 }}>
              <CircularProgress size={32} sx={{ color: 'rgb(var(--fs-accent))' }} />
            </Box>
          ) : currentOptions.length === 0 ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: 180 }}>
              <Typography sx={{ color: 'rgb(var(--fs-text) / max(0.302, var(--fs-least, 0)))', fontSize: 14 }}>No options available from SteamGridDB</Typography>
            </Box>
          ) : (
            <Box
              sx={{
                display: 'grid',
                gridTemplateColumns: activeTab.gridCols,
                gap: 1.5,
              }}
            >
              {currentOptions.map((item) => {
                const isSelected = pendingSelections[activeTab.type] === item.url
                return (
                  <Box
                    key={item.id}
                    onClick={() => setPendingSelections((prev) => ({ ...prev, [activeTab.type]: item.url }))}
                    sx={{
                      position: 'relative',
                      aspectRatio: activeTab.aspectRatio,
                      borderRadius: '8px',
                      overflow: 'hidden',
                      cursor: 'pointer',
                      border: '2px solid',
                      borderColor: isSelected ? 'rgb(var(--fs-accent))' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.102)',
                      bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.051)',
                      transition: 'border-color 0.15s ease, transform 0.15s ease',
                      '&:hover': {
                        borderColor: isSelected ? 'rgb(var(--fs-accent))' : 'rgb(var(--fs-tint, var(--fs-text)) / 0.267)',
                        transform: 'scale(1.03)',
                      },
                    }}
                  >
                    <Box
                      component="img"
                      src={item.thumb || item.url}
                      alt=""
                      sx={{
                        width: '100%',
                        height: '100%',
                        objectFit: activeTab.fit,
                      }}
                    />
                    {isSelected && (
                      <Box
                        sx={{
                          position: 'absolute',
                          top: 6,
                          right: 6,
                          bgcolor: 'rgb(var(--fs-accent))',
                          borderRadius: '50%',
                          width: 22,
                          height: 22,
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                        }}
                      >
                        <CheckIcon sx={{ fontSize: 14, color: 'rgb(var(--fs-text))' }} />
                      </Box>
                    )}
                  </Box>
                )
              })}
            </Box>
          )}
        </Box>

        {/* ── Footer ── */}
        <Box
          sx={{
            px: 3,
            py: 2,
            borderTop: '1px solid rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
            flexShrink: 0,
          }}
        >
          <Stack direction="row" spacing={1.5} justifyContent="flex-end">
            <Button
              variant="outlined"
              onClick={onClose}
              disabled={saving}
              sx={{
                color: 'rgb(var(--fs-text))',
                borderColor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.267)',
                '&:hover': { borderColor: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.071)' },
              }}
            >
              Cancel
            </Button>
            <Button
              variant="contained"
              onClick={handleSave}
              disabled={saving || !hasPendingChanges}
              sx={{ bgcolor: 'rgb(var(--fs-accent))', '&:hover': { bgcolor: 'rgb(var(--fs-button-hover))' } }}
            >
              {saving ? <CircularProgress size={16} sx={{ mr: 1, color: 'rgb(var(--fs-text))' }} /> : null}
              {saving ? 'Saving…' : 'Save'}
            </Button>
          </Stack>
        </Box>
      </Box>
    </Modal>
  )
}

export default EditGameAssetsModal
