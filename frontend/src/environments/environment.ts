export const environment = {
  production: false,
  apiUrl: '/api/v1',
  wsUrl: 'ws://localhost:8000/ws/chat',
  appName: 'SmartCampus AI',
  supportLanguages: ['fr', 'tn', 'arabizi'],
  maxAudioSizeBytes: 10 * 1024 * 1024,      // 10 Mo
  maxDocumentSizeBytes: 50 * 1024 * 1024,   // 50 Mo
  tokenRefreshIntervalMs: 12 * 60 * 1000    // 12 min (before 15 min expiry)
};
