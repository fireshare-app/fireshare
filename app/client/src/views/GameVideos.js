import React from 'react'
import ReactDOM from 'react-dom'
import { Box, useTheme, useMediaQuery } from '@mui/material'
import { useParams } from 'react-router-dom'
import Select from 'react-select'
import sortOptionLabel from '../components/ui/SortLabel'
import SportsEsportsIcon from '@mui/icons-material/SportsEsports'
import { GameService } from '../services'
import { recordAssetBust, applyAssetBusts } from '../services/GameService'
import { useRestoredTick } from '../common/trash'
import { getGameAssetUrl } from '../common/utils'
import MediaGrid, { listMedia } from '../components/cards/MediaGrid'
import MediaSelectionToolbar from '../components/selection/MediaSelectionToolbar'
import { useMediaSelection } from '../components/selection/useSelection'
import GameVideosHeader from '../components/game/GameVideosHeader'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import EmptyState, { NoResults } from '../components/ui/EmptyState'
import EditGameAssetsModal from '../components/modal/EditGameAssetsModal'
import CustomGameModal from '../components/modal/CustomGameModal'
import SnackbarAlert from '../components/alert/SnackbarAlert'
import { SORT_OPTIONS, SORT_SELECT_WIDTH } from '../common/constants'
import { folderSelectTheme } from '../common/reactSelectThemes'

const GameVideos = ({ cardSize, authenticated, can, searchText }) => {
  const { gameId } = useParams()
  const theme = useTheme()
  const isMdDown = useMediaQuery(theme.breakpoints.down('md'))

  const [videos, setVideos] = React.useState([])
  const [images, setImages] = React.useState([])
  const [game, setGame] = React.useState(null)
  const [loading, setLoading] = React.useState(true)
  const [sortOrder, setSortOrder] = React.useState(SORT_OPTIONS?.[0] || { value: 'newest', label: 'Newest' })
  const [toolbarTarget, setToolbarTarget] = React.useState(null)
  const [alert, setAlert] = React.useState({ open: false })

  const [mediaTick, setMediaTick] = React.useState(0)
  const restoredTick = useRestoredTick()

  // Cover art editing
  const [editingAssets, setEditingAssets] = React.useState(false)

  const media = React.useMemo(
    () => listMedia(videos, images, sortOrder, searchText),
    [videos, images, sortOrder, searchText],
  )
  const selection = useMediaSelection(media)

  React.useEffect(() => {
    Promise.all([GameService.getGames(), GameService.getGameVideos(gameId), GameService.getGameImages(gameId)])
      .then(([gamesRes, videosRes, imagesRes]) => {
        const foundGame = applyAssetBusts(gamesRes.data).find((g) => g.steamgriddb_id === parseInt(gameId))
        setGame(foundGame)
        setVideos(videosRes.data || [])
        setImages(imagesRes.data || [])
        setLoading(false)
      })
      .catch((err) => {
        console.error('Error fetching game media:', err)
        setLoading(false)
      })
  }, [gameId, mediaTick, restoredTick])

  React.useEffect(() => {
    setToolbarTarget(document.getElementById('navbar-toolbar-extra'))
  }, [])

  // ── Cover art handlers ────────────────────────────────────────────────────

  const handleAssetSaved = () => {
    const bust = Date.now()
    const parsedGameId = parseInt(gameId)
    recordAssetBust(parsedGameId)
    window.dispatchEvent(new CustomEvent('gameAssetsUpdated', { detail: { steamgriddbId: parsedGameId, bust } }))
    setEditingAssets(false)
    setGame((prev) => {
      if (!prev) return prev
      return {
        ...prev,
        hero_url: getGameAssetUrl(prev.steamgriddb_id, 'hero_1', bust),
        banner_url: getGameAssetUrl(prev.steamgriddb_id, 'hero_2', bust),
        logo_url: getGameAssetUrl(prev.steamgriddb_id, 'logo_1', bust),
        icon_url: getGameAssetUrl(prev.steamgriddb_id, 'icon_1', bust),
      }
    })
  }

  const handleCustomGameSaved = (saved) => {
    setGame((prev) => (prev ? { ...prev, name: saved.name, release_date: saved.release_date } : prev))
    handleAssetSaved()
    setAlert({ open: true, type: 'success', message: `Updated ${saved.name}` })
  }

  if (loading) return <LoadingSpinner />

  return (
    <>
      <SnackbarAlert severity={alert.type} open={alert.open} setOpen={(open) => setAlert({ ...alert, open })}>
        {alert.message}
      </SnackbarAlert>

      {toolbarTarget &&
        ReactDOM.createPortal(
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'nowrap', minWidth: 0 }}>
            {!(selection.active && isMdDown) && (
              <Box sx={{ minWidth: SORT_SELECT_WIDTH, flexShrink: 0 }}>
                <Select
                  value={sortOrder}
                  options={SORT_OPTIONS}
                  formatOptionLabel={sortOptionLabel}
                  onChange={setSortOrder}
                  styles={folderSelectTheme}
                  menuPortalTarget={document.body}
                  menuPosition="fixed"
                  blurInputOnSelect
                  isSearchable={false}
                />
              </Box>
            )}
            {authenticated && (
              <MediaSelectionToolbar
                selection={selection}
                videos={videos}
                images={images}
                can={can}
                alertHandler={setAlert}
                onChanged={() => setMediaTick((t) => t + 1)}
              />
            )}
          </Box>,
          toolbarTarget,
        )}

      <GameVideosHeader
        game={game}
        onEditAssets={can('manage_games') ? () => setEditingAssets(true) : undefined}
      />

      <Box sx={{ px: 2 }}>
        {media.length === 0 ? (
          videos.length + images.length === 0 ? (
            <EmptyState
              icon={SportsEsportsIcon}
              title="Nothing here yet"
              description={`Videos and images tagged with ${game?.name || 'this game'} show up here.`}
            />
          ) : (
            <NoResults query={searchText} />
          )
        ) : (
          <MediaGrid
            media={media}
            cardSize={cardSize}
            authenticated={authenticated}
            selection={authenticated ? selection : undefined}
            setVideos={setVideos}
            setImages={setImages}
            alertHandler={setAlert}
            removeOnMove
          />
        )}
      </Box>

      {/* Cover Art Modal (SteamGridDB games pick from a pool, custom games upload) */}
      <EditGameAssetsModal
        game={game}
        open={editingAssets && !game?.custom}
        onClose={() => setEditingAssets(false)}
        onSaved={handleAssetSaved}
        bannerOnly
      />
      <CustomGameModal
        game={game?.custom ? game : null}
        open={editingAssets && Boolean(game?.custom)}
        onClose={() => setEditingAssets(false)}
        onSaved={handleCustomGameSaved}
      />
    </>
  )
}

export default GameVideos
