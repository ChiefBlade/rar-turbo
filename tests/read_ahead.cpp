// SPDX-License-Identifier: GPL-2.0-or-later
#include "../src/IndexedReader.h"
#include <cassert>
#include <memory>
#include <iostream>
using namespace rarturbo;
struct Backend
{
  std::shared_ptr<int> calls;
  int64_t ReadAt(const Extent& e,int64_t p,uint8_t* out,size_t n)
  {
    ++*calls;
    assert(p>=e.physical && n<=static_cast<uint64_t>(e.physical+e.length-p));
    for(size_t i=0;i<n;++i) out[i]=static_cast<uint8_t>(e.logical+p-e.physical+i);
    return n;
  }
};
int main()
{
  VolumeIndex index;
  assert(index.Append("first",10,1024,1034,false,true,1));
  assert(index.Append("last",20,1024,1044,true,false,1));
  auto calls=std::make_shared<int>(0);
  IndexedReader<Backend> reader(index,Backend{calls},128);
  uint8_t out[16];
  for(int i=0;i<2048;i+=16)
  {
    assert(reader.Read(out,16)==16);
    for(int j=0;j<16;++j) assert(out[j]==static_cast<uint8_t>(i+j));
  }
  assert(*calls==16);
  assert(reader.Seek(2,SEEK_SET)==2);
  assert(reader.Read(out,1)==1 && out[0]==2);
  assert(*calls==17);
  assert(reader.Seek(3,SEEK_SET)==3);
  assert(reader.Read(out,1)==1 && out[0]==3);
  assert(*calls==17); // no movement: retained same buffer
  assert(reader.Seek(5,SEEK_SET)==5);
  assert(reader.Read(out,1)==1 && out[0]==5 && *calls==18);
  std::cout<<"bounded sequential read-ahead and seek invalidation passed\n";
}
