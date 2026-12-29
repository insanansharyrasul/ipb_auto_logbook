# Website

The landing page and documentation for IPB Auto Logbook, built with [Astro](https://astro.build) and [Starlight](https://starlight.astro.build). It is a static site: no server, no login, and it never contacts the Student Portal.

```bash
npm ci
npm run dev          # local preview
npm run build        # type check and build to dist/
```

| Change | File |
| :-- | :-- |
| Landing page and colours | `src/pages/index.astro`, `src/styles/landing.css`, `src/styles/docs.css` |
| Documentation | `src/content/docs/docs/` |
| Download links | `src/data/release.ts` |
| Contributor names | `src/data/contributors.ts` |

`hasWindowsSetup` in `release.ts` switches the Windows button from the zip to `IPB-Auto-Logbook-Setup.exe`. Turn it on after a release includes that file.

## Hosting

`npm run build` writes plain files to `dist/`. Upload them to any static host; there is nothing to run on the server. If the site lives in a subfolder, set `base` in `astro.config.mjs` before building.

On Vercel, import the repository and set **Root Directory** to `web`.
