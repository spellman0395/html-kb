import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'node:path'

export default defineConfig({
  plugins: [vue()],
  base: '/static/umo/',
  build: {
    outDir: resolve(__dirname, '../app/static/umo'),
    emptyOutDir: false,
    cssCodeSplit: false,
    modulePreload: false,
    target: 'es2020',
    rollupOptions: {
      input: resolve(__dirname, 'src/main.js'),
      output: {
        entryFileNames: 'note-editor.js',
        chunkFileNames: 'chunks/[name]-[hash].js',
        assetFileNames: (assetInfo) => {
          const name = assetInfo.names?.[0] || assetInfo.name || 'asset'
          if (name.endsWith('.css')) return 'note-editor.css'
          return 'assets/[name]-[hash][extname]'
        },
      },
    },
  },
})
