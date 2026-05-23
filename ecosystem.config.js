// PM2 ecosystem config
// Usage:
//   pm2 start ecosystem.config.js
//   pm2 save
//   pm2 startup        (then run the printed command)
//   pm2 logs btc-bot
//   pm2 stop btc-bot
//   pm2 restart btc-bot

module.exports = {
  apps: [{
    name:          'btc-bot',
    script:        'main.py',
    interpreter:   'venv/bin/python3',
    cwd:           __dirname,
    autorestart:   true,
    watch:         false,
    max_restarts:  10,
    restart_delay: 5000,
    out_file:      'logs/bot.log',
    error_file:    'logs/bot.err',
    log_date_format: 'YYYY-MM-DD HH:mm:ss',
    env: {
      PYTHONUNBUFFERED: '1',
    },
  }],
}
