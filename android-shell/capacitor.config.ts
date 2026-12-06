import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'com.jyotishai.app',
  appName: 'Jyotish AI',
  webDir: 'www',
  server: {
    url: 'https://jyotish-ai-kr02.onrender.com',
    cleartext: false,
  },
};

export default config;
