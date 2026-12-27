import React from 'react'

// The details of an upload of several files, which are either the same for all of them or
// set for each file on its own. The dialog has one set of fields either way: `form` is
// what they hold now, and `loadForm` fills them. With each file on its own, the fields
// belong to the `active` file and the other files' details are kept here.
export default function usePerFileDetails({ count, form, loadForm }) {
  const [separate, setSeparate] = React.useState(false)
  const [active, setActive] = React.useState(0)
  const [saved, setSaved] = React.useState([])

  // One form for each file, in order. Shared details are the same object every time.
  const forms = Array.from({ length: count }, (_, i) => (separate && i !== active ? saved[i] : form))

  const reset = () => {
    setSeparate(false)
    setActive(0)
    setSaved([])
  }

  // Each file starts from what was set for all of them; going back, the details showing
  // become everyone's.
  const changeSeparate = (on) => {
    if (on) {
      setSaved(forms)
      setActive(0)
    }
    setSeparate(on)
  }

  const select = (index) => {
    if (!separate || index === active) return
    setSaved(forms)
    setActive(index)
    loadForm(forms[index])
  }

  return { separate, active, forms, reset, changeSeparate, select }
}
