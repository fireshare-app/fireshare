import React from 'react'
import ReactDOM from 'react-dom'
import { motion } from 'framer-motion'
import {
  Box,
  Grid,
  Typography,
  Checkbox,
  Button,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  FormControlLabel,
  Skeleton,
  useTheme,
  useMediaQuery,
} from '@mui/material'
import DeleteIcon from '@mui/icons-material/Delete'
import AddIcon from '@mui/icons-material/Add'
import KeyIcon from '@mui/icons-material/Key'
import SportsEsportsIcon from '@mui/icons-material/SportsEsports'
import { useNavigate } from 'react-router-dom'
import { ConfigService, GameService } from '../services'
import { dialogPaperSx, dialogTitleSx, helperTextSx, checkboxSx } from '../common/modalStyles'
import { recordAssetBust, applyAssetBusts } from '../services/GameService'
import { getGameAssetUrl } from '../common/utils'
import { alsoDeleteVideos } from '../common/trash'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import EmptyState, { NoResults } from '../components/ui/EmptyState'
import EditGameAssetsModal from '../components/modal/EditGameAssetsModal'
import CustomGameModal from '../components/modal/CustomGameModal'
import SnackbarAlert from '../components/alert/SnackbarAlert'
import CardEditButton from '../components/cards/CardEditButton'
import SelectionCheckbox from '../components/cards/SelectionCheckbox'
import SelectionToolbar from '../components/selection/SelectionToolbar'
import useSelection from '../components/selection/useSelection'

const Games = ({ authenticated, searchText, isAdmin, can }) => {
  const [games, setGames] = React.useState([])
  const [loading, setLoading] = React.useState(true)
  const [deleteDialogOpen, setDeleteDialogOpen] = React.useState(false)
  const [deleteAssociatedVideos, setDeleteAssociatedVideos] = React.useState(false)
  const [toolbarTarget, setToolbarTarget] = React.useState(null)
  const [editingGame, setEditingGame] = React.useState(null)
  const [addingGame, setAddingGame] = React.useState(false)
  const [alert, setAlert] = React.useState({ open: false })
  const [loadedHeroes, setLoadedHeroes] = React.useState(new Set())
  // Artwork that didn't load, by URL, so new artwork for the same game is tried again.
  // SteamGridDB has none for some games, whose cards show their name instead.
  const [failedArt, setFailedArt] = React.useState(new Set())
  const artFailed = (url) => setFailedArt((prev) => new Set(prev).add(url))
  // null until known. Only an admin can add the key, so only an admin is asked to.
  const [steamGridConfigured, setSteamGridConfigured] = React.useState(null)
  const navigate = useNavigate()
  const theme = useTheme()
  const isMdDown = useMediaQuery(theme.breakpoints.down('md'))
  const canManageGames = Boolean(isAdmin) || (typeof can === 'function' && can('manage_games'))

  // The games the search leaves, in the order they are shown.
  const filteredGames = React.useMemo(
    () =>
      games
        .filter((game) => (game.name || '').toLowerCase().includes((searchText || '').toLowerCase()))
        .sort((a, b) => (a.name || '').localeCompare(b.name || '', undefined, { sensitivity: 'base' })),
    [games, searchText],
  )

  const selection = useSelection(React.useMemo(() => filteredGames.map((g) => g.steamgriddb_id), [filteredGames]))
  const selectedGames = selection.selected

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
      selection.select(failedIds)
      setAlert({ open: true, type: 'error', message: err.response?.data || 'Error deleting games' })
      return
    }
    selection.stop()
  }

  const handleDeleteCancel = () => {
    setDeleteDialogOpen(false)
    setDeleteAssociatedVideos(false)
  }

  const handleGameClick = (gameId, shiftKey) => {
    if (selection.active) {
      selection.toggle(gameId, shiftKey)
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
                {!selection.active && canManageGames ? (
                  <Button
                    variant="contained"
                    startIcon={<AddIcon />}
                    onClick={() => setAddingGame(true)}
                    sx={{ height: 38, flexShrink: 0, whiteSpace: 'nowrap', px: { xs: 1.5, sm: 2 } }}
                  >
                    {isMdDown ? 'Add' : 'Add game'}
                  </Button>
                ) : null}
                {canManageGames && (games.length > 0 || selection.active) ? (
                  <SelectionToolbar
                    selection={selection}
                    actions={[{ label: 'Delete', Icon: DeleteIcon, danger: true, onClick: handleDeleteClick }]}
                  />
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
          {filteredGames.map((game, index) => {
              const isSelected = selectedGames.has(game.steamgriddb_id)
              const heroUrl = failedArt.has(game.hero_url) ? null : game.hero_url
              const logoUrl = failedArt.has(game.logo_url) ? null : game.logo_url

              return (
                <Grid item xs={12} sm={6} md={4} key={game.id}>
                  <motion.div
                    initial={{ opacity: 0, y: 20 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.3, delay: index * 0.05 }}
                  >
                    <Box
                      onClick={(e) => handleGameClick(game.steamgriddb_id, e.shiftKey)}
                      onMouseDown={(e) => selection.active && e.shiftKey && e.preventDefault()}
                      sx={{
                        position: 'relative',
                        height: 170,
                        borderRadius: 2,
                        overflow: 'hidden',
                        bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.078)',
                        cursor: 'pointer',
                        transition: 'transform 0.2s ease, box-shadow 0.2s ease, border 0.2s ease',
                        border: '2px solid',
                        borderColor: isSelected ? 'rgb(var(--fs-accent-strong))' : 'transparent',
                        '&:hover': {
                          transform: 'scale(1.04)',
                          boxShadow: '0 8px 24px #00000080',
                        },
                      }}
                    >
                      <SelectionCheckbox
                        editMode={selection.active}
                        selected={isSelected}
                        onToggle={
                          canManageGames && ((shiftKey) => selection.toggle(game.steamgriddb_id, shiftKey))
                        }
                      />
                      {canManageGames && !selection.active && (
                        <CardEditButton label="Edit game" onClick={() => setEditingGame(game)} />
                      )}

                      {heroUrl && (
                        <>
                          <Skeleton
                            variant="rectangular"
                            animation="wave"
                            sx={{
                              position: 'absolute',
                              inset: 0,
                              width: '100%',
                              height: '100%',
                              opacity: loadedHeroes.has(game.id) ? 0 : 1,
                              transition: 'opacity 0.3s ease',
                            }}
                          />
                          <Box
                            component="img"
                            src={heroUrl}
                            onLoad={() => setLoadedHeroes((prev) => new Set([...prev, game.id]))}
                            onError={() => artFailed(heroUrl)}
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
                      {logoUrl ? (
                        <Box
                          component="img"
                          src={logoUrl}
                          onError={() => artFailed(logoUrl)}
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
                      ) : (
                        <Box
                          sx={{
                            position: 'absolute',
                            inset: 0,
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            p: 2,
                            zIndex: 1,
                          }}
                        >
                          <Typography
                            sx={{
                              fontWeight: 800,
                              fontSize: 22,
                              lineHeight: 1.2,
                              color: 'rgb(var(--fs-text))',
                              textAlign: 'center',
                              overflowWrap: 'anywhere',
                              textShadow: '0 2px 8px #000000AA',
                            }}
                          >
                            {game.name}
                          </Typography>
                        </Box>
                      )}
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
      <CustomGameModal
        game={editingGame?.custom ? editingGame : null}
        open={addingGame || Boolean(editingGame?.custom)}
        onClose={() => {
          setAddingGame(false)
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
            label={<Typography sx={helperTextSx}>{alsoDeleteVideos(selectedGames.size)}</Typography>}
          />
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2.5, pt: 1 }}>
          <Button
            onClick={handleDeleteCancel}
            sx={{ color: 'rgb(var(--fs-text) / max(0.502, var(--fs-least, 0)))', '&:hover': { color: 'rgb(var(--fs-text))', bgcolor: 'rgb(var(--fs-tint, var(--fs-text)) / 0.059)' } }}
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
