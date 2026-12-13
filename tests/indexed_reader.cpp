// SPDX-License-Identifier: GPL-2.0-or-later
#include "../src/IndexedReader.h"
#include "../src/VolumeCollector.h"
#include <cassert>
#include <map>
#include <random>
#include <iostream>
using namespace rarturbo;
struct Backend
{
  std::map<std::string,std::vector<uint8_t>> files;
  int64_t ReadAt(const Extent& e,int64_t p,uint8_t* out,size_t n)
  {
    auto it=files.find(e.volume);
    if(it==files.end() || static_cast<int64_t>(it->second.size())!=e.volumeSize ||
       p<0 || p>e.volumeSize || n>static_cast<uint64_t>(e.volumeSize-p)) return -1;
    n=std::min(n,size_t(13)); // deliberately short reads
    std::copy_n(it->second.begin()+p,n,out);
    return n;
  }
};
int main()
{
  VolumeCollector collector;
  Backend backend;
  std::vector<uint8_t> reference;
  std::mt19937 rng(12345);
  for(int i=0;i<58;++i)
  {
    std::string name=std::to_string(i);
    int64_t len=37+i, start=19+i;
    auto& data=backend.files[name];
    data.resize(start+len+12,0xff);
    for(int64_t j=0;j<len;++j) reference.push_back(data[start+j]=uint8_t(rng()));
    collector.Observe({name,"movie",start,len,static_cast<int64_t>(data.size()),3799,
                       i!=0,i!=57,true});
  }
  assert(reference.size()==3799);
  auto idx=collector.Finish(true,"movie",reference.size());
  assert(idx && !collector.Finish(false,"movie",reference.size()));
  IndexedReader<Backend> reader(*idx,backend);
  std::vector<uint8_t> out(reference.size());
  assert(reader.Read(out.data(),out.size())==int64_t(out.size()) && out==reference);
  assert(reader.Read(out.data(),1)==0);
  for(int i=0;i<10000;++i)
  {
    size_t p=rng()%(reference.size()+1), n=rng()%200;
    assert(reader.Seek(p,SEEK_SET)==int64_t(p));
    auto expected=std::min(n,reference.size()-p);
    assert(reader.Read(out.data(),n)==int64_t(expected));
    assert(std::equal(out.begin(),out.begin()+expected,reference.begin()+p));
    assert(reader.Position()==int64_t(p+expected));
  }
  assert(reader.Seek(-1,SEEK_END)==3798);
  assert(reader.Read(out.data(),1)==1 && out[0]==reference.back());
  assert(reader.Seek(1,SEEK_END)==-1 && reader.Position()==3799);
  backend.files.erase("57");
  IndexedReader<Backend> missing(*idx,backend);
  assert(missing.Seek(-1,SEEK_END)==3798 && missing.Read(out.data(),1)==-1);
  VolumeCollector rejected;
  rejected.Observe({"a","movie",0,10,10,20,false,true,true});
  rejected.Observe({"b","other",0,10,10,20,true,false,true});
  assert(!rejected.Finish(true,"movie",20));
  std::cout<<"10000 indexed seek/read comparisons passed\n";
}
