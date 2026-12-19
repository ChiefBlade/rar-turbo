# SPDX-License-Identifier: GPL-2.0-or-later
"""Interactive setup for the optional service; does not change firewall/shares."""
import json
import secrets
from pathlib import Path
import ipaddress
from lan_validator import valid_root, secret_from_hex, serve
from validator import Validator

HERE = Path(__file__).resolve().parent
CONFIG = HERE / 'config.json'
TOKEN = HERE / 'token.txt'

def setup():
    if CONFIG.exists() or TOKEN.exists():
        raise ValueError('Config or token already exists. Edit config.json manually; existing files are preserved.')
    print('RAR Turbo - konfigurering (ändrar inte brandvägg eller delningar)')
    bind = str(ipaddress.IPv4Address(input('Serverns privata IPv4-adress: ').strip()))
    if not any(ipaddress.IPv4Address(bind) in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','100.64.0.0/10','127.0.0.0/8')):
        raise ValueError('Välj en privat IPv4-adress.')
    root = input('Medierot i Kodi, t.ex. smb://server/: ').strip()
    valid_root(root)
    folder = input('Lokal mapp med publicerade RTS-index: ').strip().strip('"')
    shares = {}
    print('Ange endast mediedelningar som Kodi-klienterna ska ha tillgång till.')
    print('Lämna delningsnamnet tomt när du är klar.')
    while True:
        name = input('SMB-delningens namn: ').strip()
        if not name:
            break
        if name.casefold() in {s.casefold() for s in shares}:
            print('Den delningen finns redan.'); continue
        path = input('Lokal sökväg för delningen: ').strip().strip('"')
        shares[name] = path
    if not shares:
        raise ValueError('At least one explicitly allowed media share is required.')
    Validator(folder, shares)
    config = dict(bind=bind, media_root=root, shared_folder=folder, shares=shares)
    token = secrets.token_hex(32)
    print(json.dumps(config,indent=2,ensure_ascii=False))
    if input('Spara inställningarna? (j/n): ').strip().lower() not in ('j', 'y'):
        return
    with TOKEN.open('x',encoding='ascii') as f:
        f.write(token+'\n')
    with CONFIG.open('x',encoding='utf-8') as f:
        json.dump(config,f,indent=2,ensure_ascii=False)
    print('Sparat config.json och token.txt. Håll token.txt privat; ange innehållet i Kodi.')

def run():
    if not CONFIG.exists() and not TOKEN.exists():
        setup()
    if not CONFIG.exists() or not TOKEN.exists():
        raise ValueError('Configuration incomplete; no server started.')
    with CONFIG.open(encoding='utf-8') as f:
        config=json.load(f)
    secret=secret_from_hex(TOKEN.read_text(encoding='ascii').strip())
    try:
        serve(config,secret)
    except KeyboardInterrupt:
        print('RAR Turbo-valideringen stoppad.')

if __name__=='__main__':
    run()
