// SPDX-License-Identifier: GPL-2.0-or-later
#include "../src/RawDirectorySnapshotV1.h"
#include <cassert>
#include <iostream>
using namespace rarturbo;
static VolumeIndex Make(const std::string& parent, size_t count=71)
{
  VolumeIndex i;
  for(size_t n=0;n<count;++n)
    assert(i.Append(parent+"movie."+std::to_string(n),10,100,120,n!=0,n+1!=count,1700000000+n));
  return i;
}
int main()
{
  const std::string parent="smb://user:example@nas/Video/film/";
  const auto i=Make(parent);
  DirectorySnapshot good{parent,true,{}};
  for(const auto& e:i.Extents())
    good.entries.push_back({e.volume.substr(parent.size()),e.volumeSize,e.modified,true});
  good.entries.push_back({"unrelated.nfo",200,1710000000,true});
  std::reverse(good.entries.begin(),good.entries.end());
  assert(BatchValidation::Check(i,good)==BatchResult::Match);
  auto changed=good;
  changed.entries[35].modified++;
  assert(BatchValidation::Check(i,changed)==BatchResult::Mismatch);
  changed=good;changed.entries[35].size++;
  assert(BatchValidation::Check(i,changed)==BatchResult::Mismatch);
  auto uncertain=good;uncertain.completeFreshRaw=false;
  assert(BatchValidation::Check(i,uncertain)==BatchResult::Unavailable);
  uncertain=good;uncertain.parent="smb://nas/Video/film/";
  assert(BatchValidation::Check(i,uncertain)==BatchResult::Unavailable);
  uncertain=good;uncertain.entries.erase(uncertain.entries.begin()+35);
  assert(BatchValidation::Check(i,uncertain)==BatchResult::Unavailable);
  uncertain=good;uncertain.entries[35].regular=false;
  assert(BatchValidation::Check(i,uncertain)==BatchResult::Unavailable);
  uncertain=good;uncertain.entries[35].modified=0;
  assert(BatchValidation::Check(i,uncertain)==BatchResult::Unavailable);
  uncertain=good;uncertain.entries.push_back(uncertain.entries[35]);
  assert(BatchValidation::Check(i,uncertain)==BatchResult::Unavailable);
  uncertain=good;auto upper=uncertain.entries[35];upper.name[0]='M';uncertain.entries.push_back(upper);
  assert(BatchValidation::Check(i,uncertain)==BatchResult::Unavailable);
  uncertain=good;uncertain.entries[35].name[0]='M';
  assert(BatchValidation::Check(i,uncertain)==BatchResult::Unavailable);
  uncertain=good;uncertain.entries[35].name="../movie.1";
  assert(BatchValidation::Check(i,uncertain)==BatchResult::Unavailable);
  assert(BatchValidation::Parent(Make("smb://nas/Video/../film/")).empty());
  assert(BatchValidation::Parent(Make("smb://nas/Video/%2ffilm/")).empty());
  assert(BatchValidation::Parent(Make("/tmp/film/")).empty());
  VolumeIndex mixed;assert(mixed.Append(parent+"movie.0",10,100,120,false,true,1));
  assert(mixed.Append("smb://nas/other/movie.1",10,100,120,true,false,1));
  assert(BatchValidation::Parent(mixed).empty());
  assert(BatchValidation::Parent(Make("smb://user@/share/film/")).empty());
  assert(BatchValidation::Parent(Make("smb://u@v@nas/share/film/")).empty());
  uncertain=good;uncertain.entries.resize(100001);
  assert(BatchValidation::Check(i,uncertain)==BatchResult::Unavailable);
  int snapshots=0, stats=0;
  auto provide=[&](const std::string& path, DirectorySnapshot& out){
    assert(path==parent); ++snapshots; out=good; return true;
  };
  auto full=[&](const VolumeIndex& idx){stats+=idx.Extents().size(); return false;};
  const auto shadow=BatchValidation::Probe(i,provide,full);
  assert(shadow.candidate==BatchResult::Match && !shadow.fullStatValid);
  assert(snapshots==1 && stats==71);
  const auto missing=BatchValidation::Probe(i,[](const std::string&,DirectorySnapshot&){return false;},full);
  assert(missing.candidate==BatchResult::Unavailable && !missing.fullStatValid && stats==142);
  const auto unsupported=BatchValidation::Probe(Make("/tmp/film/"),provide,full);
  assert(unsupported.candidate==BatchResult::Unavailable && snapshots==1 && stats==213);
  DirectorySnapshot raw;
  assert(!ReadRawDirectory(nullptr,parent,raw) && !raw.completeFreshRaw);
  RawDirectoryInterfaceV1 partial{[](const char*,void* ctx,RawDirectoryVisitor cb){
    cb(ctx,"movie.0",120,1700000000,1); return 0;
  }};
  assert(!ReadRawDirectory(&partial,parent,raw) && raw.entries.empty());
  RawDirectoryInterfaceV1 malformed{[](const char*,void* ctx,RawDirectoryVisitor cb){
    cb(ctx,"../movie.0",120,1700000000,1); return 1;
  }};
  assert(!ReadRawDirectory(&malformed,parent,raw));
  RawDirectoryInterfaceV1 complete{[](const char*,void* ctx,RawDirectoryVisitor cb){
    for(int n=0;n<71;++n) {
      const auto name="movie."+std::to_string(n);
      if(!cb(ctx,name.c_str(),120,1700000000+n,1)) return 0;
    }
    return 1;
  }};
  assert(ReadRawDirectory(&complete,parent,raw));
  assert(BatchValidation::Check(i,raw)==BatchResult::Match);
  std::cout << "71 raw metadata entries matched; changed/missing/ambiguous/unsupported cases checked\n";
}
