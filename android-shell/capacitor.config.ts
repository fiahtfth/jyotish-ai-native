import type { CapacitorConfig } from '@capacitor/cli';

// The app is the live site (server.url), so web releases reach users at once.
// www/status.html is the only bundled screen: MainActivity shows it while the
// site loads, and Capacitor shows it again (errorPath) when the site can't load.
const config: CapacitorConfig = {
  appId: 'com.jyotishai.app',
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
