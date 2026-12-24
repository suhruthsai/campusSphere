import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

// Frontend tests: npm test. They run in a simulated browser (jsdom) with the server's replies faked.
export default defineConfig({
  plugins: [react()],
  test: { environment: 'jsdom', environmentOptions: { jsdom: { url: 'http://localhost/' } }, include: ['tests/frontend/**/*.test.{js,jsx}'], setupFiles: ['tests/frontend/setup.js'] },
});
