// SPDX-License-Identifier: GPL-2.0-or-later
#include "../src/ArchiveCodec.h"
#include <cassert>
#include <fstream>
#include <iostream>
using namespace rarturbo;

static MemberIndex member(const std::string& name, const std::string& first,
                          int64_t offset, int64_t length)
{
  MemberIndex m{name,VolumeIndex(true)};
  assert(m.index.Append(first,offset,length,1000,false,false,123));
  return m;
}
int main(int argc,char** argv)
{
  auto a=member("intro.srt","a.rar",20,50);
  MemberIndex b{"G\xc3\xb6ta.bin",VolumeIndex(true)};
  assert(b.index.Append("a.rar",100,700,1000,false,true,123));
  assert(b.index.Append("a.r00",30,300,1000,true,false,124));
  MemberIndex c{"outro.srt",VolumeIndex(true)};
  assert(c.index.Append("a.r00",360,20,1000,false,false,124));
  ArchiveRecord record{"a.rar",{a,b,c}};
  auto bytes=ArchiveCodec::Encode(record);
  assert(!bytes.empty());
  assert(!IndexCodec::Decode(bytes,"a.rar")); // older RTI1 readers fail closed
  const auto decoded=ArchiveCodec::Decode(bytes,"a.rar");
  assert(decoded && decoded->members.size()==3);
  assert(decoded->members[0].name=="intro.srt");
  assert(decoded->members[1].name==b.name && decoded->members[1].index.Size()==1000);
  assert(decoded->members[2].index.Extents().front().physical==360);
  assert(decoded->members[0].index.Locate(49)->physical==20);
  assert(!ArchiveCodec::Decode(bytes,"wrong.rar"));
  bytes.back()^=1;
  assert(!ArchiveCodec::Decode(bytes,"a.rar"));
  auto bad=record; bad.members[1].name="intro.srt"; assert(ArchiveCodec::Encode(bad).empty());
  bad=record; bad.members[1].name="../bad"; assert(ArchiveCodec::Encode(bad).empty());
  bad=record; bad.members[1].name="x\xc0\xbf"; assert(ArchiveCodec::Encode(bad).empty());
  bad=record; bad.members[0]=member("intro.srt","a.rar",90,50); assert(ArchiveCodec::Encode(bad).empty());
  bad=record; bad.members[2]=member("outro.srt","a.rar",850,10); assert(ArchiveCodec::Encode(bad).empty());
  bad=record; bad.members[2]=member("outro.srt","a.r00",360,20); assert(ArchiveCodec::Encode(bad).empty()); // different mtime
  assert(!SafeUTF8Name("name|options"));
  assert(SafeUTF8Name("G\xc3\xb6ta.bin"));
  assert(!SafeUTF8Name("G\xc3\xb6ta.bin",true));
  VolumeCollector collector;
  auto observe=[&](VolumeCollector& vc) {
    for(const auto& m:record.members)
    {
      const auto& ext=m.index.Extents();
      for(size_t j=0;j<ext.size();++j)
      {
        const auto& e=ext[j];
        vc.Observe({e.volume,m.name,e.physical,e.length,e.volumeSize,m.index.Size(),
                    j!=0,j+1<ext.size(),true,e.modified});
      }
    }
  };
  observe(collector);
  assert(collector.Members(true).size()==3);
  assert(!collector.Finish(true,b.name,1000));
  assert(!collector.FinishMember(true,b.name,1000));
  collector.AuthorizeCompleteListing();
  assert(collector.FinishMember(true,b.name,1000));
  assert(collector.FinishMember(true,a.name,50));
  assert(!collector.FinishMember(true,b.name,999));
  collector.Observe({"a.r00","intro.srt",400,5,1000,5,false,false,true,124});
  assert(collector.Members(true).empty());
  assert(!collector.FinishMember(true,b.name,1000));
  VolumeCollector unsupported;
  observe(unsupported);
  unsupported.Observe({"a.r00","compressed.bin",400,5,1000,10,false,false,false,124});
  unsupported.AuthorizeCompleteListing();
  assert(!unsupported.FinishMember(true,b.name,1000));
  if(argc==2)
  {
    std::ofstream out(argv[1],std::ios::binary);
    out<<ArchiveCodec::Encode(record);
    assert(out.good());
  }
  std::cout<<"RTI2 complete multi-member codec and fallback tests passed\n";
}
