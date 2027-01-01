# SPDX-License-Identifier: GPL-2.0-or-later
"""Two read-only text views of the persistent scheduler status."""
import datetime
import math
from control import deadline
from ui_text import tr,result_label

ACTIVE={"running","discovering","paused"}


def count(c,k):
    n=c.get(k,0)
    return n if type(n) is int and n>=0 else 0


def time_label(value):
    try:
        if type(value) not in (int,float) or not math.isfinite(value):
            return "—"
        return datetime.datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M")
    except (ValueError,OverflowError,OSError): return "—"


def duration(lang, seconds):
    if type(seconds) not in (int,float) or not math.isfinite(seconds) or seconds<0:
        return "—"
    if seconds>=3600:
        return "%.1f h"%(seconds/3600)
    if seconds>=60:
        return "%d min %.1f s"%(int(seconds//60),seconds%60)
    return "%.1f s"%seconds


def render(state,queued,auto,hours,now,lang,detailed=False):
    def t(en,sv): return tr(lang,en,sv)
    def line(en,sv,value): return t(en,sv)+": "+str(value)
    c=state.get("counts") or {}
    if not isinstance(c,dict): c={}
    n=lambda k:count(c,k)
    has_job=bool(state.get("mode") or c or state.get("result"))
    phase=state.get("phase") if has_job or queued or state.get("phase") not in ("idle",None) else None
    lines=[line("Status","Status",result_label(lang,phase))]
    if queued:
        lines.append(line("Pending command","Väntande kommando",result_label(lang,queued.get("action"))))
    if state.get("result"):
        lines.append(line("Last result","Senaste resultat",result_label(lang,state["result"])))
    if phase in ACTIVE and type(state.get("started")) in (int,float):
        lines.append(line("Elapsed","Förfluten tid",duration(lang,max(0,now-state["started"]))))
    elif state.get("seconds") is not None:
        lines.append(line("Last duration","Senaste körtid",duration(lang,state["seconds"])))
    if c:
        lines.extend(["",line("Checked","Kontrollerade","%d / %d"%(n("checked"),n("total"))),
            t("New: {0}  |  Updated: {1}  |  Attempts: {2}",
              "Nya: {0}  |  Uppdaterade: {1}  |  Försök: {2}").format(n("created"),n("updated"),n("attempted")),
            line("Existing, not revalidated","Befintliga, ej omkontrollerade",n("existing_unchecked")),
            line("Existing, metadata checked","Befintliga, metadata kontrollerade",n("endpoint_unchanged"))])
        excluded=sum(n(k) for k in ("subtitle_references","excluded_compressed","excluded_single_volume","excluded_stored_tail_crc_match"))
        lines.append(t("Excluded: {0}  |  Deferred: {1}  |  Unknown: {2}",
                       "Undantagna: {0}  |  Uppskjutna: {1}  |  Okända: {2}").format(excluded,n("deferred"),n("unknown")))
    lines.extend(["",line("Automatic indexing","Automatisk indexering",t("On","På") if auto else t("Off","Av"))])
    if auto:
        if phase in ACTIVE:
            lines.append(t("Next run is scheduled after this pass.","Nästa körning planeras efter den här körningen."))
        else:
            lines.append(line("Next automatic due","Nästa automatiska körning",time_label(deadline(state,hours,now))))
    if not detailed:
        lines.extend(["",t("Open Detailed indexing status for archive and publication statistics.",
                           "Öppna Detaljerad indexeringsstatus för arkiv- och publiceringsstatistik.")])
        return "\n".join(lines)
    lines.extend(["",t("RUN INFORMATION","KÖRINFORMATION")])
    if state.get("trigger"): lines.append(line("Trigger","Starttyp",result_label(lang,state["trigger"])))
    if state.get("mode"): lines.append(line("Mode","Läge",result_label(lang,state["mode"])))
    if state.get("started"): lines.append(line("Started","Startad",time_label(state["started"])))
    if state.get("finished"): lines.append(line("Last finished","Senast avslutad",time_label(state["finished"])))
    if c:
        lines.extend(["",t("ARCHIVE CLASSIFICATIONS","ARKIVKLASSIFICERINGAR")])
        for k,en,sv in (
            ("subtitle_references","Library subtitle references","Undertextreferenser i biblioteket"),
            ("excluded_compressed","Compressed archives","Komprimerade arkiv"),
            ("excluded_single_volume","Single-volume archives","Enkelvolymsarkiv"),
            ("excluded_stored_tail_crc_match","Stored tail CRC match (fallback)","Matchande CRC vid storleksavvikelse (fallback)"),
            ("deferred","Deferred retries","Uppskjutna återförsök"),
            ("unknown","Unknown observations","Okända observationer"),
            ("diagnosed","Physical diagnoses this pass","Fysiska diagnoser den här gången"),
            ("tail_crc_match","New tail CRC matches this pass","Nya matchande CRC den här gången")):
            lines.append(line(en,sv,n(k)))
        lines.extend(["",t("INDEXING ATTEMPTS","INDEXERINGSFÖRSÖK")])
        for k,en,sv in (("attempted","Attempted","Försökte"),("created","Created","Skapade"),
                        ("updated","Updated","Uppdaterade"),("existing","Existing after listing","Befintliga efter listning"),
                        ("no_matching_record","No matching index record","Ingen matchande indexpost"),
                        ("empty_or_failed","Empty or failed listings","Tomma eller misslyckade listningar"),
                        ("unconfirmed","Unconfirmed","Obekräftade")):
            lines.append(line(en,sv,n(k)))
    if isinstance(state.get("publication"),dict):
        p=state["publication"]
        lines.extend(["",t("SHARED INDEX PUBLICATION","PUBLICERING AV DELADE INDEX"),
                      line("Published","Publicerade",count(p,"published")),
                      line("Identical","Identiska",count(p,"identical")),
                      line("Not published","Inte publicerade",count(p,"not_published"))])
    lines.extend(["",t("HOW TO READ THIS","SÅ TOLKAR DU RESULTATET"),
                  t("A fast pass observes existing files, not their live validity. A metadata check is not a payload integrity test.",
                    "En snabb körning observerar befintliga filer, inte deras aktuella giltighet. En metadatakontroll verifierar inte innehållets integritet."),
                  t("Classifications and attempt counters can overlap: a failed attempt may subsequently be classified. Tail CRC match does not mean an index was created.",
                    "Klassificeringar och försöksräknare kan överlappa: ett misslyckat försök kan sedan klassificeras. Matchande CRC betyder inte att ett index skapades.")])
    return "\n".join(lines)
