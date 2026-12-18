import { defineConfig } from 'vitest/config';
import vue from '@vitejs/plugin-vue';

export default defineConfig({
  plugins: [vue()],
  server: { fs: { allow: ['.', '../../derivative/frontend'] }, host: '127.0.0.1', proxy: { '/api': 'http://127.0.0.1:8010' } },
  test: { environment: 'jsdom', include: ['tests/*.test.ts'] },
});
