import type { CapacitorConfig } from '@capacitor/cli';

// The app is the live site (server.url), so web releases reach users at once.
// MainActivity uses the bundled status screen while the live site starts.
// Capacitor returns to it (errorPath) if navigation fails.
const config: CapacitorConfig = {
  appId: process.env.JYOTISH_PLAY_BUILD === '1' ? 'com.jyotishai.chat' : 'com.jyotishai.app',
  appName: 'Jyotish AI',
  webDir: 'www',
  backgroundColor: '#14110d',
  server: {
    url: 'https://jyotish-ai-kr02.onrender.com',
    errorPath: 'status.html',
    cleartext: false,
  },
};

export default config;
