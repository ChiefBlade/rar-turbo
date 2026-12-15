// SPDX-License-Identifier: GPL-2.0-or-later
#include "../src/VolumeIndex.h"
#include "../src/IndexCodec.h"
#include <cassert>
#include <iostream>
using rarturbo::VolumeIndex;
int main()
{
  VolumeIndex idx;
  assert(idx.Append("a.rar", 100, 10, 120, false, true));
  assert(!idx.Ready(10));
  assert(idx.Append("a.r00", 40, 20, 70, true, true));
  assert(idx.Append("a.r01", 50, 5, 65, true, false));
  assert(idx.Ready(35));
  assert(!idx.Ready(34));
  assert(!idx.Locate(-1) && !idx.Locate(35));
  for (int64_t p=0; p<35; ++p)
  {
    auto e=idx.Locate(p);
    assert(e);
    assert(e->volume==(p<10?"a.rar":p<30?"a.r00":"a.r01"));
    assert(e->physical+p-e->logical==(p<10?100+p:p<30?40+p-10:50+p-30));
  }
  int64_t p=-1;
  assert(idx.Resolve(35,-1,p) && p==34);
  assert(idx.Resolve(0,35,p) && p==35);
  assert(!idx.Resolve(0,-1,p));
  assert(!idx.Resolve(35,1,p));
  assert(!idx.Resolve(1,INT64_MAX,p));
  assert(!idx.Resolve(1,INT64_MIN,p));
  VolumeIndex large;
  assert(large.Append("a",10,5000000000LL,5000000010LL,false,true));
  assert(large.Append("b",20,6000000000LL,6000000020LL,true,false));
  assert(large.Ready(11000000000LL));
  assert(large.Locate(5000000000LL)->physical==20);
  VolumeIndex invalid;
  assert(!invalid.Append("a",0,10,9,false,true));
  assert(!invalid.Ready(10));
  VolumeIndex duplicate;
  assert(duplicate.Append("a",0,10,10,false,true));
  assert(!duplicate.Append("a",0,10,10,true,false));
  assert(!duplicate.Ready(20));
  VolumeIndex split;
  assert(!split.Append("a",0,10,10,true,false));
  VolumeIndex gap;
  assert(gap.Append("a",0,10,10,false,true));
  assert(!gap.Append("b",0,10,10,false,false));
  VolumeIndex overflow;
  assert(overflow.Append("a",0,INT64_MAX,INT64_MAX,false,true));
  assert(!overflow.Append("b",0,1,1,true,false));
  VolumeIndex single;
  assert(single.Append("a",0,10,10,false,false));
  assert(!single.Ready(10));
  rarturbo::IndexRecord record{"a.rar","movie.bin",{}};
  assert(record.index.Append("a.rar",100,5000000000LL,5000000100LL,false,true,123));
  assert(record.index.Append("a.r00",40,20,70,true,false,124));
  auto encoded=rarturbo::IndexCodec::Encode(record);
  assert(!encoded.empty());
  auto decoded=rarturbo::IndexCodec::Decode(encoded,"a.rar");
  assert(decoded && decoded->member=="movie.bin" && decoded->index.Size()==5000000020LL);
  assert(decoded->index.Locate(5000000000LL)->physical==40);
  assert(rarturbo::IndexCodec::Encode(*decoded)==encoded);
  assert(!rarturbo::IndexCodec::Decode(encoded,"other.rar"));
  for(size_t n=0;n<encoded.size();++n)
  {
    assert(!rarturbo::IndexCodec::Decode(std::string_view(encoded).substr(0,n),"a.rar"));
    auto damaged=encoded;
    damaged[n]^=1;
    assert(!rarturbo::IndexCodec::Decode(damaged,"a.rar"));
  }
  assert(!rarturbo::IndexCodec::Decode(encoded+"x","a.rar"));
  std::cout<<"Persistent index codec roundtrip and corruption checks passed\n";
  std::cout << "Volume index boundary and rejection tests passed\n";
}
