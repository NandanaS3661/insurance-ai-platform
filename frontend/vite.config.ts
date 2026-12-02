/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';

// In development the Vite server proxies API calls to the gateway (Docker Compose, port 8080),
// so the browser sees one origin exactly as in production.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  const target = env.VITE_API_PROXY_TARGET || 'http://localhost:8080';
  return {
    plugins: [react()],
    server: {
      port: 5173,
      proxy: {
        '/api': { target, changeOrigin: false },
        '/.well-known': { target, changeOrigin: false },
        '/application-documents': { target, changeOrigin: false },
        '/claim-documents': { target, changeOrigin: false },
      },
    },
    build: { sourcemap: true },
    test: {
      environment: 'jsdom',
      setupFiles: ['./tests/setup.ts'],
      include: ['tests/**/*.test.{ts,tsx}'],
      css: false,
      coverage: { reporter: ['text', 'lcov'], include: ['src/**'] },
    },
  };
});
