# Video.js skin source

This folder is the source of Video.js's default video skin, vanilla CSS edition, for
`@videojs/react` 10.9.0. It comes from the Video.js shadcn registry,
`https://shadcn.videojs.org/r/react/css/video.json` and the items it depends on.
Video.js supports this route for changing a skin's controls. The packaged `VideoSkin`
can't take extra controls, and its markup and class names are private.

The files are kept as published, so an update can be diffed against them:

- The registry targets `@components/videojs/...`. Those files are here.
- `resolve-class-name.ts` is the registry's `@lib/resolve-class-name.ts`. The repo's
  `.gitignore` ignores every `lib/` folder, so it sits here instead.
- `vite.config.js` points the files' `@/components/...` and `@/lib/resolve-class-name`
  imports at these paths.
- Prettier skips this folder.

## Fireshare's changes

Each one is marked with a `Fireshare:` comment.

- `video/menus/settings-menu.tsx` adds `SourceMenu` from `components/player`. That menu
  lists Fireshare's separate files (the original, the SDR copy and the transcodes) as
  the quality choices. Video.js's own quality menu only lists the renditions of a
  stream, and hides itself for these files. It also adds `AudioMenu`, for the audio
  tracks a video's owner lets viewers pick. Each is a file of its own, so Video.js's
  own audio menu doesn't see them.
- `video/layout/controls.tsx` drops the picture-in-picture button.

## Updating

1. Bump `@videojs/react` and `@videojs/core` in `package.json` to the same version.
2. Fetch `video.json` from the registry URL above, then every item in its
   `registryDependencies`, recursively.
3. Write each file's `content` to its `target`, with `@components/` mapped to
   `src/components/` and `@lib/resolve-class-name.ts` mapped to this folder.
4. Review the diff, and put the `Fireshare:` changes back.
