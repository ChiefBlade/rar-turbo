#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Apply experimental observation hook; no playback changes."""
from pathlib import Path
import sys
import shutil
root = Path(sys.argv[1])
project = Path(__file__).resolve().parents[1]
def replace(path, old, new):
    p = root / path
    s = p.read_text()
    if s.count(old) != 1:
        raise RuntimeError(f"Unexpected source: {path}")
    p.write_text(s.replace(old, new))
for name in ("VolumeIndex.h", "VolumeCollector.h"):
    shutil.copyfile(project / "src" / name, root / "src" / name)
replace("lib/UnrarXLib/dll.cpp", '#include "rar.hpp"', '#include "rar.hpp"\n#include "../../src/VolumeCollector.h"')
replace("lib/UnrarXLib/dll.cpp", "  int HeaderSize;", """  int HeaderSize;
  rarturbo::VolumeCollector* TurboCollector = nullptr;""")
replace("lib/UnrarXLib/dll.cpp", "HANDLE PASCAL RAROpenArchive(struct RAROpenArchiveData *r)", """void RARTurboObserve(HANDLE handle, rarturbo::VolumeCollector* collector)
{
  static_cast<DataSet*>(handle)->TurboCollector = collector;
}

HANDLE PASCAL RAROpenArchive(struct RAROpenArchiveData *r)""")
replace("lib/UnrarXLib/dll.cpp", """    FileHeader *hd=&Data->Arc.FileHead;
    if (Data->OpenMode==RAR_OM_LIST && hd->SplitBefore)""", """    FileHeader *hd=&Data->Arc.FileHead;
    if (Data->OpenMode==RAR_OM_LIST && Data->TurboCollector)
    {
      Archive& arc = Data->Arc;
      char volume[NM*6] = {};
      char member[NM*6] = {};
      WideToChar(arc.FileName, volume, ASIZE(volume));
      WideToChar(hd->FileName, member, ASIZE(member));
      const bool eligible = arc.Volume && !arc.Solid && !arc.Encrypted &&
          !arc.BrokenHeader && !arc.SFXSize &&
          (arc.Format == RARFMT15 || arc.Format == RARFMT50) &&
          hd->Method == 0 && !hd->Encrypted && !hd->Solid && !hd->Dir &&
          !hd->UnknownUnpSize && hd->RedirType == FSREDIR_NONE &&
          hd->PackSize > 0 && arc.NextBlockPos >= hd->PackSize;
      Data->TurboCollector->Observe({volume, member,
          eligible ? arc.NextBlockPos - hd->PackSize : -1,
          hd->PackSize, arc.FileLength(), hd->UnpSize,
          hd->SplitBefore, hd->SplitAfter, eligible});
    }
    if (Data->OpenMode==RAR_OM_LIST && hd->SplitBefore)""")
print("Observer hook applied; playback unchanged")
