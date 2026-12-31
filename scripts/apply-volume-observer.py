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
for name in ("VolumeIndex.h", "VolumeCollector.h", "IndexedReader.h", "KodiVolumeBackend.h", "IndexCodec.h", "SharedIndex.h", "ArchiveCodec.h"):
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
      WideToUtf(hd->FileName, member, ASIZE(member));
      std::string memberName(member);
      std::replace(memberName.begin(), memberName.end(), char(92), char(47));
      const bool macStored20 = arc.Format == RARFMT15 && hd->HostOS == HOST_MACOS &&
          hd->UnpVer == 20 && hd->Method == 0 && !hd->LargeFile;
      const bool eligible = arc.Volume && !arc.Solid && !arc.Encrypted &&
          !arc.BrokenHeader && !arc.SFXSize &&
          (arc.Format == RARFMT15 || arc.Format == RARFMT50) &&
          hd->Method == 0 && !hd->Encrypted && !hd->Solid &&
          (!hd->Dir || (hd->PackSize==0 && hd->UnpSize==0)) &&
          (!hd->UnknownUnpSize || (macStored20 && hd->SplitBefore)) &&
          hd->RedirType == FSREDIR_NONE &&
          (hd->PackSize > 0 || (hd->PackSize==0 && hd->UnpSize==0 &&
            !hd->SplitBefore && !hd->SplitAfter && !hd->UnknownUnpSize)) &&
          arc.NextBlockPos >= hd->PackSize;
      kodi::vfs::FileStatus status;
      const bool identified = eligible && WideToUtfSize(hd->FileName)<=ASIZE(member) &&
          kodi::vfs::StatFile(volume, status) &&
          status.GetSize() == static_cast<uint64_t>(arc.FileLength()) &&
          status.GetModificationTime() > 0;
      Data->TurboCollector->Observe({volume, memberName,
          eligible ? arc.NextBlockPos - hd->PackSize : -1,
          hd->PackSize, arc.FileLength(), hd->UnpSize,
          hd->SplitBefore, hd->SplitAfter, identified,
          identified ? static_cast<int64_t>(status.GetModificationTime()) : 0,
          arc.Format == RARFMT15 && hd->Method == 0 &&
          ((hd->HostOS == HOST_WIN32 && (hd->UnpVer == 29 || hd->UnpVer == 20)) ||
           (hd->HostOS == HOST_UNIX && hd->UnpVer == 20)),
          macStored20, hd->UnknownUnpSize, hd->Dir});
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

replace("src/RarControl.h", '#include "rar.hpp"', '#include "rar.hpp"\n#include "VolumeCollector.h"\n#include "KodiVolumeBackend.h"\n#include <kodi/AddonBase.h>\n\n// Fixed for this addon process: restart Kodi after changing the setting.\ninline bool TurboEnabled()\n{\n  static const bool enabled = kodi::addon::GetSettingBoolean("rarturbo_enabled", false);\n  return enabled;\n}')
replace("src/RarControl.h", "bool ArchiveList(std::vector<RARHeaderDataEx>& list);", """bool ArchiveList(std::vector<RARHeaderDataEx>& list);
  rarturbo::VolumeCollector m_turboCollector;
  static void InvalidateTurboIndex(const std::string& archive);""")
replace("src/RarControl.h", "  bool m_seekable = true;", """  bool m_seekable = true;
  std::unique_ptr<rarturbo::KodiReader> m_turboReader;""")
replace("src/RarControl.cpp", "bool CRARControl::ArchiveList", """void RARTurboObserve(HANDLE handle, rarturbo::VolumeCollector* collector);

bool CRARControl::ArchiveList""")
replace("src/RarControl.cpp", "    archiveData.OpenMode = RAR_OM_LIST;", """    m_turboCollector = rarturbo::VolumeCollector{};
    archiveData.OpenMode = RAR_OM_LIST;""")
replace("src/RarControl.cpp", "    std::string currentPw = m_password;\n\n    needPassword = archiveData.Flags && ROADF_ENCHEADERS;\n    if (needPassword)", """    if (TurboEnabled()) RARTurboObserve(archive, &m_turboCollector);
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
  if (!TurboEnabled()) return nullptr;
  auto it = m_turboCollectors.find(archive);
  if (it == m_turboCollectors.end())
    return nullptr;
  auto index = it->second.FinishMember(true, member, size);
  if (!index)
    return nullptr;
  rarturbo::KodiVolumeBackend backend;
  if (!backend.Validate(*index))
  {
    // Drop stale metadata as well as the persistent record. Do not retain
    // a fabricated header list for the original fallback on later opens.
    CRARControl::InvalidateTurboIndex(archive);
    m_turboCollectors.erase(it);
    auto cached=m_ExFiles.find(archive);
    if (cached!=m_ExFiles.end() && cached->second.second.empty())
      m_ExFiles.erase(cached);
    return nullptr;
  }
  return std::unique_ptr<rarturbo::KodiReader>(
      new rarturbo::KodiReader(*index, std::move(backend),
          kodi::addon::GetSettingBoolean("rarturbo_read_ahead", false) ? 128*1024 : 0));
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
  if (!TurboEnabled()) return false;
  auto it = m_turboCollectors.find(archive);
  if (it == m_turboCollectors.end())
    return false;
  auto index = it->second.FinishMember(true, member, size);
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
  if (TurboEnabled() && CRarManager::Get().GetFileInRar(metadata.GetPath(), metadata.m_pathinrar, item) &&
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
# Persist only simple single-member stored archives. Keep credentials out of
# the record: all volume names are relative to the currently requested parent.
replace("src/RarControl.cpp", '#include "Helpers.h"', '#include "Helpers.h"\n#include "IndexCodec.h"\n#include "SharedIndex.h"\n#include "ArchiveCodec.h"\n#include <iterator>\n#include <set>\n#include <mutex>')
replace("src/RarControl.cpp", "bool CRARControl::ArchiveList(std::vector<RARHeaderDataEx>& list)\n{", """namespace
{
std::string TurboCachePath(const std::string& archive)
{
  uint64_t hash=14695981039346656037ULL;
  for (unsigned char c:archive) { hash^=c; hash*=1099511628211ULL; }
  const auto dir=kodi::addon::GetUserPath("/rarturbo-index");
  if (dir.empty() || (!kodi::vfs::DirectoryExists(dir) && !kodi::vfs::CreateDirectory(dir)))
    return {};
  return dir+"/"+std::to_string(hash)+".rti";
}
std::string Parent(const std::string& path)
{
  const auto pos=path.rfind('/');
  return pos==std::string::npos ? std::string{} : path.substr(0,pos+1);
}
std::string ReadIndexBytes(const std::string& path, size_t limit)
{
  kodi::vfs::CFile file;
  if (path.empty() || !file.OpenFile(path,0)) return {};
  const auto length=file.GetLength();
  if (length<=0 || length>static_cast<int64_t>(limit)) return {};
  std::string data(static_cast<size_t>(length),char(0));
  size_t offset=0;
  while (offset<data.size())
  {
    auto n=file.Read(&data[offset],data.size()-offset);
    if (n<=0 || static_cast<size_t>(n)>data.size()-offset) return {};
    offset+=static_cast<size_t>(n);
  }
  return data;
}
void WriteLocalIndex(const std::string& path,const std::string& data)
{
  if (path.empty() || data.empty()) return;
  // Local profile cache: write a staging file before publishing.
  // Cache operations run under the manager lock. A failed publish is harmless.
  const auto temporary=path+".tmp";
  kodi::vfs::CFile file;
  if (!file.OpenFileForWrite(temporary,true)) return;
  const bool complete=file.Write(data.data(),data.size())==static_cast<ssize_t>(data.size());
  file.Close();
  if (complete && kodi::vfs::RenameFile(temporary,path))
    kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: persistent index saved");
  else
    kodi::vfs::DeleteFile(temporary);
}
bool MakeTurboHeader(const std::string& member, int64_t size, RARHeaderDataEx& header, bool directory=false)
{
  if (!rarturbo::SafeMemberPath(member) || size<0 || (directory && size!=0) ||
      member.size()>=ASIZE(header.FileName) || member.size()>=ASIZE(header.FileNameW))
    return false;
  if (!UtfToWide(member.c_str(),header.FileNameW,ASIZE(header.FileNameW))) return false;
  std::vector<char> roundtrip(member.size()+1);
  WideToUtf(header.FileNameW,roundtrip.data(),roundtrip.size());
  if (member!=roundtrip.data()) return false;
  std::copy(member.begin(),member.end(),header.FileName);
  const auto n=static_cast<uint64_t>(size);
  header.UnpSize=static_cast<unsigned int>(n);
  header.UnpSizeHigh=static_cast<unsigned int>(n>>32);
  header.Method=0x30;
  if(directory) { header.Flags=RHDF_DIRECTORY; header.FileAttr=16; }
  return true;
}
bool RestoreListing(const std::string& archive, const std::string& data,
                    std::vector<RARHeaderDataEx>& list, rarturbo::VolumeCollector& collector)
{
  const auto parent=Parent(archive);
  const auto base=archive.substr(parent.size());
  std::vector<rarturbo::MemberIndex> members;
  const bool multi=data.compare(0,4,"RTI2")==0 || data.compare(0,4,"RTI3")==0;
  if (multi)
  {
    auto record=rarturbo::ArchiveCodec::Decode(data,base);
    if (!record) return false;
    members=std::move(record->members);
  }
  else
  {
    auto record=rarturbo::IndexCodec::Decode(data,base);
    if (!record) return false;
    members.push_back({record->member,std::move(record->index)});
  }
  rarturbo::VolumeCollector candidate;
  std::vector<RARHeaderDataEx> restored;
  std::set<std::string> checked;
  for (const auto& m:members)
  {
    RARHeaderDataEx header{};
    if (!MakeTurboHeader(m.name,m.index.Size(),header,m.directory)) return false;
    const auto extents=m.marker?std::vector<rarturbo::Extent>{*m.marker}:m.index.Extents();
    for(size_t i=0;i<extents.size();++i)
    {
      const auto& e=extents[i];
      if (!rarturbo::SafeUTF8Name(e.volume,true)) return false;
      auto full=e;
      full.volume=parent+e.volume;
      // RTI2 preserves multiple members, so validate all unique volumes
      // before restoring any cached directory entry. RTI1 retains endpoint
      // validation and OpenTurbo still checks every extent.
      if ((multi || i==0 || i+1==extents.size()) &&
          checked.insert(full.volume).second && !rarturbo::KodiVolumeBackend::Matches(full)) return false;
      candidate.Observe({full.volume,m.name,e.physical,e.length,e.volumeSize,
                         m.index.Size(),i!=0,i+1<extents.size(),true,e.modified,false,false,false,m.directory});
    }
    restored.push_back(header);
  }
  const auto complete=candidate.Members(true);
  if (complete.size()!=members.size()) return false;
  candidate.AuthorizeCompleteListing();
  for (const auto& m:members)
    if (!m.marker && !candidate.FinishMember(true,m.name,m.index.Size())) return false;
  list=std::move(restored);
  collector=std::move(candidate);
  return true;
}
// After a stale middle volume, insist on
// native discovery before retrying any shared record for this archive.
std::mutex rejectionLock;
std::set<size_t> rejectedShared;
bool Rejected(const std::string& archive,int change=0)
{
  const auto key=std::hash<std::string>{}(archive);
  std::lock_guard<std::mutex> guard(rejectionLock);
  if (change<0) rejectedShared.erase(key);
  if (change>0) rejectedShared.insert(key);
  return rejectedShared.count(key)!=0;
}
bool LoadTurboListing(const std::string& archive, std::vector<RARHeaderDataEx>& list,
                      rarturbo::VolumeCollector& collector)
{
  if (!list.empty()) return false;
  const auto path=TurboCachePath(archive);
  if (Rejected(archive)) return false;
  if (RestoreListing(archive,ReadIndexBytes(path,rarturbo::IndexCodec::MaxBytes),list,collector))
  {
    kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: persistent index restored");
    return true;
  }
  if (!kodi::addon::GetSettingBoolean("rarturbo_shared",false)) return false;
  const auto data=rarturbo::SharedIndex::Fetch(true,archive,
      kodi::addon::GetSettingString("rarturbo_media"),
      kodi::addon::GetSettingString("rarturbo_folder"),ReadIndexBytes);
  if (!RestoreListing(archive,data,list,collector))
  {
    kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared index unavailable or invalid");
    return false;
  }
  WriteLocalIndex(path,data);
  kodiLog(ADDON_LOG_INFO,"RAR Turbo: shared index restored");
  return true;
}
void SaveTurboListing(const std::string& archive,const std::vector<RARHeaderDataEx>& list,
                      rarturbo::VolumeCollector& collector)
{
  auto members=collector.Members(true);
  if (members.empty() || members.size()!=list.size()) return;
  const auto parent=Parent(archive);
  rarturbo::ArchiveRecord record{archive.substr(parent.size()),{}};
  for (size_t j=0;j<members.size();++j)
  {
    const auto& h=list[j];
    const auto& m=members[j];
    const bool directory=(h.Flags & RHDF_DIRECTORY) || (h.FileAttr & (h.HostOS==3 ? 0x0040000 : 16));
    if (h.Method!=0x30 || h.Flags & (RHDF_ENCRYPTED|RHDF_SOLID) ||
        h.RedirType!=FSREDIR_NONE || directory!=m.directory) return;
    if (std::find(std::begin(h.FileNameW),std::end(h.FileNameW),wchar_t(0))==std::end(h.FileNameW))
      return;
    char member[MAX_PATH_LENGTH]={};
    if (WideToUtfSize(h.FileNameW)>sizeof(member)) return;
    WideToUtf(h.FileNameW,member,sizeof(member));
    const auto size=static_cast<int64_t>((uint64_t(h.UnpSizeHigh)<<32)|h.UnpSize);
    std::string normalized(member);
    std::replace(normalized.begin(),normalized.end(),char(92),char(47));
    if (m.name!=normalized || m.index.Size()!=size || !rarturbo::SafeMemberPath(m.name)) return;
    RARHeaderDataEx roundtrip{};
    if (!MakeTurboHeader(m.name,size,roundtrip,m.directory)) return;
    rarturbo::MemberIndex relative{m.name,rarturbo::VolumeIndex(true)};
    const auto extents=m.marker?std::vector<rarturbo::Extent>{*m.marker}:m.index.Extents();
    for(size_t i=0;i<extents.size();++i)
    {
      const auto& e=extents[i];
      if (Parent(e.volume)!=parent) return;
      const auto name=e.volume.substr(parent.size());
      if (!rarturbo::SafeUTF8Name(name,true)) return;
      if (m.marker)
      {
        relative.marker=e;
        relative.marker->volume=name;
        relative.directory=m.directory;
      }
      else if (!relative.index.Append(name,e.physical,e.length,e.volumeSize,
                        i!=0,i+1<extents.size(),e.modified)) return;
    }
    record.members.push_back(std::move(relative));
  }
  std::string data;
  if (record.members.size()==1 && !rarturbo::ArchiveCodec::Hierarchical(record))
  {
    const auto& m=record.members.front();
    data=rarturbo::IndexCodec::Encode({record.archive,m.name,m.index});
  }
  else
  {
    data=rarturbo::ArchiveCodec::Encode(record);
    if (!data.empty()) collector.AuthorizeCompleteListing();
  }
  const auto path=TurboCachePath(archive);
  if (data.empty() || path.empty()) return;
  WriteLocalIndex(path,data);
  Rejected(archive,-1);
}
}

void CRARControl::InvalidateTurboIndex(const std::string& archive)
{
  const auto path=TurboCachePath(archive);
  if (!path.empty()) kodi::vfs::DeleteFile(path);
  Rejected(archive,1);
}

bool CRARControl::ArchiveList(std::vector<RARHeaderDataEx>& list)
{
  if (TurboEnabled() && LoadTurboListing(m_path,list,m_turboCollector))
    return true;""")
replace("src/RarControl.cpp", "    ret = true;\n    break;\n  }\n  return ret;", """    ret = true;
    break;
  }
  if (ret && TurboEnabled())
    SaveTurboListing(m_path,list,m_turboCollector);
  return ret;""")
replace("vfs.rar/resources/settings.xml", '      <group id="1">\n        <setting id="unpack_compressed"', '''      <group id="1">
        <setting id="rarturbo_enabled" type="boolean" label="30027" help="30028">
          <default>false</default>
          <control type="toggle"/>
        </setting>
        <setting id="rarturbo_read_ahead" type="boolean" label="30029" help="30030">
          <default>false</default>
          <control type="toggle"/>
        </setting>
        <setting id="unpack_compressed"''')
p = root / "vfs.rar/resources/language/resource.language.en_gb/strings.po"
with p.open("a", encoding="utf-8") as f:
    f.write('\nmsgctxt "#30027"\nmsgid "Enable RAR Turbo (restart required)"\nmsgstr ""\n\nmsgctxt "#30028"\nmsgid "Use the experimental indexed reader. Restart Kodi after changing this setting."\nmsgstr ""\n\nmsgctxt "#30029"\nmsgid "Experimental read-ahead"\nmsgstr ""\n\nmsgctxt "#30030"\nmsgid "Buffer up to 128 KiB for small sequential reads within one volume. Test performance before enabling."\nmsgstr ""\n')
print("Experimental indexed reader integrated")

# Upstream debug/error arguments can contain complete authenticated URLs.
# Drop path arguments at the call site, including direct stderr output.
import re
replace("src/Helpers.h", "vsprintf(buffer, format, args);",
        "vsnprintf(buffer, sizeof(buffer), format, args);")
replace("src/Helpers.h", "kodi::Log(logLevel, buffer);",
        'kodi::Log(logLevel, "%s", buffer);')
def safe_log(match):
    level, fmt, args = match.groups()
    if "%s" not in fmt:
        return match.group()
    if fmt.count("%s") == 1 and args.strip().startswith(", __func__"):
        return match.group()
    # Retain the operation and diagnostic only, never runtime strings.
    operation = '__func__' in args and '::%s: ' in fmt
    prefix, _, detail = fmt.partition('::%s: ')
    detail = (detail if operation else fmt.split('::%s: ')[-1]).split('%')[0].rstrip(" :'(")
    if detail == 'Next volume is':
        return ""
    if detail == 'List file from':
        detail = 'Archive entry listed'
    detail = re.sub(r" (on|with|at)$", "", detail)
    detail = {"Request file": "Requested file missing", "Next volume": "Next volume missing",
              "CRC check": "CRC check failed"}.get(detail, detail)
    if not detail:
        raise RuntimeError("Missing safe diagnostic")
    if operation:
        return f'kodiLog({level}, "{prefix}::%s: {detail}", __func__);'
    return f'kodiLog({level}, "{detail}");'

calls = re.compile(r'kodiLog\((ADDON_LOG_\w+),\s*"([^"]*)"([^;]*?)\);')
for path in (root / "src").glob("Rar*.cpp"):
    source = path.read_text()
    source = re.sub(r'^fprintf\(stderr, .*strRarPath.*;\n', '', source, flags=re.M)
    source = calls.sub(safe_log, source)
    if 'fprintf(stderr' in source or source.count('kodiLog(') != len(calls.findall(source)):
        raise RuntimeError(f"Unreviewed logging in {path.name}")
    for level, fmt, args in calls.findall(source):
        if '%s' in fmt and (fmt.count('%s') != 1 or not args.strip().startswith(', __func__')):
            raise RuntimeError(f"Unreviewed string in {path.name}")
    path.write_text(source)

replace("vfs.rar/resources/settings.xml", '    <category id="passwords"', '''    <category id="shared" label="30031">
      <group id="1">
        <setting id="rarturbo_shared" type="boolean" label="30032" help="30035">
          <default>false</default><control type="toggle"/>
        </setting>
        <setting id="rarturbo_media" type="string" label="30033" help="30036">
          <default></default><constraints><allowempty>true</allowempty></constraints>
          <control type="edit" format="string"><heading>30033</heading></control>
        </setting>
        <setting id="rarturbo_folder" type="string" label="30034" help="30037">
          <default></default><constraints><allowempty>true</allowempty></constraints>
          <control type="edit" format="string"><heading>30034</heading></control>
        </setting>
      </group>
    </category>
    <category id="passwords"''')
with (root/"vfs.rar/resources/language/resource.language.en_gb/strings.po").open("a") as f:
    for label, message in enumerate((
        "Shared index",
        "Read shared indexes (experimental)",
        "Media root",
        "Shared index folder",
        "Requires RAR Turbo. Read only on a local cache miss. Restart Kodi after changes.",
        "Map a media tree, e.g. smb://server/ or smb://server/movies/. Omit credentials.",
        "Use a trusted read-only share, e.g. smb://server/index/. One folder per media tree.",
    ), 30031):
        f.write(f'\nmsgctxt "#{label}"\nmsgid "{message}"\nmsgstr ""\n')

# Use an explicit 64-bit variadic argument on LLP64 (Windows) and LP64.
for msg, args, corrected in (
    ("Started seek to position %li with whence %i", "iFilePosition, iWhence", "static_cast<long long>(iFilePosition), iWhence"),
    ("Seek to end size %li", "iFilePosition, ctx->m_size", "static_cast<long long>(iFilePosition)"),
    ("Seek position %li higher as file position %li", "iFilePosition, ctx->m_size", "static_cast<long long>(iFilePosition), static_cast<long long>(ctx->m_size)"),
    ("Seek on enrypted package with corrected size to %li and rest process with %li", "iFilePosition, iFilePositionRest", "static_cast<long long>(iFilePosition), static_cast<long long>(iFilePositionRest)"),
    ("Seek by buffered file position to %li", "iFilePosition, ctx->m_fileposition", "static_cast<long long>(iFilePosition)"),
):
    replace("src/RarFile.cpp", msg+'", __func__, '+args, msg.replace("%li","%lld")+'", __func__, '+corrected)
