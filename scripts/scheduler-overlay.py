# SPDX-License-Identifier: GPL-2.0-or-later
"""Overlay only Python/UI on a verified .18 Hybrid. Native payload unchanged."""
from pathlib import Path
import re
import json
import struct
import zlib
import shutil
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
P="rarturbo_preindex_"
VERSION="22.0.5.21"
MODULES=("cacheprobe.py","incremental.py","record2.py","publisher.py","retry.py","indexer.py","headers.py",
         "control.py","exclusions.py","engine.py","service.py","ui_text.py","status_view.py","status_dialog.py")
SCRIPTS=("rarturbo_preindex_entry.py","rarturbo_preindex_command.py")
STRINGS={
    30010:('General','Allmänt'),
    30011:('Ask for password','Fråga efter lösenord'),
    30012:('Ask for a password when opening a password-protected archive.','Fråga efter lösenord när ett lösenordsskyddat arkiv öppnas.'),
    30013:('Password tried when unpacking a password-protected archive.','Lösenord som provas vid uppackning av ett lösenordsskyddat arkiv.'),
    30014:('Stored password 1','Sparat lösenord 1'),
    30015:('Stored password 2','Sparat lösenord 2'),
    30016:('Stored password 3','Sparat lösenord 3'),
    30017:('Stored password 4','Sparat lösenord 4'),
    30018:('Stored password 5','Sparat lösenord 5'),
    30022:('Passwords','Lösenord'),
    30023:('Confirm unpacking','Bekräfta uppackning'),
    30024:('Ask for confirmation before unpacking a larger file.','Fråga om bekräftelse före uppackning av en större fil.'),
    30025:('Unpack compressed archives','Packa upp komprimerade arkiv'),
    30026:('Allow unpacking of compressed RAR archives. Turn off to avoid unpacking them.','Tillåt uppackning av komprimerade RAR-arkiv. Stäng av för att undvika uppackning.'),
    30027:('Enable RAR Turbo (restart required)','Aktivera RAR Turbo (omstart krävs)'),
    30028:('Use the indexed reader when supported. Restart Kodi after changing this setting.','Använd den indexerade läsaren när arkivet stöds. Starta om Kodi efter ändring.'),
    30029:('Experimental read-ahead','Experimentell förhandsläsning'),
    30030:('Buffer up to 128 KiB for small sequential reads within one volume. Leave off unless testing performance.','Buffra upp till 128 KiB vid små sekventiella läsningar inom en volym. Låt vara av vid normal användning.'),
    30031:('Shared indexes (read)','Delade index (läsning)'),
    30032:('Read shared indexes (experimental)','Läs delade index (experimentellt)'),
    30033:('Media root','Mediarot'),
    30034:('Shared index folder','Mapp för delade index'),
    30035:('Requires RAR Turbo. Read shared indexes when no suitable local index is available. Restart Kodi after changes.','Kräver RAR Turbo. Läs delade index när lämpligt lokalt index saknas. Starta om Kodi efter ändringar.'),
    30036:('Media path prefix as seen by this Kodi, e.g. smb://server/. Omit credentials.','Mediasökvägarnas prefix i denna Kodi, t.ex. smb://server/. Utelämna inloggningsuppgifter.'),
    30037:('Trusted shared index directory, e.g. smb://server/index/. Clients only need read access.','Betrodd katalog för delade index, t.ex. smb://server/index/. Klienterna behöver endast läsbehörighet.'),
    31000:('Indexing','Indexering'),
    31009:('Show indexing progress','Visa indexeringsförlopp'),
    31010:('Show a background progress indicator from library discovery through indexing. Hidden during playback or video library scans.','Visa förloppet från inläsning av biblioteket till indexering. Döljs under uppspelning eller videobiblioteksskanning.'),
    31013:('Idle delay before automatic start (s)','Fördröjning före automatisk start (s)'),
    31014:('Wait for inactivity only before an automatic run starts. Menu activity does not pause an ongoing run. Playback and video library scans always pause work.','Vänta på inaktivitet endast före automatisk start. Menyaktivitet pausar inte pågående körning. Uppspelning och videobiblioteksskanning pausar alltid arbetet.'),
    31017:('Shared indexes (publish)','Delade index (publicering)'),
    31018:('Publish shared indexes (experimental)','Publicera delade index (experimentellt)'),
    31019:('Media root','Mediarot'),
    31020:('Local output folder','Lokal målmapp'),
    31021:('Enable only on one trusted indexing server. Publish validated local indexes during indexing runs.','Aktivera endast på en betrodd indexeringsserver. Publicera validerade lokala index under indexeringskörningar.'),
    31022:("Exact media path prefix used by Kodi's library, without credentials, e.g. smb://server/.",'Exakt prefix som Kodi-biblioteket använder för mediasökvägar, utan inloggningsuppgifter, t.ex. smb://server/.'),
    31023:('Existing writable local directory on the server. Share it read-only with clients. Use one directory per media tree.','Befintlig skrivbar lokal katalog på servern. Dela ut den med läsbehörighet för klienterna. Använd en katalog per mediaträd.'),
    31024:('Automatic indexing','Automatisk indexering'),
    31025:('Automatically index new or missing archives while Kodi is idle. Off by default.','Indexera nya eller saknade arkiv automatiskt när Kodi är inaktivt. Av som standard.'),
    31026:('Automatic interval (hours)','Automatiskt intervall (timmar)'),
    31027:('Interval between completed passes. Missed runs start when Kodi is running and idle.','Intervall mellan avslutade körningar. Missade körningar startar när Kodi är igång och inaktivt.'),
    31028:('Index now','Indexera nu'),
    31029:('Request a single incremental run without idle delay, even when automatic indexing is off. Waits for playback and library scans to finish.','Begär en inkrementell körning utan inaktivitetsfördröjning, även när automatisk indexering är av. Väntar på att uppspelning och biblioteksskanning ska upphöra.'),
    31030:('Check existing indexes','Kontrollera befintliga index'),
    31031:('Slower manual check of existing record integrity and matching volume metadata. No full media integrity test.','Långsammare manuell kontroll av index och volymmetadata. Ingen fullständig integritetskontroll av media.'),
    31032:('Cancel indexing','Avbryt indexering'),
    31033:('Stop after the current indivisible operation. Keep completed indexes.','Stoppa efter pågående odelbara operation. Behåll färdiga index.'),
    31034:('Indexing status','Indexeringsstatus'),
    31035:('Live summary of progress, result and next automatic due time. Close returns to settings.','Realtidsöversikt över förlopp, resultat och nästa automatiska körning. Stäng återgår till inställningarna.'),
    31036:('Check existing indexes automatically','Kontrollera befintliga index automatiskt'),
    31037:('Slower runs check existing index records and volume metadata. Off by default.','Långsammare körningar kontrollerar befintliga index och volymmetadata. Av som standard.'),
    31038:('Detailed indexing status','Detaljerad indexeringsstatus'),
    31039:('Live archive classifications, indexing and shared publication. Use Previous/Next to switch pages.','Arkivklassificeringar, indexering och publicering i realtid. Bläddra med Föregående/Nästa.'),
    31040:('Help & About','Hjälp och om'),
    31041:('User guide','Användarguide'),
    31042:('Read instructions for server, clients, scheduling and troubleshooting.','Läs instruktioner för server, klienter, schemaläggning och felsökning.'),
    31043:("What's new",'Nyheter'),
    31044:('Read the release changelog.','Läs versionshistoriken.'),
    31045:('Credits','Credits'),
    31046:('See original authorship, project contribution and license information.','Visa ursprungliga upphovspersoner, projektbidrag och licensinformation.'),
}


def overlay(folder):
    folder=Path(folder)
    mp=folder/"addon.xml"
    manifest=ET.parse(mp)
    root=manifest.getroot()
    assert root.get("version")=="22.0.5.18"
    assert root.get("id") in ("vfs.rar","vfs.rar.turbo")
    root.set("version",VERSION)
    root.set("provider-name","spiff, ChiefBlade")
    metadata=root.find("extension[@point='xbmc.addon.metadata']")
    metadata.find("source").text="https://github.com/ChiefBlade/rar-turbo"
    for locale,extra in (
        ("en_GB","RAR Turbo: indexed access and optional shared indexes and scheduled indexing. Original RAR add-on: spiff and contributors. RAR Turbo project: ChiefBlade, developed with AI assistance from OpenAI ChatGPT. See Help & About for credits and guides."),
        ("sv_SE","RAR Turbo: indexerad läsning samt valfria delade index och schemalagd indexering. Ursprungligt RAR-tillägg: spiff och bidragsgivare. RAR Turbo-projektet: ChiefBlade, utvecklat med AI-assistans från OpenAI ChatGPT. Se Hjälp och om för credits och guider.")):
        desc=metadata.find(f"description[@lang='{locale}']")
        desc.text=(desc.text or "")+"[CR][CR]"+extra
    ET.SubElement(metadata,"news").text="22.0.5.21: Live summary and detail status, continuous background progress from library discovery, close/back navigation. Native engine unchanged."
    manifest.write(mp,encoding="utf-8",xml_declaration=True)
    sp=folder/"resources/settings.xml"
    tree=ET.parse(sp)
    category=tree.find(".//category[@id='rarturbo_preindex_general']")
    assert category is not None
    group=category.find("group")
    old={e.get("id"):e for e in group.findall("setting")}
    # Retain only stable UI preferences. Old one-shot test settings are no
    # longer consumed and cannot silently turn on the new scheduler.
    for e in list(group): group.remove(e)
    def create(key,kind,label,help_):
        s=ET.SubElement(group,"setting",id=P+key,type=kind,label=str(label),help=str(help_))
        ET.SubElement(s,"level").text="0"
        return s
    s=create("automatic","boolean",31024,31025)
    ET.SubElement(s,"default").text="false"
    ET.SubElement(s,"control",type="toggle")
    s=create("interval_hours","integer",31026,31027)
    ET.SubElement(s,"default").text="24"
    c=ET.SubElement(s,"constraints")
    for name,val in (("minimum",1),("step",1),("maximum",168)): ET.SubElement(c,name).text=str(val)
    ET.SubElement(s,"control",type="spinner",format="integer")
    s=create("verify_automatic","boolean",31036,31037)
    ET.SubElement(s,"default").text="false"
    ET.SubElement(s,"control",type="toggle")
    # Keep every selected integer hour valid; scheduler uses same range.
    for key in ("idle_delay","show_progress"):
        group.append(old[P+key])
    for key,action,label in (("index_now","start",31028),("verify_now","verify",31030),
                             ("cancel","cancel",31032),("status","status",31034),("details","details",31038)):
        s=create(key,"action",label,label+1)
        ET.SubElement(s,"data").text='RunScript("$CWD/rarturbo_preindex_command.py",$ID,'+action+')'
        ET.SubElement(ET.SubElement(s,"control",type="button",format="action"),"close").text="false" if action in ("status","details") else "true"
    category=ET.SubElement(tree.find("section"),"category",id="rarturbo_help",label="31040")
    group=ET.SubElement(category,"group",id="1")
    for key,action,label in (("help","help",31041),("changelog","changelog",31043),("credits","credits",31045)):
        s=create(key,"action",label,label+1)
        ET.SubElement(s,"data").text='RunScript("$CWD/rarturbo_preindex_command.py",$ID,'+action+')'
        ET.SubElement(ET.SubElement(s,"control",type="button",format="action"),"close").text="true"
    for setting in tree.findall(".//setting[@id='standard_password_5']/control/heading"):
        setting.text="30018"
    tree.write(sp,encoding="utf-8",xml_declaration=True)
    langs=folder/"resources/language"
    en=langs/"resource.language.en_gb/strings.po"
    sv=langs/"resource.language.sv_se/strings.po"
    # Update English and Swedish labels without replacing other translations.
    for catalog,swedish in ((en,False),(sv,True)):
        assert catalog.is_file(), catalog
        body=catalog.read_text(encoding="utf-8-sig")
        for id_,(english,translated) in STRINGS.items():
            entry=f'msgctxt "#{id_}"\nmsgid {json.dumps(english,ensure_ascii=False)}\nmsgstr {json.dumps(translated if swedish else "",ensure_ascii=False)}'
            pattern=re.compile(r'^msgctxt "#'+str(id_)+r'"\nmsgid [^\n]*\nmsgstr [^\n]*',re.M)
            body,n=pattern.subn(lambda _:entry,body)
            assert n<=1,id_
            if n==0:
                assert not re.search(r'msgctxt "#'+str(id_)+r'"',body),id_
                body+="\n"+entry+"\n"
        catalog.write_text(body,encoding="utf-8")
    for n in MODULES:
        src=ROOT/"worker"/n
        compile(src.read_bytes(),str(src),"exec")
        shutil.copyfile(src,folder/"rarturbo_preindex"/n)
    for n in SCRIPTS:
        src=ROOT/"worker"/n
        compile(src.read_bytes(),str(src),"exec")
        shutil.copyfile(src,folder/n)
    shutil.copytree(ROOT/"worker"/"help",folder/"resources"/"help")
    skins=folder/"resources"/"skins"
    shutil.copytree(ROOT/"worker"/"skin",skins)
    media=skins/"Default"/"media"
    media.mkdir()
    # Deterministic opaque white 1x1 PNG for solid GUI controls. No external skin texture dependency.
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
    pixel=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,6,0,0,0))
    pixel+=chunk(b"IDAT",zlib.compress(b"\x00\xff\xff\xff\xff"))+chunk(b"IEND",b"")
    (media/"rarturbo-solid.png").write_bytes(pixel)
