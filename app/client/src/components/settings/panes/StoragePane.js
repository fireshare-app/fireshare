import React from 'react'
import Box from '@mui/material/Box'
import {
  SettingsPage,
  SettingsSection,
  SettingsCard,
  SettingRow,
  IconTile,
  Note,
  SButton,
  SETTINGS_COLORS as C,
} from '../SettingsUI'
import { CloudUploadIcon, DiskIcon, LayersIcon, RefreshIcon, SpinnerIcon } from '../settingsIcons'
import { StatsService } from '../../../services'
import { sizeLabel } from '../../../common/trash'

const OTHER = 'rgb(var(--fs-line) / 0.32)'
const FOLDER_NAMES = { videos: 'videos', images: 'images', processed: 'posters and transcodes', data: 'database' }

const list = (names) =>
  names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`

// Blue, then amber from 90%, red when full, as in the sidebar.
const fillColor = (percent) => (percent < 90 ? C.accent : percent < 100 ? 'var(--fs-warn, #FFA726)' : '#F44336')

/** What takes up a disk or a limit: `parts` of `total`, and what is left. */
function UsageBar({ label, parts, total }) {
  const used = parts.reduce((sum, part) => sum + part.bytes, 0)
  return (
    <Box
      role="progressbar"
      aria-label={label}
      aria-valuenow={Math.min(100, Math.round((used / total) * 100))}
      aria-valuemin={0}
      aria-valuemax={100}
      sx={{ display: 'flex', height: 8, borderRadius: 4, overflow: 'hidden', bgcolor: 'rgb(var(--fs-line) / 0.12)' }}
    >
      {parts.map((part) => (
        <Box
          key={part.label}
          sx={{
            width: `${Math.min(100, (part.bytes / total) * 100)}%`,
            minWidth: part.bytes > 0 ? '3px' : 0,
            bgcolor: part.color,
          }}
        />
      ))}
    </Box>
  )
}

function Legend({ items }) {
  return (
    <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: '6px 18px', mt: '10px', fontSize: 13, color: C.muted }}>
      {items.map((item) => (
        <Box key={item.label} component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: '7px' }}>
          <Box component="i" sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: item.color, flexShrink: 0 }} />
          {item.label} {sizeLabel(item.bytes)}
        </Box>
      ))}
    </Box>
  )
}

/** One place the library is kept: what it is, how much of it is left, and a bar. */
function Place({ icon, title, description, figure, caption, children }) {
  return (
    <Box
      sx={{
        p: { xs: '16px', sm: '18px 20px' },
        borderTop: `1px solid ${C.rowBorder}`,
        '&:first-of-type': { borderTop: 0 },
      }}
    >
      <Box sx={{ display: 'flex', alignItems: 'center', gap: '14px' }}>
        <IconTile>{icon}</IconTile>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box sx={{ fontSize: 14, fontWeight: 600, lineHeight: 1.4 }}>{title}</Box>
          {description && (
            <Box sx={{ fontSize: 13, lineHeight: 1.5, color: C.muted, overflowWrap: 'anywhere' }}>{description}</Box>
          )}
        </Box>
        <Box sx={{ textAlign: 'right', flexShrink: 0 }}>
          <Box sx={{ fontSize: 18, fontWeight: 700, lineHeight: 1.3 }}>{figure}</Box>
          <Box sx={{ fontSize: 12.5, color: C.muted }}>{caption}</Box>
        </Box>
      </Box>
      {children && <Box sx={{ mt: '14px' }}>{children}</Box>}
    </Box>
  )
}

function DiskPlace({ disk, only, libraryBytes }) {
  const title = only ? 'Disk' : `Disk with your ${list(disk.folders.map((f) => FOLDER_NAMES[f]))}`
  if (disk.total_bytes == null) {
    return (
      <Place
        icon={<DiskIcon size={19} />}
        title={title}
        description="This disk doesn't say how large it is."
        figure={only ? sizeLabel(libraryBytes) : '—'}
        caption={only ? 'used by your library' : ''}
      />
    )
  }
  const used = disk.total_bytes - disk.free_bytes
  const color = fillColor((used / disk.total_bytes) * 100)
  // How much of a disk the library takes is only known when everything is on one.
  const library = only ? Math.min(libraryBytes, used) : null
  const parts = only
    ? [
        { label: 'Your library', bytes: library, color },
        { label: 'Everything else', bytes: used - library, color: OTHER },
      ]
    : [{ label: 'Used', bytes: used, color }]
  return (
    <Place
      icon={<DiskIcon size={19} />}
      title={title}
      description={`${sizeLabel(used)} of ${sizeLabel(disk.total_bytes)} used`}
      figure={sizeLabel(disk.free_bytes)}
      caption="free"
    >
      <UsageBar label={`${title} used`} parts={parts} total={disk.total_bytes} />
      {only && <Legend items={parts} />}
    </Place>
  )
}

export default function StoragePane() {
  const [storage, setStorage] = React.useState(null)
  const [failed, setFailed] = React.useState(false)
  const [refreshing, setRefreshing] = React.useState(false)

  const load = React.useCallback(async (refresh) => {
    try {
      setStorage(await StatsService.getStorage(refresh))
      setFailed(false)
    } catch {
      setFailed(true)
    }
  }, [])
  React.useEffect(() => {
    load(false)
  }, [load])

  const refresh = async () => {
    setRefreshing(true)
    await load(true)
    setRefreshing(false)
  }

  const { library, disk, cloud } = storage || {}
  const kinds = library && [
    ['Videos', library.videos_bytes],
    ['Images', library.images_bytes],
    ['Saved live streams', library.vods_bytes],
    ...(library.quick_bytes ? [['Quick shares', library.quick_bytes]] : []),
    ...(library.private_bytes ? [['Files in private messages', library.private_bytes]] : []),
    ['Posters, transcodes and trash', library.derived_bytes],
  ]
  const delay = cloud?.offload_delay_minutes

  return (
    <SettingsPage
      title="Storage"
      description="What your library takes up, where it's kept, and how much room is left."
      action={
        <SButton
          onClick={refresh}
          disabled={refreshing}
          startIcon={refreshing ? <SpinnerIcon size={16} /> : <RefreshIcon size={16} />}
        >
          Refresh
        </SButton>
      }
    >
      {failed && (
        <Note>
          <Box sx={{ fontSize: 14 }}>Couldn’t load the storage figures. Refresh to try again.</Box>
        </Note>
      )}
      {storage && (
        <>
          <SettingsSection title="Library">
            <SettingsCard>
              {library.limit_bytes ? (
                <Place
                  icon={<LayersIcon size={19} />}
                  title="Storage limit"
                  description={`${sizeLabel(library.used_bytes)} of ${sizeLabel(library.limit_bytes)} used${cloud ? ', on disk and in the cloud together' : ''}`}
                  figure={sizeLabel(Math.max(0, library.limit_bytes - library.used_bytes))}
                  caption="available"
                >
                  <UsageBar
                    label="Storage limit used"
                    parts={[{ label: 'Used', bytes: library.used_bytes, color: fillColor(library.used_percent) }]}
                    total={library.limit_bytes}
                  />
                </Place>
              ) : (
                <Place
                  icon={<LayersIcon size={19} />}
                  title="Your library"
                  description="No storage limit is set."
                  figure={sizeLabel(library.used_bytes)}
                  caption="used"
                />
              )}
            </SettingsCard>
          </SettingsSection>

          <SettingsSection title="Where it's kept">
            <SettingsCard>
              {disk.disks.map((d) => (
                <DiskPlace
                  key={d.folders.join()}
                  disk={d}
                  only={disk.disks.length === 1}
                  libraryBytes={disk.used_bytes}
                />
              ))}
              {cloud && (
                <Place
                  icon={<CloudUploadIcon size={19} />}
                  title="Cloud storage"
                  description={`S3 bucket ${cloud.bucket}`}
                  figure={sizeLabel(cloud.used_bytes)}
                  caption="used"
                />
              )}
            </SettingsCard>
            {cloud && (
              <Box sx={{ fontSize: 13, lineHeight: 1.5, color: C.muted, px: { xs: '6px', sm: 0 } }}>
                Uploads land on the disk first and move to cloud storage{' '}
                {delay > 0 ? `about ${delay} minute${delay === 1 ? '' : 's'} later` : 'once they’re processed'}. S3
                doesn’t report how much room a bucket has left
                {library.limit_bytes ? ', so what’s available is what your storage limit leaves.' : '.'}
              </Box>
            )}
          </SettingsSection>

          <SettingsSection title="What's using it">
            <SettingsCard>
              {kinds.map(([label, bytes]) => (
                <SettingRow key={label} title={label}>
                  <Box sx={{ fontSize: 14, color: C.soft, flexShrink: 0 }}>{sizeLabel(bytes)}</Box>
                </SettingRow>
              ))}
            </SettingsCard>
          </SettingsSection>

          <SettingsSection title="Uploads">
            <SettingsCard>
              <SettingRow
                title="Largest upload"
                description="The largest file this server takes. An upload also needs enough free space on the disk."
              >
                <Box sx={{ fontSize: 14, color: C.soft, flexShrink: 0 }}>
                  {storage.max_upload_bytes ? sizeLabel(storage.max_upload_bytes) : 'Any size'}
                </Box>
              </SettingRow>
              <SettingRow
                title="Largest video"
                description="The largest picture an uploaded video may have, counted as width x height."
              >
                <Box sx={{ fontSize: 14, color: C.soft, flexShrink: 0 }}>
                  {storage.max_upload_resolution?.label || 'Any resolution'}
                </Box>
              </SettingRow>
              <SettingRow title="Largest image" description="The largest image this server opens, counted as width x height.">
                <Box sx={{ fontSize: 14, color: C.soft, flexShrink: 0 }}>
                  {storage.max_image_pixels
                    ? `${Number((storage.max_image_pixels / 1e6).toFixed(2))} megapixels`
                    : 'Any resolution'}
                </Box>
              </SettingRow>
            </SettingsCard>
          </SettingsSection>
        </>
      )}
    </SettingsPage>
  )
}
