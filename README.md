# Mon agent IA (Termux)

Fichiers : agent.py, install.sh, .env.example, .gitignore

## Installation dans Termux
pkg install git -y
git clone https://github.com/TON_PSEUDO/mon-agent.git
cd mon-agent
bash install.sh
nano .env        # colle tes clés (voir .env.example)
python agent.py

## Mise à jour plus tard
cd mon-agent && git pull

## Important
Le fichier .env contient tes clés : il ne doit JAMAIS aller sur GitHub.
Le .gitignore l'en empêche. Tu le crées uniquement dans Termux.
