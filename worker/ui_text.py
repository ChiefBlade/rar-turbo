# SPDX-License-Identifier: GPL-2.0-or-later
"""Language selection for guide and status. English fallback."""
def language(xbmc):
    try:
        lang=xbmc.getLanguage(xbmc.ISO_639_1).lower().replace("_","-")
        return "sv" if lang.split("-")[0]=="sv" else "en"
    except Exception:
        return "en"


def tr(lang,en,sv):
    return sv if lang=="sv" else en


def result_label(lang,value):
    names={
        "complete":("Complete","Klar"),
        "canceled":("Canceled","Avbruten"),
        "failed":("Failed","Misslyckad"),
        "interrupted":("Interrupted","Avbruten vid stängning"),
        "idle":("Idle","Väntar"),
        "discovering":("Reading library","Läser bibliotek"),
        "running":("Indexing","Indexerar"),
        "paused":("Paused (playing or scanning)","Pausad (uppspelning eller skanning)"),
        "queued":("Waiting to start","Väntar på start"),
        "waiting for audit":("Waiting for Audit","Väntar på Audit"),
        "blocked: RAR provider":("Blocked: check RAR provider","Blockerad: kontrollera RAR-tillägg"),
        "automatic":("Automatic","Automatisk"),
        "manual":("Manual","Manuell"),
        "incremental":("Incremental","Inkrementell"),
        "verify":("Check existing indexes","Kontrollera befintliga index"),
        "start":("Index now","Indexera nu"),
        "cancel":("Cancel","Avbryt"),
    }
    default=("Not started","Inte startad")
    en,sv=names.get(value,default)
    return tr(lang,en,sv)
