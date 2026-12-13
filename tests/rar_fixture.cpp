// SPDX-License-Identifier: GPL-2.0-or-later
#include "rar.hpp"
#include "VolumeCollector.h"
#include "KodiVolumeBackend.h"
#include <sys/stat.h>
#include <cassert>
#include <fstream>
#include <iostream>
#include <random>
#include <atomic>
#include <thread>
#include <filesystem>
#include <utime.h>

AddonGlobalInterface* kodi::addon::CPrivateBase::m_interface = nullptr;
void RARTurboObserve(HANDLE, rarturbo::VolumeCollector*);
static std::atomic<size_t> opens{0};
static FILE* AsFile(void* f) { return static_cast<FILE*>(f); }

int main(int argc,char** argv)
{
  assert(argc==4);
  AddonToKodiFuncTable_kodi_filesystem fs{};
  AddonToKodiFuncTable_Addon toKodi{};
  AddonGlobalInterface iface{};
  iface.toKodi=&toKodi;
  toKodi.kodi_filesystem=&fs;
  toKodi.addon_log_msg=[](void*,int,const char*){};
  kodi::addon::CPrivateBase::m_interface=&iface;
  fs.file_exists=[](void*,const char* path,bool){struct stat s{};return stat(path,&s)==0;};
  fs.stat_file=[](void*,const char* path,STAT_STRUCTURE* out){
    struct stat s{};
    if(stat(path,&s)!=0) return false;
    out->size=s.st_size;out->modificationTime=s.st_mtime;
    out->isRegular=S_ISREG(s.st_mode);out->isDirectory=S_ISDIR(s.st_mode);
    return true;
  };
  fs.open_file=[](void*,const char* path,unsigned int)->void*{++opens;return fopen(path,"rb");};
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

  std::ifstream input(argv[2],std::ios::binary);
  assert(input);
  std::vector<uint8_t> expected((std::istreambuf_iterator<char>(input)),{});
  RAROpenArchiveDataEx options{};
  options.ArcName=argv[1];options.OpenMode=RAR_OM_LIST;
  HANDLE h=RAROpenArchiveEx(&options);
  assert(h);
  rarturbo::VolumeCollector collector;
  RARTurboObserve(h,&collector);
  RARHeaderDataEx header{};
  int rc;
  size_t members=0;
  while((rc=RARReadHeaderEx(h,&header))==ERAR_SUCCESS)
  {
    ++members;
    rc=RARProcessFile(h,RAR_SKIP,nullptr,nullptr);
    if(rc!=ERAR_SUCCESS) break;
  }
  RARCloseArchive(h);
  auto idx=collector.Finish(rc==ERAR_END_ARCHIVE && members==1,"movie.bin",expected.size());
  if(std::string(argv[3])=="reject")
  {
    assert(!idx);
    std::cout<<"Unsupported archive rejected\n";
    return 0;
  }
  assert(idx && idx->Extents().size()>1);
  rarturbo::KodiVolumeBackend backend;
  assert(backend.Validate(*idx));
  rarturbo::KodiReader reader(*idx,std::move(backend));
  std::vector<uint8_t> out(expected.size());
  auto before=opens.load();
  assert(reader.Seek(-1,SEEK_END)==int64_t(expected.size()-1));
  assert(reader.Read(out.data(),1)==1 && out[0]==expected.back());
  assert(opens-before==1);
  assert(reader.Seek(0,SEEK_SET)==0);
  assert(reader.Read(out.data(),out.size())==int64_t(out.size()) && out==expected);
  std::mt19937 rng(123);
  for(int i=0;i<1000;++i)
  {
    size_t p=rng()%expected.size(), n=std::min<size_t>(rng()%8192,expected.size()-p);
    assert(reader.Seek(p,SEEK_SET)==int64_t(p));
    assert(reader.Read(out.data(),n)==int64_t(n));
    assert(std::equal(out.begin(),out.begin()+n,expected.begin()+p));
  }
  // Independent handles must maintain separate physical and logical positions.
  auto worker=[&](unsigned seed){
    rarturbo::KodiReader independent(*idx,rarturbo::KodiVolumeBackend{});
    std::mt19937 local(seed);
    std::vector<uint8_t> buffer(4096);
    for(int i=0;i<500;++i)
    {
      size_t p=local()%expected.size(), n=std::min(buffer.size(),expected.size()-p);
      assert(independent.Seek(p,SEEK_SET)==int64_t(p));
      assert(independent.Read(buffer.data(),n)==int64_t(n));
      assert(std::equal(buffer.begin(),buffer.begin()+n,expected.begin()+p));
    }
  };
  std::thread a(worker,11), b(worker,22);
  a.join(); b.join();

  // Temporarily change a fixture volume, never a user archive.
  const auto& last=idx->Extents().back();
  struct stat original{};
  assert(stat(last.volume.c_str(),&original)==0);
  struct utimbuf changed{original.st_atime,original.st_mtime+10};
  assert(utime(last.volume.c_str(),&changed)==0);
  rarturbo::KodiVolumeBackend check;
  assert(!check.Validate(*idx));
  rarturbo::KodiReader stale(*idx,rarturbo::KodiVolumeBackend{});
  assert(stale.Seek(-1,SEEK_END)==int64_t(expected.size()-1));
  assert(stale.Read(out.data(),1)==-1);
  struct utimbuf restored{original.st_atime,original.st_mtime};
  assert(utime(last.volume.c_str(),&restored)==0);
  assert(check.Validate(*idx));
  auto moved=last.volume+".missing";
  std::filesystem::rename(last.volume,moved);
  assert(!check.Validate(*idx));
  rarturbo::KodiReader missing(*idx,rarturbo::KodiVolumeBackend{});
  assert(missing.Seek(-1,SEEK_END)==int64_t(expected.size()-1));
  assert(missing.Read(out.data(),1)==-1);
  std::filesystem::rename(moved,last.volume);
  assert(check.Validate(*idx));
  std::cout<<"Parallel handles, changed and missing volume checks passed\n";
  std::cout<<"Real archive: "<<idx->Extents().size()<<" volumes, full byte match, 1000 seeks, one open for end seek\n";
}
