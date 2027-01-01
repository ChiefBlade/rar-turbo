# SPDX-License-Identifier: GPL-2.0-or-later
"""Overlay only Python/UI on a verified .18 Hybrid. Native payload unchanged."""
from pathlib import Path
import re
import shutil
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
P="rarturbo_preindex_"
VERSION="22.0.5.19"
MODULES=("cacheprobe.py","incremental.py","record2.py","publisher.py","retry.py","indexer.py","headers.py",
         "control.py","exclusions.py","engine.py","service.py")
SCRIPTS=("rarturbo_preindex_entry.py","rarturbo_preindex_command.py")
STRINGS={
    31024:("Automatic indexing","Automatisk indexering"),
    31025:("Automatically index new or missing archives while Kodi is idle. Off by default.","Indexera nya eller saknade arkiv automatiskt när Kodi är inaktivt. Av som standard."),
    31026:("Automatic interval (hours)","Automatiskt intervall (timmar)"),
    31027:("Interval between completed passes. Missed runs are queued when Kodi is running and idle.","Intervall mellan avslutade körningar. Missade körningar startas när Kodi är igång och inaktivt."),
    31028:("Index now","Indexera nu"),
    31029:("Queue a single incremental run even when automatic indexing is off.","Starta en enstaka inkrementell körning även när automatisk indexering är av."),
    31030:("Check existing indexes","Kontrollera befintliga index"),
    31031:("Slower manual check of existing record integrity and matching volume metadata. No payload verification.","Långsammare manuell kontroll av index och volymmetadata. Ingen kontroll av nyttolast."),
    31032:("Cancel indexing","Avbryt indexering"),
    31033:("Stop after the current indivisible operation. Keep completed indexes.","Stoppa efter pågående odelbara operation. Behåll färdiga index."),
    31034:("Indexing status","Indexeringsstatus"),
    31035:("Show last result, current progress and next automatic due time.","Visa senaste resultat, aktuell status och nästa automatiska körning."),
    31036:("Check existing indexes automatically","Kontrollera befintliga index automatiskt"),
    31037:("Slower runs check existing index records and volume metadata. Off by default.","Långsammare körningar kontrollerar befintliga index och volymmetadata. Av som standard."),
}


def overlay(folder):
    folder=Path(folder)
    mp=folder/"addon.xml"
    manifest=ET.parse(mp)
    root=manifest.getroot()
    assert root.get("version")=="22.0.5.18"
    assert root.get("id") in ("vfs.rar","vfs.rar.turbo")
    root.set("version",VERSION)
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
                             ("cancel","cancel",31032),("status","status",31034)):
        s=create(key,"action",label,label+1)
        ET.SubElement(s,"data").text='RunScript("$CWD/rarturbo_preindex_command.py",$ID,'+action+')'
        ET.SubElement(ET.SubElement(s,"control",type="button",format="action"),"close").text="true"
    tree.write(sp,encoding="utf-8",xml_declaration=True)
    langs=folder/"resources/language"
    en=langs/"resource.language.en_gb/strings.po"
    sv=langs/"resource.language.sv_se/strings.po"
    # Add English and Swedish labels without replacing other translations.
    for catalog,swedish in ((en,False),(sv,True)):
        if not catalog.exists(): continue
        body=catalog.read_text(encoding="utf-8-sig")
        for id_,(english,translated) in STRINGS.items():
            assert not re.search(r'msgctxt "#'+str(id_)+r'"',body)
            body+=f'\nmsgctxt "#{id_}"\nmsgid "{english}"\nmsgstr "{translated if swedish else ""}"\n'
        catalog.write_text(body,encoding="utf-8")
    for n in MODULES:
        src=ROOT/"worker"/n
        compile(src.read_bytes(),str(src),"exec")
        shutil.copyfile(src,folder/"rarturbo_preindex"/n)
    for n in SCRIPTS:
        src=ROOT/"worker"/n
        compile(src.read_bytes(),str(src),"exec")
        shutil.copyfile(src,folder/n)
