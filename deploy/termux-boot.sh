#!/data/data/com.termux/files/usr/bin/bash
# keep the fbforge telegram bot alive on the phone
# install: pkg install termux-boot, then copy this to ~/.termux/boot/fbforge-bot.sh
termux-wake-lock
cd "$HOME/.fbforge" || exit 1
if [ -f bot.pid ] && kill -0 "$(cat bot.pid)" 2>/dev/null; then
    exit 0
fi
nohup python3 -m fbforge telegram -c config.json >> bot.log 2>&1 &
echo $! > bot.pid
