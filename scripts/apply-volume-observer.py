#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Apply experimental indexed reader to pinned upstream sources."""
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
for name in ("VolumeIndex.h", "VolumeCollector.h", "IndexedReader.h", "KodiVolumeBackend.h"):
    shutil.copyfile(project / "src" / name, root / "src" / name)
replace("lib/UnrarXLib/dll.cpp", '#include "rar.hpp"', '#include "rar.hpp"\n#include "../../src/VolumeCollector.h"\n#include <kodi/Filesystem.h>')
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
      char volume[NM] = {};
      char member[NM*6] = {};
      WideToChar(arc.FileName, volume, ASIZE(volume));
      WideToChar(hd->FileName, member, ASIZE(member));
      std::string memberName(member);
      std::replace(memberName.begin(), memberName.end(), char(92), char(47));
      const bool eligible = arc.Volume && !arc.Solid && !arc.Encrypted &&
          !arc.BrokenHeader && !arc.SFXSize &&
          (arc.Format == RARFMT15 || arc.Format == RARFMT50) &&
          hd->Method == 0 && !hd->Encrypted && !hd->Solid && !hd->Dir &&
          !hd->UnknownUnpSize && hd->RedirType == FSREDIR_NONE &&
          hd->PackSize > 0 && arc.NextBlockPos >= hd->PackSize;
      kodi::vfs::FileStatus status;
      const bool identified = eligible && kodi::vfs::StatFile(volume, status) &&
          status.GetSize() == static_cast<uint64_t>(arc.FileLength()) &&
          status.GetModificationTime() > 0;
      Data->TurboCollector->Observe({volume, memberName,
          eligible ? arc.NextBlockPos - hd->PackSize : -1,
          hd->PackSize, arc.FileLength(), hd->UnpSize,
          hd->SplitBefore, hd->SplitAfter, identified,
          identified ? static_cast<int64_t>(status.GetModificationTime()) : 0});
    }
    if (Data->OpenMode==RAR_OM_LIST && hd->SplitBefore)""")


# Replace recursive continuation traversal with a loop. The observer adds
# stack usage to each header read, which can exhaust iOS worker stacks.
p = root / "lib/UnrarXLib/dll.cpp"
s = p.read_text()
start = s.index("int PASCAL RARReadHeaderEx(HANDLE hArcData,struct RARHeaderDataEx *D)")
end = s.index("\nint PASCAL ProcessFile(", start)
body = s[start:end]
assert body.count("return RARReadHeaderEx(hArcData,D);") == 2
body = body.replace("    if ((Data->HeaderSize=", "    for (;;)\n    {\n    if ((Data->HeaderSize=", 1)
body = body.replace("return RARReadHeaderEx(hArcData,D);", "continue;")
assert body.count("    D->DirTarget=hd->DirTarget;") == 1
body = body.replace("    D->DirTarget=hd->DirTarget;", "    D->DirTarget=hd->DirTarget;\n    break;\n    }")
s = s[:start] + body + s[end:]
p.write_text(s)

replace("src/RarControl.h", '#include "rar.hpp"', '#include "rar.hpp"\n#include "VolumeCollector.h"\n#include "KodiVolumeBackend.h"')
replace("src/RarControl.h", "bool ArchiveList(std::vector<RARHeaderDataEx>& list);", """bool ArchiveList(std::vector<RARHeaderDataEx>& list);
  rarturbo::VolumeCollector m_turboCollector;""")
replace("src/RarControl.h", "  bool m_seekable = true;", """  bool m_seekable = true;
  std::unique_ptr<rarturbo::KodiReader> m_turboReader;""")
replace("src/RarControl.cpp", "bool CRARControl::ArchiveList", """void RARTurboObserve(HANDLE handle, rarturbo::VolumeCollector* collector);

bool CRARControl::ArchiveList""")
replace("src/RarControl.cpp", "    archiveData.OpenMode = RAR_OM_LIST;", """    m_turboCollector = rarturbo::VolumeCollector{};
    archiveData.OpenMode = RAR_OM_LIST;""")
replace("src/RarControl.cpp", "    std::string currentPw = m_password;\n\n    needPassword = archiveData.Flags && ROADF_ENCHEADERS;\n    if (needPassword)", """    RARTurboObserve(archive, &m_turboCollector);
    std::string currentPw = m_password;

    needPassword = archiveData.Flags && ROADF_ENCHEADERS;
    if (needPassword)""")
replace("src/RarManager.h", "  void ClearCache(bool force=false);", """  std::unique_ptr<rarturbo::KodiReader> OpenTurbo(const std::string& archive,
      const std::string& member, int64_t size);
  void ClearCache(bool force=false);""")
replace("src/RarManager.h", "  std::recursive_mutex m_lock;", """  std::recursive_mutex m_lock;
  std::map<std::string, rarturbo::VolumeCollector> m_turboCollectors;""")
p = root / "src/RarManager.cpp"
s = p.read_text()
old = """    if (control.ArchiveList(pFileList))
      m_ExFiles.insert(std::make_pair(strRarPath, std::make_pair(pFileList, std::vector<CFileInfo>())));
    else"""
assert s.count(old) == 2
s = s.replace(old, """    if (control.ArchiveList(pFileList))
    {
      m_ExFiles.insert(std::make_pair(strRarPath, std::make_pair(pFileList, std::vector<CFileInfo>())));
      m_turboCollectors[strRarPath] = std::move(control.m_turboCollector);
    }
    else""")
p.write_text(s)
replace("src/RarManager.cpp", "  m_ExFiles.clear();", "  m_ExFiles.clear();\n  m_turboCollectors.clear();")
replace("src/RarManager.cpp", "void CRarManager::ClearCache(bool force)", """std::unique_ptr<rarturbo::KodiReader> CRarManager::OpenTurbo(
    const std::string& archive, const std::string& member, int64_t size)
{
  std::unique_lock<std::recursive_mutex> lock(m_lock);
  auto it = m_turboCollectors.find(archive);
  if (it == m_turboCollectors.end())
    return nullptr;
  auto index = it->second.Finish(true, member, size);
  if (!index)
    return nullptr;
  rarturbo::KodiVolumeBackend backend;
  if (!backend.Validate(*index))
    return nullptr;
  return std::unique_ptr<rarturbo::KodiReader>(
      new rarturbo::KodiReader(*index, std::move(backend)));
}

void CRarManager::ClearCache(bool force)""")
replace("src/RarFile.cpp", "    if (!result->OpenInArchive())", """    result->m_turboReader = CRarManager::Get().OpenTurbo(
        result->GetPath(), result->m_pathinrar, item.Size());
    if (result->m_turboReader)
    {
      result->m_size = item.Size();
      kodiLog(ADDON_LOG_DEBUG, "RAR Turbo: indexed reader active");
      return result;
    }
    if (!result->OpenInArchive())""")
replace("src/RarFile.cpp", "  if (ctx->m_file)\n    return ctx->m_file->Read", """  if (ctx->m_turboReader)
    return ctx->m_turboReader->Read(lpBuf, uiBufSize);
  if (ctx->m_file)
    return ctx->m_file->Read""")
replace("src/RarFile.cpp", "  if (ctx->m_file)\n  {\n    delete ctx->m_file;", """  if (ctx->m_turboReader)
  {
    delete ctx;
    return true;
  }
  if (ctx->m_file)
  {
    delete ctx->m_file;""")
replace("src/RarFile.cpp", "  if (ctx->m_file)\n    return ctx->m_file->GetPosition();", """  if (ctx->m_turboReader)
    return ctx->m_turboReader->Position();
  if (ctx->m_file)
    return ctx->m_file->GetPosition();""")
replace("src/RarFile.cpp", "  if (ctx->m_file)\n    return ctx->m_file->Seek", """  if (ctx->m_turboReader)
    return ctx->m_turboReader->Seek(iFilePosition, iWhence);
  if (ctx->m_file)
    return ctx->m_file->Seek""")
replace("src/RarFile.cpp", "  RARContext* ctx = static_cast<RARContext*>(Open(url));", """  kodiLog(ADDON_LOG_DEBUG, "RAR Turbo: Stat begin");
  RARContext* ctx = static_cast<RARContext*>(Open(url));""")
replace("src/RarFile.cpp", """    buffer.SetIsRegular(true);
    Close(ctx);
    errno = 0;""", """    buffer.SetIsRegular(true);
    Close(ctx);
    kodiLog(ADDON_LOG_DEBUG, "RAR Turbo: Stat end regular");
    errno = 0;""")
# Stat is a metadata query, not a promise that all continuation files can
# be read. Use cached member metadata only for an already collected index,
# after checking the first and last volume. Open still validates every extent.
replace("src/RarManager.h", "  void ClearCache(bool force=false);", """  bool StatTurbo(const std::string& archive, const std::string& member, int64_t size);
  void ClearCache(bool force=false);""")
replace("src/RarManager.cpp", "void CRarManager::ClearCache(bool force)", """bool CRarManager::StatTurbo(const std::string& archive, const std::string& member, int64_t size)
{
  std::unique_lock<std::recursive_mutex> lock(m_lock);
  auto it = m_turboCollectors.find(archive);
  if (it == m_turboCollectors.end())
    return false;
  auto index = it->second.Finish(true, member, size);
  if (!index)
    return false;
  return rarturbo::KodiVolumeBackend::Matches(index->Extents().front()) &&
         rarturbo::KodiVolumeBackend::Matches(index->Extents().back());
}

void CRarManager::ClearCache(bool force)""")
replace("src/RarFile.cpp", """  kodiLog(ADDON_LOG_DEBUG, "RAR Turbo: Stat begin");
  RARContext* ctx = static_cast<RARContext*>(Open(url));""", """  kodiLog(ADDON_LOG_DEBUG, "RAR Turbo: Stat begin");
  RARContext metadata(url);
  kodi::vfs::CDirEntry item;
  if (CRarManager::Get().GetFileInRar(metadata.GetPath(), metadata.m_pathinrar, item) &&
      !item.IsFolder() &&
      CRarManager::Get().StatTurbo(metadata.GetPath(), metadata.m_pathinrar, item.Size()))
  {
    buffer.SetSize(item.Size());
    buffer.SetIsRegular(true);
    kodiLog(ADDON_LOG_DEBUG, "RAR Turbo: Stat metadata only");
    errno = 0;
    return 0;
  }
  RARContext* ctx = static_cast<RARContext*>(Open(url));""")
print("Experimental indexed reader integrated")
