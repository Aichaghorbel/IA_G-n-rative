export const environment = {
  production: true,
  apiUrl: 'https://api.smartcampus.tn/api/v1',
  wsUrl: 'wss://api.smartcampus.tn/ws/chat',
  appName: 'SmartCampus AI',
  supportLanguages: ['fr', 'tn', 'arabizi'],
  maxAudioSizeBytes: 10 * 1024 * 1024,
  maxDocumentSizeBytes: 50 * 1024 * 1024,
  tokenRefreshIntervalMs: 12 * 60 * 1000
};
