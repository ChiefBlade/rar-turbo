# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only, paginated live views of scheduler state; no Kodi dependency."""
import datetime
import math
from control import deadline
from ui_text import tr,result_label

ACTIVE={"running","discovering","paused"}
PAGES=4
ROWS=10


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
        return "%d h %02d min"%(int(seconds//3600),int(seconds//60)%60)
    if seconds>=60:
        return "%d min %.1f s"%(int(seconds//60),seconds%60)
    return "%.1f s"%seconds


def build_view(state,queued,auto,hours,now,lang,page=0):
    """Fixed pages preserve keyboard focus and the selected section on updates."""
    def t(en,sv): return tr(lang,en,sv)
    c=state.get("counts") or {}
    if not isinstance(c,dict): c={}
    d=state.get("discovery") or {}
    if not isinstance(d,dict): d={}
    p=state.get("publication")
    n=lambda k:count(c,k)
    phase=state.get("phase")
    active=phase in ACTIVE
    # A new command queued after a completed pass must not imply completion.
    waiting=not active and (phase in ("queued","waiting for audit","blocked: RAR provider") or
                            bool(queued and queued.get("action") in ("start","verify")))
    # A pause can happen before the archive total becomes known.
    discovering=active and (phase=="discovering" or not c)
    if waiting and phase in ("idle",None): phase="queued"
    if not active and not waiting:
        phase=state.get("result") or ("idle" if state.get("mode") else None)
    label=result_label(lang,phase)
    if active and queued and queued.get("action")=="cancel":
        label+=" • "+t("Stop requested","Avbrott begärt")
    if active:
        started=state.get("started")
        elapsed=duration(lang,max(0,now-started)) if type(started) in (int,float) else "—"
        timing=t("Elapsed","Förfluten tid")+": "+elapsed
    elif waiting:
        timing=t("Waiting for start","Väntar på start")
    else:
        timing=t("Duration","Körtid")+": "+duration(lang,state.get("seconds"))
    percent=None
    if discovering:
        progress=t("Library entries read: {0}  |  Archives found: {1}",
                   "Lästa biblioteksposter: {0}  |  Hittade arkiv: {1}").format(count(d,"entries"),count(d,"archives"))
    elif c and not waiting:
        total=n("total")
        checked=n("checked")
        percent=min(100,100*checked//total) if total else (100 if phase=="complete" else 0)
        progress=t("Checked: {0} / {1}  |  {2}%",
                   "Kontrollerade: {0} / {1}  |  {2}%").format(checked,total,percent)
    else:
        progress=t("Archive total not yet available","Totalt antal arkiv ännu inte tillgängligt") if waiting else " "
    stats_available=bool(c) and not waiting and not discovering
    def val(k): return str(n(k)) if stats_available else "—"
    def row(en,sv,value): return (t(en,sv),str(value))
    def rows(spec): return [row(en,sv,val(k)) for k,en,sv in spec]
    excluded=sum(n(k) for k in ("subtitle_references","excluded_compressed","excluded_single_volume","excluded_stored_tail_crc_match"))
    due=("—" if not auto else t("After current run","Efter pågående körning") if active or waiting else time_label(deadline(state,hours,now)))
    summary=rows((
        ("created","New indexes","Nya index"),
        ("updated","Updated indexes","Uppdaterade index"),
        ("attempted","Indexing attempts","Indexeringsförsök"),
        ("existing_unchecked","Existing, not revalidated","Befintliga, ej omkontrollerade"),
        ("endpoint_unchanged","Existing, metadata checked","Befintliga, metadata kontrollerade")))
    summary+= [row("Known exclusions","Kända undantag",excluded if stats_available else "—"),
               row("Deferred retries","Uppskjutna återförsök",val("deferred")),
               row("Unknown observations","Okända observationer",val("unknown")),
               row("Automatic indexing","Automatisk indexering",t("On","På") if auto else t("Off","Av")),
               row("Next automatic due","Nästa automatiska körning",due)]
    archives=rows((
        ("subtitle_references","Library subtitle references","Undertextreferenser i biblioteket"),
        ("excluded_compressed","Compressed archives","Komprimerade arkiv"),
        ("excluded_single_volume","Single-volume archives","Enkelvolymsarkiv"),
        ("excluded_stored_tail_crc_match","Tail CRC match (fallback)","Matchande slut-CRC (reservlösning)"),
        ("deferred","Deferred retries","Uppskjutna återförsök"),
        ("unknown","Unknown observations","Okända observationer"),
        ("diagnosed","Physical diagnoses this pass","Fysiska diagnoser den här gången"),
        ("tail_crc_match","New tail CRC matches this pass","Nya matchande slut-CRC")))
    attempts=rows((
        ("attempted","Attempted","Försök"),
        ("created","Created","Skapade"),
        ("updated","Updated","Uppdaterade"),
        ("existing","Existing after listing","Befintliga efter listning"),
        ("no_matching_record","No matching index record","Ingen matchande indexpost"),
        ("empty_or_failed","Empty or failed listings","Tomma eller misslyckade listningar"),
        ("unconfirmed","Unconfirmed","Obekräftade")))
    pub= [row(en,sv,count(p,k) if isinstance(p,dict) and not waiting else "—") for k,en,sv in
            (("published","Published","Publicerade"),("identical","Identical","Identiska"),
             ("not_published","Not published","Inte publicerade"))]
    pub+= [row("Trigger","Starttyp",result_label(lang,state.get("trigger")) if not waiting and state.get("trigger") else "—"),
           row("Mode","Läge",result_label(lang,state.get("mode")) if not waiting and state.get("mode") else "—"),
           row("Started","Startad",time_label(state.get("started")) if not waiting else "—"),
           row("Finished","Avslutad",time_label(state.get("finished")) if not active and not waiting else "—")]
    pages=[
        (t("Overview","Översikt"),summary,t("Existing file observations are not source validation.","Befintliga index är inte detsamma som validerade källor.")),
        (t("Archive classifications","Arkivklassificeringar"),archives,t("Tail CRC matches retain fallback; no index was created.","Matchande slut-CRC använder reservhantering; inget index skapades.")),
        (t("Indexing attempts","Indexeringsförsök"),attempts,t("Attempts and classifications may overlap.","Försök och klassificeringar kan överlappa.")),
        (t("Shared publication & run","Delad publicering och körning"),pub,t("Publication counts apply to this run only.","Publiceringssiffrorna gäller endast den här körningen."))]
    section,values,note=pages[page]
    return {"title":"RAR Turbo - "+(t("Indexing status","Indexeringsstatus") if page==0 else t("Detailed indexing status","Detaljerad indexeringsstatus")),
            "phase":label,"time":timing,"progress":progress,"percent":percent,"section":section,
            "rows":values,"note":note,"page":page,"pages":PAGES}


def render(state,queued,auto,hours,now,lang,detailed=False):
    """Readable snapshot fallback if a skin cannot load the live dialog."""
    views=[build_view(state,queued,auto,hours,now,lang,i) for i in (range(PAGES) if detailed else (0,))]
    first=views[0]
    lines=[first["phase"],first["time"],first["progress"]]
    for view in views:
        lines.extend(["",view["section"],*["%s: %s"%r for r in view["rows"]],view["note"]])
    return "\n".join(lines)
