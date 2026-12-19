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
for name in ("VolumeIndex.h", "VolumeCollector.h", "IndexedReader.h", "KodiVolumeBackend.h", "IndexCodec.h", "SharedIndex.h", "RemoteProtocol.h", "RemoteUdp.h", "RemoteValidation.h", "RemoteValidation.cpp"):
    shutil.copyfile(project / "src" / name, root / "src" / name)
replace("CMakeLists.txt", "                src/RarPassword.cpp)", "                src/RarPassword.cpp\n                src/RemoteValidation.cpp)")
replace("CMakeLists.txt", "set(DEPLIBS unrarxlib ${TINYXML_LIBRARIES})",
        "set(DEPLIBS unrarxlib ${TINYXML_LIBRARIES})\nif(WIN32)\n  list(APPEND DEPLIBS ws2_32 bcrypt)\nendif()")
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

replace("src/RarControl.h", '#include "rar.hpp"', '#include "rar.hpp"\n#include "VolumeCollector.h"\n#include "KodiVolumeBackend.h"\n#include "RemoteValidation.h"\n#include <kodi/AddonBase.h>\n\n// Fixed for this addon process: restart Kodi after changing the setting.\ninline bool TurboEnabled()\n{\n  static const bool enabled = kodi::addon::GetSettingBoolean("rarturbo_enabled", false);\n  return enabled;\n}')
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
  auto index = it->second.Finish(true, member, size);
  if (!index)
    return nullptr;
  rarturbo::KodiVolumeBackend backend;
  const auto mode=rarturbo::ConfiguredRemoteMode();
  const auto remote=rarturbo::RemoteValidate(archive,member,*index);
  const bool valid=rarturbo::ValidateWithRemote(mode,remote,[&]{return backend.Validate(*index);});
  if (mode==rarturbo::RemoteMode::Shadow && remote!=rarturbo::RemoteResult::Unavailable)
  {
    const bool agrees=(remote==rarturbo::RemoteResult::Match)==valid;
    kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: server shadow agrees=%d",agrees?1:0);
    if (!agrees) rarturbo::DisableRemoteAfterDisagreement();
  }
  if (!valid)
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
  auto index = it->second.Finish(true, member, size);
  if (!index)
    return false;
  if (rarturbo::ConfiguredRemoteMode()==rarturbo::RemoteMode::Fast &&
      rarturbo::RemoteValidate(archive,member,*index)==rarturbo::RemoteResult::Match)
    return true;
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
replace("src/RarControl.cpp", '#include "Helpers.h"', '#include "Helpers.h"\n#include "IndexCodec.h"\n#include "SharedIndex.h"\n#include <set>\n#include <mutex>\n#include <chrono>')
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
bool SimpleName(const std::string& name)
{
  return !name.empty() && name!="." && name!=".." &&
      std::all_of(name.begin(),name.end(),[](unsigned char c) {
        return c>=32 && c<127 && c!='/' && c!=92 && c!=':' && c!='?' && c!='#' && c!='%' && c!='@';
      });
}
std::string Parent(const std::string& path)
{
  const auto pos=path.rfind('/');
  return pos==std::string::npos ? std::string{} : path.substr(0,pos+1);
}
std::string ReadIndexBytes(const std::string& path, size_t limit, bool shared=false)
{
  kodi::vfs::CFile file;
  if (path.empty() || !file.OpenFile(path,0))
  {
    if(shared) kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared file open failed");
    return {};
  }
  if(shared) kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared file opened");
  const auto length=file.GetLength();
  if (length<=0 || length>static_cast<int64_t>(limit))
  {
    if(shared) kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared file length invalid");
    return {};
  }
  std::string data(static_cast<size_t>(length),char(0));
  size_t offset=0;
  while (offset<data.size())
  {
    auto n=file.Read(&data[offset],data.size()-offset);
    if (n<=0 || static_cast<size_t>(n)>data.size()-offset)
    {
      if(shared) kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared file read failed");
      return {};
    }
    offset+=static_cast<size_t>(n);
  }
  if(shared) kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared file read complete");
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
bool RestoreListing(const std::string& archive, const std::string& data,
                    std::vector<RARHeaderDataEx>& list, rarturbo::VolumeCollector& collector, bool shared=false)
{
  const auto parent=Parent(archive);
  auto record=rarturbo::IndexCodec::Decode(data,archive.substr(parent.size()));
  if (!record || !SimpleName(record->member))
  {
    if(shared) kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared payload decode failed");
    return false;
  }
  RARHeaderDataEx header{};
  if (record->member.size()>=ASIZE(header.FileName) || record->member.size()>=ASIZE(header.FileNameW))
    return false;
  rarturbo::VolumeCollector candidate;
  const auto& extents=record->index.Extents();
  const bool remoteMatch=rarturbo::ConfiguredRemoteMode()==rarturbo::RemoteMode::Fast &&
      rarturbo::RemoteValidateRecord(archive,data)==rarturbo::RemoteResult::Match;
  for(size_t i=0;i<extents.size();++i)
  {
    const auto& e=extents[i];
    if (!SimpleName(e.volume)) return false;
    auto full=e;
    full.volume=parent+e.volume;
    // Listing needs only endpoint metadata; OpenTurbo checks every extent.
    if (!remoteMatch && (i==0 || i+1==extents.size()) && !rarturbo::KodiVolumeBackend::Matches(full))
    {
      if(shared) kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared endpoint metadata mismatch");
      return false;
    }
    candidate.Observe({full.volume,record->member,e.physical,e.length,e.volumeSize,
                       record->index.Size(),i!=0,i+1<extents.size(),true,e.modified});
  }
  if (!candidate.Finish(true,record->member,record->index.Size())) return false;
  std::copy(record->member.begin(),record->member.end(),header.FileName);
  std::copy(record->member.begin(),record->member.end(),header.FileNameW);
  const auto size=static_cast<uint64_t>(record->index.Size());
  header.UnpSize=static_cast<unsigned int>(size);
  header.UnpSizeHigh=static_cast<unsigned int>(size>>32);
  header.Method=0x30;
  list.push_back(header);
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
  using Stage=rarturbo::SharedIndex::Stage;
  const auto diagnostic=[](Stage stage)
  {
    switch(stage)
    {
      case Stage::IdentityRejected: kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared media identity rejected"); break;
      case Stage::FolderRejected: kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared folder rejected"); break;
      case Stage::DefaultRead: kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared read using Kodi authentication"); break;
      case Stage::ReusedLogin: kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared retry using same-host source login"); break;
      case Stage::ExplicitLogin: kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared read using configured login"); break;
      case Stage::CredentialsRejected: kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared login settings invalid"); break;
      case Stage::NoBytes: kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared no readable bytes"); break;
      case Stage::HeaderRejected: kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared RTS header rejected"); break;
      case Stage::PayloadReady: kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared RTS header accepted"); break;
    }
  };
  const auto reader=[](const std::string& path,size_t limit){return ReadIndexBytes(path,limit,true);};
  const auto sharedStart=std::chrono::steady_clock::now();
  const auto data=rarturbo::SharedIndex::Fetch(true,archive,
      kodi::addon::GetSettingString("rarturbo_media"),
      kodi::addon::GetSettingString("rarturbo_folder"),reader,diagnostic,
      kodi::addon::GetSettingBoolean("rarturbo_reuse_login",true),
      kodi::addon::GetSettingString("rarturbo_share_user"),
      kodi::addon::GetSettingString("rarturbo_share_password"));
  const auto fetched=std::chrono::steady_clock::now();
  if (data.empty() || !RestoreListing(archive,data,list,collector,true))
  {
    kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared index unavailable or invalid");
    return false;
  }
  const auto restored=std::chrono::steady_clock::now();
  WriteLocalIndex(path,data);
  const auto saved=std::chrono::steady_clock::now();
  const auto us=[](auto a,auto b){return static_cast<long long>(std::chrono::duration_cast<std::chrono::microseconds>(b-a).count());};
  kodiLog(ADDON_LOG_DEBUG,"RAR Turbo: shared timings fetch_us=%lld restore_us=%lld local_save_us=%lld",us(sharedStart,fetched),us(fetched,restored),us(restored,saved));
  kodiLog(ADDON_LOG_INFO,"RAR Turbo: shared index restored");
  return true;
}
void SaveTurboListing(const std::string& archive,const std::vector<RARHeaderDataEx>& list,
                      const rarturbo::VolumeCollector& collector)
{
  if (list.size()!=1) return;
  const auto& h=list.front();
  if (h.Method!=0x30 || h.Flags & RHDF_DIRECTORY) return;
  char member[MAX_PATH_LENGTH]={};
  WideToUtf(h.FileNameW,member,sizeof(member));
  if (!SimpleName(member)) return;
  const auto size=static_cast<int64_t>((uint64_t(h.UnpSizeHigh)<<32)|h.UnpSize);
  const auto index=collector.Finish(true,member,size);
  if (!index) return;
  const auto parent=Parent(archive);
  rarturbo::IndexRecord record{archive.substr(parent.size()),member,{}};
  const auto& extents=index->Extents();
  for(size_t i=0;i<extents.size();++i)
  {
    const auto& e=extents[i];
    if (Parent(e.volume)!=parent) return;
    const auto name=e.volume.substr(parent.size());
    if (!SimpleName(name) || !record.index.Append(name,e.physical,e.length,e.volumeSize,
                      i!=0,i+1<extents.size(),e.modified)) return;
  }
  auto data=rarturbo::IndexCodec::Encode(record);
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
        <setting id="rarturbo_reuse_login" type="boolean" label="30038" help="30039">
          <default>true</default><control type="toggle"/>
        </setting>
        <setting id="rarturbo_share_user" type="string" label="30040" help="30042">
          <default></default><constraints><allowempty>true</allowempty></constraints>
          <control type="edit" format="string"><heading>30040</heading></control>
        </setting>
        <setting id="rarturbo_share_password" type="string" label="30041" help="30042">
          <default></default><constraints><allowempty>true</allowempty></constraints>
          <control type="edit" format="string"><heading>30041</heading><hidden>true</hidden></control>
        </setting>
      </group>
    </category>
    <category id="server" label="30043">
      <group id="1">
        <setting id="rarturbo_server_enabled" type="boolean" label="30044" help="30045">
          <default>false</default><control type="toggle"/>
        </setting>
        <setting id="rarturbo_server_shadow" type="boolean" label="30046" help="30047">
          <default>true</default><control type="toggle"/>
        </setting>
        <setting id="rarturbo_server_ip" type="string" label="30048" help="30049">
          <default></default><constraints><allowempty>true</allowempty></constraints>
          <control type="edit" format="string"><heading>30048</heading></control>
        </setting>
        <setting id="rarturbo_server_token" type="string" label="30050" help="30051">
          <default></default><constraints><allowempty>true</allowempty></constraints>
          <control type="edit" format="string"><heading>30050</heading><hidden>true</hidden></control>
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
        "Use a trusted read-only share, e.g. smb://server/index/. One folder per media tree. Omit credentials in this path.",
        "Reuse source SMB login on same server",
        "Retry with the media URL login only when the configured SMB host matches exactly. Otherwise use Kodi or separate login.",
        "Shared SMB username (optional)",
        "Shared SMB password (optional)",
        "Leave blank for Kodi authentication. Separate login overrides the automatic retry. Kodi stores add-on settings locally; a hidden field is not encryption.",
    ), 30031):
        f.write(f'\nmsgctxt "#{label}"\nmsgid "{message}"\nmsgstr ""\n')

# Release help text: preserve all existing setting IDs and defaults.
import runpy
runpy.run_path(str(Path(__file__).with_name("turbo-help.py")))["update"](root/"vfs.rar/resources")

