import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

export default defineConfig({
  // If the site lives in a subfolder, such as GitHub Pages, set it here: base: '/ipb_auto_logbook'
  base: '/',
  integrations: [
    starlight({
      title: 'IPB Auto Logbook',
      favicon: '/favicon.svg',
      locales: { root: { label: 'Bahasa Indonesia', lang: 'id' } },
      customCss: ['@fontsource-variable/plus-jakarta-sans', './src/styles/docs.css'],
      components: {
        ThemeProvider: './src/components/LightTheme.astro',
        ThemeSelect: './src/components/NoThemeSelect.astro',
      },
      social: [{ icon: 'github', label: 'GitHub', href: 'https://github.com/insanansharyrasul/ipb_auto_logbook' }],
      sidebar: [
        {
          label: 'Mulai',
          items: ['docs', 'docs/csv-dengan-ai', 'docs/aplikasi', 'docs/ekstensi'],
        },
        {
          label: 'Rujukan',
          items: ['docs/format-csv', 'docs/masalah-umum', 'docs/privasi'],
        },
      ],
    }),
  ],
});
