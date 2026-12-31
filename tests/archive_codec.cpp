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
  // Explicit directory and empty file markers, and nested split member.
  auto nested=record;
  nested.members[0].name="Subs/intro.srt";
  nested.members[1].name="Video/Göta.bin";
  nested.members.push_back({"Video",VolumeIndex(true),Extent{"a.r00",0,390,0,1000,124},true});
  nested.members.push_back({"Subs/empty.srt",VolumeIndex(true),Extent{"a.r00",0,420,0,1000,124},false});
  const auto extended=ArchiveCodec::Encode(nested);
  assert(extended.substr(0,4)=="RTI3");
  auto restored=ArchiveCodec::Decode(extended,"a.rar");
  assert(restored && restored->members.size()==5 && restored->members[3].directory &&
         restored->members[4].marker && !restored->members[4].directory);
  assert(ArchiveCodec::Encode(*restored)==extended);
  assert(!IndexCodec::Decode(extended,"a.rar"));
  bad=nested;bad.members[1].name="Video/../bad";assert(ArchiveCodec::Encode(bad).empty());
  bad=nested;bad.members[3].directory=false;assert(ArchiveCodec::Encode(bad).empty());
  bad=nested;bad.members[4].marker->physical=350;assert(ArchiveCodec::Encode(bad).empty());
  bad=nested;bad.members[3].marker->length=1;assert(ArchiveCodec::Encode(bad).empty());
  auto one=record;one.members={b};one.members[0].name="Video/movie.bin";
  assert(ArchiveCodec::Decode(ArchiveCodec::Encode(one),"a.rar"));
  VolumeCollector extendedCollector;
  for(const auto& m:nested.members)
  {
    const auto ext=m.marker?std::vector<Extent>{*m.marker}:m.index.Extents();
    for(size_t j=0;j<ext.size();++j)
    {
      const auto& e=ext[j];
      extendedCollector.Observe({e.volume,m.name,e.physical,e.length,e.volumeSize,m.index.Size(),
                  j!=0,j+1<ext.size(),true,e.modified,false,false,false,m.directory});
    }
  }
  assert(extendedCollector.Members(true).size()==5);
  extendedCollector.AuthorizeCompleteListing();
  assert(extendedCollector.FinishMember(true,"Video/Göta.bin",1000));
  assert(!extendedCollector.FinishMember(true,"Video",0));
  assert(!extendedCollector.FinishMember(true,"Subs/empty.srt",0));
  if(argc==2)
  {
    std::ofstream out(argv[1],std::ios::binary);
    out<<ArchiveCodec::Encode(record);
    assert(out.good());
    std::ofstream out3(std::string(argv[1])+".rti3",std::ios::binary);
    out3<<extended;assert(out3.good());
  }
  std::cout<<"RTI2/RTI3 complete multi-member codec and fallback tests passed\n";
}
