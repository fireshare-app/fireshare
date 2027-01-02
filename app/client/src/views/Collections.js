import React from 'react'
import ReactDOM from 'react-dom'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Box, Button } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import CollectionsBookmarkIcon from '@mui/icons-material/CollectionsBookmark'
import { CollectionService } from '../services'
import LoadingSpinner from '../components/ui/LoadingSpinner'
import EmptyState, { NoResults } from '../components/ui/EmptyState'
import CollectionCard from '../components/collections/CollectionCard'
import CollectionDialog from '../components/collections/CollectionDialog'
import { pageContainer, PAGE_SM } from '../components/collections/pageWidth'

const Collections = ({ searchText, can = () => false }) => {
  const [collections, setCollections] = React.useState([])
  const [loading, setLoading] = React.useState(true)
  const [dialog, setDialog] = React.useState({ open: false, collection: null })
  const [toolbarTarget, setToolbarTarget] = React.useState(null)
  const navigate = useNavigate()
  const canManage = can('manage_collections')

  const load = React.useCallback(() => {
    CollectionService.getCollections()
      .then((res) => setCollections(res.data || []))
      .catch((err) => console.error('Error fetching collections:', err))
      .finally(() => setLoading(false))
  }, [])

  React.useEffect(() => {
    load()
  }, [load])

  React.useEffect(() => {
    setToolbarTarget(document.getElementById('navbar-toolbar-extra'))
  }, [])

  const filtered = React.useMemo(() => {
    const needle = (searchText || '').trim().toLowerCase()
    if (!needle) return collections
    return collections.filter(
      (c) => c.title.toLowerCase().includes(needle) || (c.description || '').toLowerCase().includes(needle),
    )
  }, [collections, searchText])

  // Editing from the grid needs the member list, which only the collection's own
  // endpoint returns.
  const openEditor = async (collection) => {
    try {
      const res = await CollectionService.getCollection(collection.uuid)
      setDialog({ open: true, collection: res.data.collection })
    } catch {
      setDialog({ open: true, collection })
    }
  }

  if (loading) return <LoadingSpinner />

  return (
    <>
      {toolbarTarget &&
        canManage &&
        ReactDOM.createPortal(
          <Button
            variant="outlined"
            startIcon={<AddIcon />}
            onClick={() => setDialog({ open: true, collection: null })}
            sx={{
              height: 38,
              flexShrink: 0,
              whiteSpace: 'nowrap',
              color: 'white',
              borderRadius: '8px',
              bgcolor: 'rgb(var(--fs-accent))',
              '&:hover': { bgcolor: 'rgb(var(--fs-button-hover))' },
            }}
          >
            New Collection
          </Button>,
          toolbarTarget,
        )}
      {/* Padding is for the grid; the empty state brings its own, like the other pages. */}
      <Box sx={{ ...pageContainer, p: filtered.length === 0 ? 0 : 3 }}>
        {filtered.length === 0 ? (
          collections.length === 0 ? (
            <EmptyState
              icon={CollectionsBookmarkIcon}
              title="No collections yet"
              description={
                canManage
                  ? 'Group videos into a series, a trip or a course: anything that’s best watched in order.'
                  : 'Collections show up here once they’re shared.'
              }
              primaryAction={
                canManage && {
                  label: 'New collection',
                  icon: AddIcon,
                  onClick: () => setDialog({ open: true, collection: null }),
                }
              }
            />
          ) : (
            <NoResults query={searchText} />
          )
        ) : (
          <Box
            sx={{
              display: 'grid',
              // Two across in a phone's width; as many as fit from there up.
              gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
              gap: 1.5,
              [PAGE_SM]: { gridTemplateColumns: 'repeat(auto-fill, minmax(210px, 1fr))', gap: 3 },
            }}
          >
            {filtered.map((collection, index) => (
              <motion.div
                key={collection.uuid}
                initial={{ opacity: 0, y: 16 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.25, delay: Math.min(index, 20) * 0.03 }}
              >
                <CollectionCard
                  collection={collection}
                  onOpen={() => navigate(`/collections/${collection.uuid}`)}
                  onEdit={canManage ? () => openEditor(collection) : null}
                />
              </motion.div>
            ))}
          </Box>
        )}
      </Box>
      <CollectionDialog
        open={dialog.open}
        collection={dialog.collection}
        onClose={() => setDialog((d) => ({ ...d, open: false }))}
        onSaved={(data) => {
          const created = !dialog.collection
          setDialog((d) => ({ ...d, open: false }))
          if (created) navigate(`/collections/${data.collection.uuid}`)
          else load()
        }}
        onDeleted={() => {
          setDialog((d) => ({ ...d, open: false }))
          load()
        }}
      />
    </>
  )
}

export default Collections
