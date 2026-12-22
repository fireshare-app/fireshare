// The Tags field of the upload dialogs. A tag typed that isn't in the library yet
// is kept as { name } and created by resolveUploadTags when the upload starts.
import React from 'react'
import { Autocomplete, Box, Chip, TextField, Typography } from '@mui/material'
import { inputSx, labelSx } from '../../common/modalStyles'
import { TagService } from '../../services'
import { tagOptionProps } from '../../common/tagGroups'

const splitTagInput = (raw) =>
  raw
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)

// The library's tag of that name, whatever its case, or a new one.
const tagNamed = (name, allTags) => allTags.find((t) => t.name.toLowerCase() === name.toLowerCase()) || { name }

// tags, then each comma-separated name in typed that isn't among them yet.
const withTyped = (tags, typed, allTags) => {
  const merged = [...tags]
  splitTagInput(typed).forEach((name) => {
    if (!merged.some((t) => t.name.toLowerCase() === name.toLowerCase())) merged.push(tagNamed(name, allTags))
  })
  return merged
}

// The tag ids to send with an upload: comma-separated, as the server's tag_ids
// field takes them, or null for none. Text still in the field counts, and tags new
// to the library are created first.
export async function resolveUploadTags(tags, typed, allTags) {
  const resolved = await Promise.all(
    withTyped(tags, typed, allTags).map(async (t) => (t.id ? t : (await TagService.createTag({ name: t.name })).data)),
  )
  return resolved.length ? resolved.map((t) => t.id).join(',') : null
}

const chipSx = (tag) => ({
  bgcolor: tag.color ? `${tag.color}33` : '#FFFFFF14',
  color: 'white',
  '& .MuiChip-deleteIcon': { color: '#FFFFFF66', '&:hover': { color: 'white' } },
})

// gameId is the game picked for the upload, whose tags are listed first.
export default function UploadTagField({ allTags, value, onChange, input, onInputChange, gameId, disabled = false }) {
  return (
    <Box>
      <Typography sx={labelSx}>Tags</Typography>
      <Autocomplete
        multiple
        freeSolo
        disabled={disabled}
        {...tagOptionProps(
          allTags.filter((t) => !value.find((s) => s.id === t.id)),
          gameId,
        )}
        getOptionLabel={(o) => (typeof o === 'string' ? o : o.name)}
        value={value}
        inputValue={input}
        onInputChange={(_, v) => {
          // A comma ends a tag, whether typed or pasted ("clutch, ace"): the names
          // before the last one become tags and the rest stays to type on.
          const cut = v.lastIndexOf(',')
          if (cut === -1) return onInputChange(v)
          if (splitTagInput(v.slice(0, cut)).length) onChange(withTyped(value, v.slice(0, cut), allTags))
          onInputChange(v.slice(cut + 1).trimStart())
        }}
        onChange={(_, values) => {
          onChange(values.map((v) => (typeof v === 'string' ? tagNamed(v, allTags) : v)))
          onInputChange('')
        }}
        renderTags={(tags, getTagProps) =>
          tags.map((tag, index) => (
            <Chip key={index} label={tag.name} size="small" {...getTagProps({ index })} sx={chipSx(tag)} />
          ))
        }
        renderInput={(params) => (
          <TextField
            {...params}
            size="small"
            placeholder="Add tags..."
            sx={inputSx}
            inputProps={{ ...params.inputProps, maxLength: 12 }}
            onKeyDown={(e) => {
              // A comma typed ends a tag, as Enter does (a pasted one is handled above).
              if (e.key !== ',') return
              e.preventDefault()
              if (splitTagInput(input).length === 0) return
              onChange(withTyped(value, input, allTags))
              onInputChange('')
            }}
          />
        )}
      />
    </Box>
  )
}
