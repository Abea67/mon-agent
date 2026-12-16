#!/data/data/com.termux/files/usr/bin/bash
pkg update -y && pkg install -y python git
pip install requests
[ -f .env ] || cp .env.example .env
echo "Édite .env avec nano .env, puis lance: python agent.py"
