import React from 'react'
import ReactDOM from 'react-dom'
import { motion } from 'framer-motion'
import {
  Box,
  Grid,
  Typography,
  IconButton,
  Checkbox,
  Button,
  ButtonGroup,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  FormControlLabel,
  Skeleton,
  useTheme,
  useMediaQuery,
} from '@mui/material'
import EditIcon from '@mui/icons-material/Edit'
import DeleteIcon from '@mui/icons-material/Delete'
import CheckIcon from '@mui/icons-material/Check'
import ImageIcon from '@mui/icons-material/Image'
import AddIcon from '@mui/icons-material/Add'
import KeyIcon from '@mui/icons-material/Key'
import SportsEsportsIcon from '@mui/icons-material/SportsEsports'
import { useNavigate } from 'react-router-dom'
import { ConfigService, GameService } from '../services'
import { dialogPaperSx, dialogTitleSx, helperTextSx, checkboxSx } from '../common/modalStyles'
import { recordAssetBust, applyAssetBusts } from '../services/GameService'
import { getGameAssetUrl } from '../common/utils'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import EmptyState, { NoResults } from '../components/ui/EmptyState'
import EditGameAssetsModal from '../components/modal/EditGameAssetsModal'
import CustomGameModal from '../components/modal/CustomGameModal'
import AddGameModal from '../components/modal/AddGameModal'
import SnackbarAlert from '../components/alert/SnackbarAlert'

const Games = ({ authenticated, searchText, isAdmin, can }) => {
  const [games, setGames] = React.useState([])
  const [loading, setLoading] = React.useState(true)
  const [editMode, setEditMode] = React.useState(false)
  const [selectedGames, setSelectedGames] = React.useState(new Set())
  const [deleteDialogOpen, setDeleteDialogOpen] = React.useState(false)
  const [deleteAssociatedVideos, setDeleteAssociatedVideos] = React.useState(false)
  const [toolbarTarget, setToolbarTarget] = React.useState(null)
  const [editingGame, setEditingGame] = React.useState(null)
  // Add game opens the SteamGridDB search; the manual form is its fallback.
  const [addingGame, setAddingGame] = React.useState(false)
  const [addingCustomGame, setAddingCustomGame] = React.useState(false)
  const [alert, setAlert] = React.useState({ open: false })
  const [loadedHeroes, setLoadedHeroes] = React.useState(new Set())
  // Art that failed to load ('<game id>-hero' / '<game id>-logo'), so a game whose
  // artwork is missing shows its name instead of an empty card.
  const [failedArt, setFailedArt] = React.useState(new Set())
  const markArtFailed = (key) => setFailedArt((prev) => new Set([...prev, key]))
  // null until known. Only an admin can add the key, so only an admin is asked to.
  const [steamGridConfigured, setSteamGridConfigured] = React.useState(null)
  const navigate = useNavigate()
  const theme = useTheme()
  const isMdDown = useMediaQuery(theme.breakpoints.down('md'))
  const canManageGames = Boolean(isAdmin) || (typeof can === 'function' && can('manage_games'))

  // Filter games based on search text
  const filteredGames = React.useMemo(() => {
    if (!searchText) return games
    return games.filter((game) => (game.name || '').toLowerCase().includes(searchText.toLowerCase()))
  }, [games, searchText])

  React.useEffect(() => {
    GameService.getGames()
      .then((res) => {
        setGames(applyAssetBusts(res.data))
        setLoading(false)
      })
      .catch((err) => {
        console.error('Error fetching games:', err)
        setLoading(false)
      })
  }, [])

  React.useEffect(() => {
    if (!isAdmin) return
    ConfigService.getConfig()
      .then((res) => setSteamGridConfigured(Boolean(res.data?.steamgriddb_configured)))
      // Unknown: fall back to the plain empty state rather than a setup prompt that may be wrong.
      .catch(() => setSteamGridConfigured(true))
  }, [isAdmin])

  React.useEffect(() => {
    setToolbarTarget(document.getElementById('navbar-toolbar-extra'))
  }, [])

  // Hide search bar when in edit mode on md and smaller
  React.useEffect(() => {
    const searchContainer = document.getElementById('navbar-search-container')
    if (searchContainer) {
      searchContainer.style.display = editMode && isMdDown ? 'none' : ''
    }
  }, [editMode, isMdDown])

  const handleEditModeToggle = () => {
    setEditMode(!editMode)
    if (editMode) {
      setSelectedGames(new Set())
    }
  }

  const allSelected = filteredGames.length > 0 && selectedGames.size === filteredGames.length

  const handleSelectAllToggle = () => {
    if (allSelected) {
      setSelectedGames(new Set())
    } else {
      setSelectedGames(new Set(filteredGames.map((g) => g.steamgriddb_id)))
    }
  }

  const handleGameSelect = (gameId) => {
    const newSelected = new Set(selectedGames)
    if (newSelected.has(gameId)) {
      newSelected.delete(gameId)
    } else {
      newSelected.add(gameId)
    }
    setSelectedGames(newSelected)
  }

  const handleDeleteClick = () => {
    setDeleteDialogOpen(true)
  }

  const handleDeleteConfirm = async () => {
    const gameIds = Array.from(selectedGames)
    const results = await Promise.allSettled(
      gameIds.map((gameId) => GameService.deleteGame(gameId, deleteAssociatedVideos)),
    )
    const failedIds = gameIds.filter((_, i) => results[i].status === 'rejected')

    // Refresh games list
    try {
      const res = await GameService.getGames()
      setGames(res.data)
    } catch (err) {
      console.error('Error fetching games:', err)
    }

    setDeleteDialogOpen(false)
    setDeleteAssociatedVideos(false)
    if (failedIds.length) {
      // The server refuses to delete videos the user cannot delete, so keep the
      // games that were refused selected and say why.
      const err = results.find((r) => r.status === 'rejected').reason
      console.error('Error deleting games:', err)
      setSelectedGames(new Set(failedIds))
      setAlert({ open: true, type: 'error', message: err.response?.data || 'Error deleting games' })
      return
    }
    setSelectedGames(new Set())
    setEditMode(false)
  }

  const handleDeleteCancel = () => {
    setDeleteDialogOpen(false)
    setDeleteAssociatedVideos(false)
  }

  const handleGameClick = (gameId) => {
    if (editMode) {
      handleGameSelect(gameId)
    } else {
      navigate(`/games/${gameId}`)
    }
  }

  const handleAssetSaved = () => {
    const editedId = editingGame?.steamgriddb_id
    const bust = Date.now()
    recordAssetBust(editedId)
    window.dispatchEvent(new CustomEvent('gameAssetsUpdated', { detail: { steamgriddbId: editedId, bust } }))
    setEditingGame(null)
    setGames((prev) =>
      prev.map((g) => {
        if (g.steamgriddb_id !== editedId) return g
        return {
          ...g,
          hero_url: getGameAssetUrl(g.steamgriddb_id, 'hero_1', bust),
          banner_url: getGameAssetUrl(g.steamgriddb_id, 'hero_2', bust),
          logo_url: getGameAssetUrl(g.steamgriddb_id, 'logo_1', bust),
          icon_url: getGameAssetUrl(g.steamgriddb_id, 'icon_1', bust),
        }
      }),
    )
  }

  // A custom game comes back from the server with fresh URLs, but the browser
  // may still hold the old image for an edited slot, so bust those the same way
  // a SteamGridDB asset change does.
  const handleCustomGameSaved = (saved) => {
    const bust = Date.now()
    const withBust = {
      ...saved,
      hero_url: getGameAssetUrl(saved.steamgriddb_id, 'hero_1', bust),
      banner_url: getGameAssetUrl(saved.steamgriddb_id, 'hero_2', bust),
      logo_url: getGameAssetUrl(saved.steamgriddb_id, 'logo_1', bust),
      icon_url: getGameAssetUrl(saved.steamgriddb_id, 'icon_1', bust),
    }
    recordAssetBust(saved.steamgriddb_id)
    window.dispatchEvent(
      new CustomEvent('gameAssetsUpdated', { detail: { steamgriddbId: saved.steamgriddb_id, bust } }),
    )
    if (editingGame) {
      setGames((prev) => prev.map((g) => (g.steamgriddb_id === saved.steamgriddb_id ? withBust : g)))
      setAlert({ open: true, type: 'success', message: `Updated ${saved.name}` })
    } else {
      setGames((prev) => [...prev, withBust])
      setAlert({ open: true, type: 'success', message: `Added ${saved.name}` })
    }
    setEditingGame(null)
    setAddingGame(false)
    setAddingCustomGame(false)
  }

  const isInLibrary = (game) => games.some((g) => g.steamgriddb_id === game.steamgriddb_id)

  const handleSteamGridGameAdded = (game, { existed, warning }) => {
    setAddingGame(false)
    if (existed) {
      setAlert({ open: true, type: 'info', message: `${game.name} is already in your games` })
      return
    }
    // Reload so the new card gets the same asset URLs as the rest of the list.
    GameService.getGames()
      .then((res) => setGames(applyAssetBusts(res.data)))
      .catch(() => setGames((prev) => [...prev, game]))
    setAlert({
      open: true,
      type: warning ? 'warning' : 'success',
      message: warning ? `Added ${game.name}. ${warning}` : `Added ${game.name}`,
    })
  }

  const openManualAdd = () => {
    setAddingGame(false)
    setAddingCustomGame(true)
  }

  // With no games, wait for the key check too, so an admin without a key does not
  // see "no categories yet" flip into the setup prompt.
  if (loading || (games.length === 0 && isAdmin && steamGridConfigured === null)) return <LoadingSpinner />

  return (
    <Box>
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>
      <>
        {toolbarTarget
          ? ReactDOM.createPortal(
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'nowrap', minWidth: 0 }}>
                {authenticated ? (
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'nowrap', minWidth: 0 }}>
                    {editMode ? (
                      <ButtonGroup
                        variant="contained"
                        sx={{
                          height: 38,
                          flexShrink: 1,
                          minWidth: 0,
                          '& .MuiButton-root': {
                            whiteSpace: 'nowrap',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            px: { xs: 1, sm: 2 },
                          },
                        }}
                      >
                        <Button color="primary" onClick={handleSelectAllToggle}>
                          {allSelected ? 'Select None' : 'Select All'}
                        </Button>
                        <Button
                          color="error"
                          startIcon={<DeleteIcon />}
                          onClick={handleDeleteClick}
                          disabled={selectedGames.size === 0}
                        >
                          Delete{selectedGames.size > 0 && !isMdDown ? ` (${selectedGames.size})` : null}
                        </Button>
                      </ButtonGroup>
                    ) : null}
                    {!editMode && canManageGames ? (
                      <Button
                        variant="contained"
                        startIcon={<AddIcon />}
                        onClick={() => setAddingGame(true)}
                        sx={{ height: 38, flexShrink: 0, whiteSpace: 'nowrap', px: { xs: 1.5, sm: 2 } }}
                      >
                        {isMdDown ? 'Add' : 'Add game'}
                      </Button>
                    ) : null}
                    {games.length > 0 || editMode ? (
                      <IconButton
                        onClick={handleEditModeToggle}
                        sx={{
                          bgcolor: editMode ? 'primary.main' : '#001E3C',
                          borderRadius: '8px',
                          height: '38px',
                          flexShrink: 0,
                          border: !editMode ? '1px solid #2684FF' : 'none',
                          '&:hover': {
                            bgcolor: editMode ? 'primary.dark' : '#FFFFFF33',
                          },
                        }}
                      >
                        {editMode ? <CheckIcon /> : <EditIcon />}
                      </IconButton>
                    ) : null}
                  </Box>
                ) : null}
              </Box>,
              toolbarTarget,
            )
          : null}
      </>

      {games.length === 0 ? (
        isAdmin && steamGridConfigured === false ? (
          <EmptyState
            icon={SportsEsportsIcon}
            title="Connect SteamGridDB to add games"
            description="Fireshare looks up games and their artwork on SteamGridDB. Add your free API key in Settings, then tag a video or image with a game to create its page."
            primaryAction={{
              label: 'Add API key',
              icon: KeyIcon,
              onClick: () => navigate('/settings?tab=integrations&focus=steamgriddb'),
            }}
          />
        ) : (
          <EmptyState
            icon={SportsEsportsIcon}
            title="No games yet"
            description={
              canManageGames
                ? 'A game shows up here once a video or image is tagged with it. You can also add one yourself.'
                : 'A game shows up here once a video or image is tagged with it.'
            }
            primaryAction={canManageGames && { label: 'Add game', icon: AddIcon, onClick: () => setAddingGame(true) }}
          />
        )
      ) : filteredGames.length === 0 ? (
        <NoResults query={searchText} />
      ) : (
        <Grid container spacing={2}>
          {[...filteredGames]
            .sort((a, b) => (a.name || '').localeCompare(b.name || '', undefined, { sensitivity: 'base' }))
            .map((game, index) => {
              const isSelected = selectedGames.has(game.steamgriddb_id)

              return (
                <Grid item xs={12} sm={6} md={4} key={game.id}>
                  <motion.div
                    initial={{ opacity: 0, y: 20 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.3, delay: index * 0.05 }}
                  >
                    <Box
                      onClick={() => handleGameClick(game.steamgriddb_id)}
                      sx={{
                        position: 'relative',
                        height: 170,
                        borderRadius: 2,
                        overflow: 'hidden',
                        cursor: 'pointer',
                        transition: 'transform 0.2s ease, box-shadow 0.2s ease, border 0.2s ease',
                        border: isSelected ? '3px solid' : '3px solid transparent',
                        borderColor: isSelected ? 'primary.main' : 'transparent',
                        '&:hover': {
                          transform: 'scale(1.04)',
                          boxShadow: '0 8px 24px #00000080',
                        },
                      }}
                    >
                      {/* Checkbox for edit mode */}
                      {editMode ? (
                        <Checkbox
                          checked={isSelected}
                          onChange={(e) => {
                            e.stopPropagation()
                            handleGameSelect(game.steamgriddb_id)
                          }}
                          sx={{
                            position: 'absolute',
                            top: 8,
                            left: 8,
                            zIndex: 2,
                            color: 'white',
                            bgcolor: '#00000080',
                            borderRadius: '4px',
                            '&.Mui-checked': {
                              color: 'primary.main',
                            },
                          }}
                        />
                      ) : null}

                      {/* Edit assets button (edit mode only) */}
                      {editMode ? (
                        <IconButton
                          size="small"
                          onClick={(e) => {
                            e.stopPropagation()
                            setEditingGame(game)
                          }}
                          sx={{
                            position: 'absolute',
                            top: 8,
                            right: 8,
                            zIndex: 2,
                            bgcolor: '#00000099',
                            color: 'white',
                            '&:hover': { bgcolor: '#000000D9' },
                          }}
                        >
                          <ImageIcon fontSize="small" />
                        </IconButton>
                      ) : null}

                      {game.hero_url && (
                        <>
                          <Skeleton
                            variant="rectangular"
                            animation="wave"
                            sx={{
                              position: 'absolute',
                              inset: 0,
                              width: '100%',
                              height: '100%',
                              opacity: loadedHeroes.has(game.id) || failedArt.has(`${game.id}-hero`) ? 0 : 1,
                              transition: 'opacity 0.3s ease',
                            }}
                          />
                          <Box
                            component="img"
                            src={game.hero_url}
                            onLoad={() => setLoadedHeroes((prev) => new Set([...prev, game.id]))}
                            onError={(e) => {
                              e.currentTarget.style.display = 'none'
                              markArtFailed(`${game.id}-hero`)
                            }}
                            sx={{
                              width: '100%',
                              height: '100%',
                              objectFit: 'cover',
                              position: 'absolute',
                              filter: 'brightness(0.7)',
                              opacity: loadedHeroes.has(game.id) ? 1 : 0,
                              transition: 'opacity 0.3s ease',
                            }}
                          />
                        </>
                      )}
                      {game.logo_url && (
                        <Box
                          component="img"
                          src={game.logo_url}
                          onError={(e) => {
                            e.currentTarget.style.display = 'none'
                            markArtFailed(`${game.id}-logo`)
                          }}
                          sx={{
                            position: 'absolute',
                            top: '50%',
                            left: '50%',
                            transform: 'translate(-50%, -50%)',
                            maxWidth: '65%',
                            maxHeight: '65%',
                            objectFit: 'contain',
                            zIndex: 1,
                          }}
                        />
                      )}
                      {!game.logo_url || failedArt.has(`${game.id}-logo`) ? (
                        <Typography
                          sx={{
                            position: 'absolute',
                            inset: 0,
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            textAlign: 'center',
                            px: 3,
                            zIndex: 1,
                            color: 'white',
                            fontWeight: 700,
                            fontSize: 22,
                            textShadow: '0 2px 8px #000000CC',
                          }}
                        >
                          {game.name}
                        </Typography>
                      ) : null}
                    </Box>
                  </motion.div>
                </Grid>
              )
            })}
        </Grid>
      )}

      {/* Edit Game Assets Modal (SteamGridDB games pick from a pool, custom games upload) */}
      <EditGameAssetsModal
        game={editingGame}
        open={Boolean(editingGame) && !editingGame.custom}
        onClose={() => setEditingGame(null)}
        onSaved={handleAssetSaved}
      />
      <AddGameModal
        open={addingGame}
        onClose={() => setAddingGame(false)}
        onAdded={handleSteamGridGameAdded}
        onManual={openManualAdd}
        isInLibrary={isInLibrary}
        steamGridConfigured={steamGridConfigured}
      />
      <CustomGameModal
        game={editingGame?.custom ? editingGame : null}
        open={addingCustomGame || Boolean(editingGame?.custom)}
        onClose={() => {
          setAddingCustomGame(false)
          setEditingGame(null)
        }}
        onSaved={handleCustomGameSaved}
      />

      {/* Delete Confirmation Dialog */}
      <Dialog open={deleteDialogOpen} onClose={handleDeleteCancel} PaperProps={{ sx: dialogPaperSx }}>
        <DialogTitle sx={{ ...dialogTitleSx, px: 3, pt: 2.5, pb: 0 }}>
          Delete {selectedGames.size} Game{selectedGames.size > 1 ? 's' : ''}?
        </DialogTitle>
        <DialogContent sx={{ px: 3, pt: '20px !important', pb: 1 }}>
          <Typography sx={{ ...helperTextSx, mb: 2 }}>
            Are you sure you want to delete the selected game{selectedGames.size > 1 ? 's' : ''}?
          </Typography>
          <FormControlLabel
            control={
              <Checkbox
                checked={deleteAssociatedVideos}
                onChange={(e) => setDeleteAssociatedVideos(e.target.checked)}
                sx={{ ...checkboxSx, '&.Mui-checked': { color: 'error.main' } }}
              />
            }
            label={<Typography sx={helperTextSx}>Also delete associated videos</Typography>}
          />
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2.5, pt: 1 }}>
          <Button
            onClick={handleDeleteCancel}
            sx={{ color: '#FFFFFF80', '&:hover': { color: 'white', bgcolor: '#FFFFFF0F' } }}
          >
            Cancel
          </Button>
          <Button onClick={handleDeleteConfirm} variant="contained" color="error" sx={{ fontWeight: 600, px: 3 }}>
            Delete
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}

export default Games
