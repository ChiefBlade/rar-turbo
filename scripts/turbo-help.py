# SPDX-License-Identifier: GPL-2.0-or-later
"""Update Turbo's translated resource strings without modifying setting IDs."""
import json
import re
import sys
from pathlib import Path

STRINGS = {
    30010: ("General", "Allmänt"),
    30011: ("Ask for archive password", "Fråga efter arkivlösenord"),
    30012: ("Ask when a RAR archive is encrypted. This is not the SMB login.", "Frågar efter lösenord för krypterade RAR-arkiv. Inte SMB-inloggningen."),
    30013: ("Passwords to try for encrypted RAR archives, not SMB shares.", "Lösenord att prova för krypterade RAR-arkiv. Inte SMB-delningar."),
    30022: ("Archive passwords", "Arkivlösenord"),
    30023: ("Ask before unpacking large files", "Fråga före stor uppackning"),
    30024: ("Confirm before Kodi temporarily extracts a large file.", "Bekräfta innan Kodi packar upp en stor fil tillfälligt."),
    30025: ("Allow compressed archives", "Tillåt komprimerade arkiv"),
    30026: ("Allow normal temporary extraction of compressed RAR archives; turning this off may prevent playback.", "Tillåt tillfällig uppackning av komprimerade RAR-arkiv. Av kan hindra uppspelning."),
    30027: ("Enable RAR Turbo", "Aktivera RAR Turbo"),
    30028: ("Index supported stored multi-part RAR archives for faster browsing, playback and seeking. Indexes are saved locally. Off uses the original RAR reader. Restart Kodi after changes.", "Indexerar kompatibla okomprimerade RAR-arkiv med flera delar för snabbare mappöppning, uppspelning och spolning. Index sparas lokalt. Av använder originalet. Starta om Kodi efter ändring."),
    30029: ("Read ahead (experimental)", "Förhandsläsning (experimentell)"),
    30030: ("Buffer up to 128 KiB for small sequential reads within one RAR volume. Independent of Kodi cache and SMB chunk size. Off is recommended unless testing.", "Buffrar upp till 128 KiB vid små sekventiella läsningar i en RAR-del. Oberoende av Kodis cache och SMB-blockstorlek. Låt vara av utom vid test."),
    30031: ("Shared index", "Delat index"),
    30032: ("Read shared indexes", "Läs delade index"),
    30033: ("Media root (SMB)", "Medierot (SMB)"),
    30034: ("Shared index folder (SMB)", "Delad indexmapp (SMB)"),
    30035: ("Optional. Uses the local index first, then a published server index on a cache miss. If unavailable, Turbo builds locally. Requires Turbo. Restart Kodi after changes.", "Valfritt. Lokalt index används först, sedan serverns publicerade index vid cachemiss. Om det saknas byggs index lokalt. Kräver Turbo. Starta om Kodi efter ändring."),
    30036: ("Common root of your media paths, e.g. smb://server/ for several shares on one server. Must match the publisher's media mapping. No login in this path.", "Gemensam rot för dina mediesökvägar, t.ex. smb://server/ för flera delningar på en server. Ska matcha publicerarens medierot. Utan inloggning i sökvägen."),
    30037: ("Trusted SMB folder containing published .rts index files, e.g. smb://server/RarTurboIndex/. Clients need read access only. Not a media folder or the local index cache.", "Betrodd SMB-mapp med publicerade .rts-index, t.ex. smb://server/RarTurboIndex/. Klienter behöver bara läsrättighet. Inte mediamappen eller lokal indexcache."),
    30038: ("Reuse media SMB login on same server", "Återanvänd SMB-inloggning"),
    30039: ("If Kodi's normal SMB login fails, retry using the media URL's login only when the server address matches exactly. Recommended on.", "Om Kodis vanliga SMB-inloggning misslyckas kan mediasökvägens inloggning återanvändas om serveradressen är exakt densamma. Rekommenderas på."),
    30040: ("Index SMB username (optional)", "Indexmappens SMB-användare (valfritt)"),
    30041: ("Index SMB password (optional)", "Indexmappens SMB-lösenord (valfritt)"),
    30042: ("Leave both fields blank for normal Kodi authentication and optional same-server retry. Fill in a separate login only if needed. Overrides automatic retry. Hidden does not mean encrypted.", "Lämna båda fälten tomma för Kodis inloggning och valfri återanvändning. Ange separat inloggning bara vid behov; den överstyr återanvändning. Dolt betyder inte krypterat."),
    30043: ("Server validation (optional)", "Servervalidering (valfritt)"),
    30044: ("Use validation server", "Använd valideringsserver"),
    30045: ("Optional LAN or VPN service. Checks all parts with one authenticated request. On failure normal Kodi validation and local index remain available.", "Valfri tjänst på LAN eller VPN. Kontrollerar alla delar med ett autentiserat anrop. Vid fel används vanlig Kodi-validering och lokalt index."),
    30046: ("Compare with normal validation (test mode)", "Jämför med vanlig validering (testläge)"),
    30047: ("Keep on until the server mapping and timestamps have been verified. Off allows a fresh authenticated match to replace the full metadata checks. Read-open checks always remain.", "Låt vara på tills serverns mappning och tidsstämplar verifierats. Av tillåter en färsk autentiserad träff att ersätta metadatakontrollerna. Kontroller vid läsöppning kvarstår."),
    30048: ("Validation server IPv4 address", "Valideringsserverns IPv4-adress"),
    30049: ("Private network address only, UDP port 8769. Media root under Shared index must match the server exactly. Tailscale is not required.", "Privat nätverksadress, UDP-port 8769. Medieroten under Delat index måste stämma exakt med servern. Tailscale krävs inte."),
    30050: ("Validation token", "Valideringsnyckel"),
    30051: ("Separate random 64-character hexadecimal key configured on the server. Never enter an SMB password here. Hidden does not mean encrypted.", "Separat slumpmässig 64-teckens hexnyckel som ställts in på servern. Ange aldrig SMB-lösenord här. Dolt betyder inte krypterat."),

}

def update(resources):
    folder = Path(resources) / "language"
    for locale, language in (("en_gb", 0), ("sv_se", 1)):
        path = folder / ("resource.language." + locale) / "strings.po"
        source = path.read_text(encoding="utf-8")
        for key, (en, sv) in STRINGS.items():
            label = f'msgctxt "#{key}"'
            pattern = rf'(?ms)^{re.escape(label)}\n.*?(?=\n\s*\n|\Z)'
            entry = label + "\nmsgid " + json.dumps(en, ensure_ascii=False) + "\nmsgstr " + json.dumps(sv if language else "", ensure_ascii=False)
            source, count = re.subn(pattern, lambda _: entry, source)
            if count > 1:
                raise ValueError(f"Duplicate {key} in {locale}")
            if not count:
                source = source.rstrip() + "\n\n" + entry + "\n"
        path.write_text(source, encoding="utf-8")

if __name__ == "__main__":
    update(sys.argv[1])
