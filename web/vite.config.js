import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vite';
export default defineConfig({
  plugins: [svelte()],
  build: { outDir: '../chart_mcp/web', emptyOutDir: false, chunkSizeWarningLimit: 3000, assetsInlineLimit: 0,
    rollupOptions: { output: { entryFileNames: 'app.js', chunkFileNames: '[name].js', assetFileNames: '[name][extname]' } } },
  server: { proxy: { '/api': 'http://127.0.0.1:8865' } },
});
