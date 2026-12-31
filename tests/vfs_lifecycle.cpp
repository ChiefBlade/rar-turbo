// SPDX-License-Identifier: GPL-2.0-or-later
#include "RarFile.h"
#include "RarManager.h"
#include <sys/stat.h>
#include <cassert>
#include <fstream>
#include <iostream>
#include <cstring>
#include <cstdlib>
#include <random>
#include <filesystem>
#include <pthread.h>
#include <atomic>
#include <chrono>
static std::atomic<size_t> opens{0},activated{0},stats{0};
static bool unpack=false, sharing=false;
static int sharedHits=0;
#if __has_include("SharedIndex.h")
#include "SharedIndex.h"
#if __has_include("ArchiveCodec.h")
#include "ArchiveCodec.h"
#endif
#endif
static FILE* AsFile(void* f){return static_cast<FILE*>(f);}
static int run(int argc,char** argv)
{
  assert(argc==4);
  unpack=std::string(argv[3])=="extract";
  AddonToKodiFuncTable_kodi_filesystem fs{};
  AddonToKodiFuncTable_Addon toKodi{};
  AddonGlobalInterface iface{};
  iface.toKodi=&toKodi;
  toKodi.kodi_filesystem=&fs;
  toKodi.addon_log_msg=[](void*,int,const char* msg){if(std::string(msg).find("RAR Turbo: indexed reader active")!=std::string::npos) ++activated; if(std::string(msg).find("shared index restored")!=std::string::npos) ++sharedHits;};
  kodi::addon::CPrivateBase::m_interface=&iface;
  fs.file_exists=[](void*,const char* path,bool){struct stat s{};return stat(path,&s)==0;};
  fs.stat_file=[](void*,const char* path,STAT_STRUCTURE* out){
    ++stats;
    struct stat s{};
    if(stat(path,&s)!=0) return false;
    out->size=s.st_size;out->modificationTime=s.st_mtime;
    out->isRegular=S_ISREG(s.st_mode);out->isDirectory=S_ISDIR(s.st_mode);
    return true;
  };
  fs.open_file=[](void*,const char* path,unsigned int)->void*{++opens;return fopen(path,"rb");};
  fs.open_file_for_write=[](void*,const char* path,bool overwrite)->void*{return fopen(path,overwrite?"wb":"ab");};
  fs.write_file=[](void*,void* f,const void* p,size_t n)->ssize_t{return fwrite(p,1,n,AsFile(f));};
  fs.flush_file=[](void*,void* f){fflush(AsFile(f));};
  fs.rename_file=[](void*,const char* from,const char* to){return std::rename(from,to)==0;};
  fs.delete_file=[](void*,const char* p){return std::remove(p)==0;};
  fs.directory_exists=[](void*,const char* p){return std::filesystem::is_directory(p);};
  fs.create_directory=[](void*,const char* p){return std::filesystem::create_directories(p)||std::filesystem::is_directory(p);};
  fs.remove_directory=[](void*,const char* p){return std::filesystem::remove(p);};
  fs.remove_directory_recursive=[](void*,const char* p){return std::filesystem::remove_all(p)>0;};
  fs.close_file=[](void*,void* f){fclose(AsFile(f));};
  fs.read_file=[](void*,void* f,void* p,size_t n)->ssize_t{
    auto got=fread(p,1,n,AsFile(f));return ferror(AsFile(f))?-1:static_cast<ssize_t>(got);};
  fs.seek_file=[](void*,void* f,int64_t p,int w)->int64_t{
    return fseeko(AsFile(f),p,w)==0?ftello(AsFile(f)):-1;};
  fs.get_file_position=[](void*,void* f)->int64_t{return ftello(AsFile(f));};
  fs.get_file_length=[](void*,void* f)->int64_t{
    struct stat s{};return fstat(fileno(AsFile(f)),&s)==0?s.st_size:-1;};
  fs.io_control_get_seek_possible=[](void*,void*){return true;};
  fs.get_file_chunk_size=[](void*,void*){return 0;};


  AddonToKodiFuncTable_kodi_addon settings{};
  toKodi.kodi_addon=&settings;
  toKodi.free_string=[](void*,char* p){free(p);};
  settings.get_temp_path=[](void*){return strdup("/tmp");};
  settings.get_user_path=[](void*){return strdup("/tmp/rar-fixtures");};
  settings.get_setting_bool=[](void*,const char* key,bool* value){*value=std::string(key)=="rarturbo_enabled" ? !std::getenv("RAR_TURBO_DISABLED") : std::string(key)=="rarturbo_shared" ? sharing : unpack && std::string(key)=="unpack_compressed";return true;};
  settings.get_setting_string=[](void*,const char* key,char** value){
    *value=strdup(std::string(key)=="rarturbo_media" ? "/tmp/rar-fixtures/" :
                  std::string(key)=="rarturbo_folder" ? "/tmp/rar-fixtures/shared/" : "");return true;};

  KODI_ADDON_INSTANCE_INFO info{};
  info.type=ADDON_INSTANCE_VFS;
  info.version="3.0.0";
  KODI_ADDON_INSTANCE_FUNC functions{};
  KodiToAddonFuncTable_VFSEntry api{};
  AddonInstance_VFSEntry vfs{};
  vfs.toAddon=&api;
  KODI_ADDON_INSTANCE_STRUCT instance{};
  instance.info=&info;
  instance.functions=&functions;
  instance.vfs=&vfs;
  CRARFile addon{kodi::addon::IInstanceInfo(&instance)};
  VFSURL url{};
  url.url=argv[1];url.hostname=argv[1];url.filename=std::getenv("RAR_TEST_MEMBER") ? std::getenv("RAR_TEST_MEMBER") : "movie.bin";
  url.domain=url.options=url.username=url.password=url.sharename="";
  url.protocol="rar";url.redacted=argv[1];
  auto h=api.open(&vfs,&url);
  std::cout << "Cold open: " << opens << " opens, " << stats << " stat calls\n";
  if(std::string(argv[3])=="reject")
  {
    assert(!h && activated==0);
    addon.DisconnectAll();
    std::cout<<"VFS compressed archive original setting respected\n";
    return 0;
  }
  const bool probe=std::string(argv[3])=="fallback-probe";
  const bool fallback=unpack || probe || std::string(argv[3])=="fallback";
  assert(h && activated==(fallback?0:1));
  std::ifstream input(argv[2],std::ios::binary);
  assert(input);
  std::vector<uint8_t> expected((std::istreambuf_iterator<char>(input)),{});
  std::vector<uint8_t> out(expected.size());
  assert(api.get_length(&vfs,h)==int64_t(expected.size()));
  assert(api.get_position(&vfs,h)==0);
  assert(api.io_control_get_seek_possible(&vfs,h));
  auto before=opens.load();
  auto statBefore=stats.load();
  if(probe)
  {
    auto position=api.seek(&vfs,h,-1,SEEK_END);
    auto got=api.read(&vfs,h,out.data(),1);
    std::cout<<"Fallback probe: seek="<<position<<" read="<<got<<" byte_match="<<(got==1 && out[0]==expected.back())<<std::endl;
    assert(api.close(&vfs,h));
    addon.DisconnectAll();
    return 0;
  }
#if __has_include("ArchiveCodec.h")
  if(std::string(argv[3])=="multi" || std::string(argv[3])=="hierarchy")
  {
    const bool hierarchy=std::string(argv[3])=="hierarchy";
    assert(api.read(&vfs,h,out.data(),out.size())==int64_t(out.size()) && out==expected);
    assert(api.close(&vfs,h));
    addon.DisconnectAll();
    const auto warmOpens=opens.load();
    h=api.open(&vfs,&url);
    assert(h && opens-warmOpens==1);
    assert(api.seek(&vfs,h,-1,SEEK_END)==int64_t(expected.size()-1));
    assert(api.read(&vfs,h,out.data(),1)==1 && out[0]==expected.back());
    assert(api.close(&vfs,h));
    // All members, including the sidecar, must remain visible after cache restore.
    url.filename=hierarchy?"dir/extra.txt":"extra.txt";
    auto side=api.open(&vfs,&url);
    assert(side);
    const std::string text="second member";
    std::vector<uint8_t> sideBytes(text.size());
    assert(api.get_length(&vfs,side)==int64_t(text.size()));
    assert(api.read(&vfs,side,sideBytes.data(),sideBytes.size())==int64_t(sideBytes.size()));
    assert(std::equal(sideBytes.begin(),sideBytes.end(),text.begin()));
    assert(api.close(&vfs,side));
    // Verify the exact on-disk magic and portable import.
    uint64_t hash=14695981039346656037ULL;
    for(unsigned char c:std::string(argv[1])) {hash^=c;hash*=1099511628211ULL;}
    const auto cache=std::filesystem::path("/tmp/rar-fixtures/rarturbo-index")/
        (std::to_string(hash)+".rti");
    std::ifstream src(cache,std::ios::binary);
    std::string record((std::istreambuf_iterator<char>(src)),{});
    assert(record.compare(0,4,hierarchy?"RTI3":"RTI2")==0);
    if(hierarchy)
    {
      auto parsed=rarturbo::ArchiveCodec::Decode(record,std::filesystem::path(argv[1]).filename().string());
      assert(parsed && parsed->members.size()==4);
      assert(std::any_of(parsed->members.begin(),parsed->members.end(),[](auto& m){return m.directory && m.name=="dir";}));
      assert(std::any_of(parsed->members.begin(),parsed->members.end(),[](auto& m){return m.marker && !m.directory && m.name=="dir/empty.txt";}));
    }
    src.close();
    addon.DisconnectAll();
    const auto id=rarturbo::SharedIndex::Identity(argv[1],"/tmp/rar-fixtures/");
    assert(!id.empty());
    const auto share=std::filesystem::path("/tmp/rar-fixtures/shared");
    std::filesystem::create_directories(share);
    const auto remote=share/rarturbo::SharedIndex::Name(id);
    {std::ofstream dst(remote,std::ios::binary);dst<<"RTS1\n"<<id<<"\n"<<record;assert(dst.good());}
    std::filesystem::remove(cache);
    sharing=true;
    url.filename=hierarchy?"dir/movie.bin":"movie.bin";
    h=api.open(&vfs,&url);
    assert(h && sharedHits==1);
    assert(api.seek(&vfs,h,-1,SEEK_END)==int64_t(expected.size()-1));
    assert(api.read(&vfs,h,out.data(),1)==1 && out[0]==expected.back());
    assert(api.close(&vfs,h));
    addon.DisconnectAll();
    std::cout<<"RTI2 preserved all members, cached read and shared import passed\n";
    return 0;
  }
#endif
  if(!fallback)
  {
    assert(api.seek(&vfs,h,-1,SEEK_END)==int64_t(expected.size()-1));
    assert(api.read(&vfs,h,out.data(),1)==1 && out[0]==expected.back());
    assert(opens-before==1);
    std::cout << "End seek: " << opens-before << " opens, " << stats-statBefore << " stat calls\n";
    assert(api.get_position(&vfs,h)==int64_t(expected.size()));
    assert(api.read(&vfs,h,out.data(),1)==0);
    assert(api.seek(&vfs,h,0,SEEK_SET)==0);
  }
  size_t total=0;
  while(total<out.size()) {
    auto got=api.read(&vfs,h,out.data()+total,std::min<size_t>(65536,out.size()-total));
    assert(got>0 && size_t(got)<=out.size()-total);total+=got;
  }
  assert(out==expected);
  assert(api.close(&vfs,h));
  before=opens.load();statBefore=stats.load();
  h=api.open(&vfs,&url);
  assert(h && activated==(fallback?0:2) && api.get_position(&vfs,h)==0);
  const auto warmStatCount=stats-statBefore;
  std::cout << "Warm open: " << opens-before << " opens, " << warmStatCount << " stat calls\n";
  assert(api.close(&vfs,h));
  if (!fallback)
  {
    STAT_STRUCTURE metadata{};
    const auto statStart=stats.load();
    const auto openStart=opens.load();
    const auto activeStart=activated.load();
    assert(api.stat(&vfs,&url,&metadata)==0);
    assert(metadata.isRegular && metadata.size==expected.size());
    assert(stats-statStart==2 && opens==openStart && activated==activeStart);
    std::cout<<"Warm Stat: 2 metadata calls, no reader activation\n";
  }
  // An existing index must not hide a changed or missing continuation volume.
  // Local fixture changes are restored before subsequent regression runs.
  if (!fallback)
  {
    auto indexPath=std::filesystem::path(argv[1]);
    auto dir=indexPath.parent_path();
    std::filesystem::path continuation;
    const auto name=indexPath.filename().string();
    for (const auto& entry : std::filesystem::directory_iterator(dir))
    {
      const auto candidate=entry.path().filename().string();
      if (entry.path()!=indexPath &&
          ((name=="legacy.rar" && candidate=="legacy.r00") ||
           (name.rfind("stored.part",0)==0 && candidate.rfind("stored.part",0)==0 &&
            entry.path().extension()==".rar")))
      {
        continuation=entry.path();
        break;
      }
    }
    assert(!continuation.empty());
    const auto originalTime=std::filesystem::last_write_time(continuation);
    const auto activeBefore=activated.load();
    std::filesystem::last_write_time(continuation,originalTime-std::chrono::seconds(120));
    auto changed=api.open(&vfs,&url);
    assert(activated==activeBefore);
    if(changed) assert(api.close(&vfs,changed));
    std::filesystem::last_write_time(continuation,originalTime);
    auto moved=continuation;
    moved += ".test-missing";
    std::filesystem::rename(continuation,moved);
    auto missing=api.open(&vfs,&url);
    assert(activated==activeBefore);
    if(missing) assert(api.close(&vfs,missing));
    std::filesystem::rename(moved,continuation);
    auto restored=api.open(&vfs,&url);
    assert(restored && activated==activeBefore+1);
    assert(api.close(&vfs,restored));
    std::cout<<"Warm index changed/missing volume rejection and recovery passed\n";

    // After clearing memory, corrupt the exact cache record for this archive.
    uint64_t hash=14695981039346656037ULL;
    for(unsigned char c:std::string(argv[1])) {hash^=c;hash*=1099511628211ULL;}
    const auto cache=std::filesystem::path("/tmp/rar-fixtures/rarturbo-index")/
        (std::to_string(hash)+".rti");
    assert(std::filesystem::is_regular_file(cache));
    addon.DisconnectAll();
    {
      std::ofstream damaged(cache,std::ios::binary|std::ios::trunc);
      damaged<<"RTI1 damaged cache";
      assert(damaged.good());
    }
    const auto rebuildOpens=opens.load(), rebuildActive=activated.load();
    h=api.open(&vfs,&url);
    assert(h && activated==rebuildActive+1);
    assert(opens-rebuildOpens>1);
    assert(api.seek(&vfs,h,-1,SEEK_END)==int64_t(expected.size()-1));
    assert(api.read(&vfs,h,out.data(),1)==1 && out[0]==expected.back());
    assert(api.close(&vfs,h));
    assert(std::filesystem::file_size(cache)>32);
    std::cout<<"Damaged persistent index rebuilt, end byte matches\n";


    // Drop the manager's RAM cache. The next open must load the on-disk index
    // and avoid opening archive volumes to reconstruct the listing.
    addon.DisconnectAll();
    const auto restoredActive=activated.load();
    const auto restoredOpens=opens.load();
    const auto restoredStats=stats.load();
    h=api.open(&vfs,&url);
    assert(h && activated==restoredActive+1);
    // One local index file open, no archive volume opens before the read.
    assert(opens-restoredOpens==1);
    assert(stats-restoredStats==warmStatCount+2);
    assert(api.get_length(&vfs,h)==int64_t(expected.size()));
    assert(api.seek(&vfs,h,-1,SEEK_END)==int64_t(expected.size()-1));
    assert(api.read(&vfs,h,out.data(),1)==1 && out[0]==expected.back());
    assert(api.close(&vfs,h));
    std::cout<<"Persistent index restored after RAM cache clear, end byte matches\n";

#if __has_include("SharedIndex.h")
    addon.DisconnectAll();
    const auto id=rarturbo::SharedIndex::Identity(argv[1],"/tmp/rar-fixtures/");
    assert(!id.empty());
    const auto share=std::filesystem::path("/tmp/rar-fixtures/shared");
    std::filesystem::create_directories(share);
    const auto remote=share/rarturbo::SharedIndex::Name(id);
    {
      std::ofstream dst(remote,std::ios::binary);
      std::ifstream src(cache,std::ios::binary);
      dst<<"RTS1\n"<<id<<"\n"<<src.rdbuf();
      assert(dst.good());
    }
    std::filesystem::remove(cache);
    sharing=true;
    const auto count=activated.load();
    h=api.open(&vfs,&url);
    assert(h && sharedHits==1 && activated==count+1);
    assert(api.seek(&vfs,h,-1,SEEK_END)==int64_t(expected.size()-1));
    assert(api.read(&vfs,h,out.data(),1)==1 && out[0]==expected.back());
    assert(api.close(&vfs,h));
    assert(std::filesystem::file_size(cache)>32);
    addon.DisconnectAll();
    std::filesystem::remove(cache);
    std::ofstream(remote,std::ios::binary)<<"RTS1\n"<<id<<"\ndamaged";
    h=api.open(&vfs,&url);
    assert(h && sharedHits==1 && activated==count+2);
    assert(api.close(&vfs,h));
    std::cout<<"Shared import and corrupt record fallback passed\n";
#endif
  }
  addon.DisconnectAll();
  if(fallback) std::cout<<"Fallback sequential byte comparison and reopen passed\n";
  else std::cout<<"VFS lifecycle passed: open, seek, read, length, position, EOF, close, reopen\n";
  return 0;
}

int main(int argc,char** argv)
{
  if (!std::getenv("RAR_TEST_SMALL_STACK"))
    return run(argc,argv);
  struct Args { int argc; char** argv; int result; } args{argc,argv,-1};
  pthread_attr_t attr;
  assert(pthread_attr_init(&attr)==0);
  assert(pthread_attr_setstacksize(&attr,512*1024)==0);
  pthread_t thread;
  std::cout << "Running VFS lifecycle with 512 KiB worker stack" << std::endl;
  assert(pthread_create(&thread,&attr,[](void* p)->void* {
    auto& a=*static_cast<Args*>(p);
    a.result=run(a.argc,a.argv);
    return nullptr;
  },&args)==0);
  assert(pthread_attr_destroy(&attr)==0);
  assert(pthread_join(thread,nullptr)==0);
  return args.result;
}
