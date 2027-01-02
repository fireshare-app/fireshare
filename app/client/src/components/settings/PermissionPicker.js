import React from 'react'
import { Box, ButtonBase, Checkbox, FormControlLabel, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material'

/** The ones of `held` that do something: with what each needs, and what that needs. */
function working(held, byKey) {
  const works = (key) => held.includes(key) && (!byKey[key]?.needs || works(byKey[key].needs))
  return held.filter(works)
}

const same = (a, b) => a.length === b.length && a.every((p) => b.includes(p))

/**
 * What an account may do, one part of Fireshare after the other: a level to pick, and
 * under it the permissions one by one. `access` is what the server sends with the user
 * list: its permissions, groups and levels.
 */
export default function PermissionPicker({ access, value, onChange }) {
  const [open, setOpen] = React.useState({})
  const { permissions, groups, levels } = access
  const byKey = Object.fromEntries(permissions.map((p) => [p.key, p]))
  const held = working(value, byKey)

  const toggle = (key) => {
    if (held.includes(key)) {
      onChange(
        working(
          held.filter((p) => p !== key),
          byKey,
        ),
      )
      return
    }
    // With it comes what it does nothing without.
    const next = [...held]
    for (let k = key; k && !next.includes(k); k = byKey[k]?.needs) next.push(k)
    onChange(next)
  }

  return (
    <Box sx={{ border: '1px solid rgb(var(--fs-outline))', borderRadius: '8px' }}>
      {groups.map((group, i) => {
        const own = permissions.filter((p) => p.group === group.key)
        const mine = held.filter((k) => byKey[k]?.group === group.key)
        const choices = levels[group.key]
        const level = choices?.find((l) => same(l.permissions, mine))
        const shown = !choices || !level || Boolean(open[group.key])
        return (
          <Box
            key={group.key}
            role="group"
            aria-label={group.label}
            sx={{ px: 1.75, py: 1.5, borderTop: i ? '1px solid rgb(var(--fs-outline))' : 0 }}
          >
            <Box sx={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 1 }}>
              <Typography sx={{ fontSize: 13.5, fontWeight: 600 }}>{group.label}</Typography>
              {choices && level && (
                <ButtonBase
                  aria-expanded={shown}
                  aria-label={`${group.label}: one by one`}
                  onClick={() => setOpen((o) => ({ ...o, [group.key]: !o[group.key] }))}
                  sx={{ fontSize: 12.5, color: 'rgb(var(--fs-link))', borderRadius: '4px', px: 0.5 }}
                >
                  {shown ? 'Hide details' : 'One by one'}
                </ButtonBase>
              )}
            </Box>
            {choices && (
              <ToggleButtonGroup
                size="small"
                exclusive
                aria-label={`${group.label} level`}
                value={level?.key || 'custom'}
                onChange={(_, v) => {
                  const picked = choices.find((l) => l.key === v)
                  if (picked) onChange([...held.filter((k) => byKey[k]?.group !== group.key), ...picked.permissions])
                }}
                sx={{ flexWrap: 'wrap', mt: 1 }}
              >
                {choices.map((l) => (
                  <ToggleButton key={l.key} value={l.key}>
                    {l.label}
                  </ToggleButton>
                ))}
                {!level && <ToggleButton value="custom">Custom</ToggleButton>}
              </ToggleButtonGroup>
            )}
            {shown && (
              <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, columnGap: 2, mt: 0.75 }}>
                {own.map((p) => (
                  <FormControlLabel
                    key={p.key}
                    sx={{ alignItems: 'flex-start', ml: '-8.5px', mr: 0, my: 0.25 }}
                    control={
                      <Checkbox
                        size="small"
                        checked={held.includes(p.key)}
                        onChange={() => toggle(p.key)}
                        sx={{ p: 0.75 }}
                      />
                    }
                    label={
                      <Box sx={{ pt: '7px' }}>
                        <Typography sx={{ fontSize: 12.5, lineHeight: 1.4 }}>{p.label}</Typography>
                        <Typography sx={{ fontSize: 12, lineHeight: 1.4, color: 'rgb(var(--fs-muted))' }}>
                          {p.about}
                        </Typography>
                      </Box>
                    }
                  />
                ))}
              </Box>
            )}
          </Box>
        )
      })}
    </Box>
  )
}
