// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "IndexCodec.h"
#include "VolumeCollector.h"
#include <map>
#include <set>

namespace rarturbo
{
// Flat, round-trip UTF-8 filenames only. A complete multi-member listing
// is never reduced to a preferred video file. Directories, redirects,
// ambiguous paths and zero-length members remain on native fallback.
inline bool SafeUTF8Name(const std::string& s, bool asciiOnly=false)
{
  if (s.empty() || s=="." || s==".." || s.size()>8192) return false;
  for (size_t i=0;i<s.size();)
  {
    const unsigned char c=s[i++];
    if(c<128)
    {
      if(c<32 || c==127 || std::string_view("/\\:?#%@|").find(c)!=std::string_view::npos)
        return false;
      continue;
    }
    if(asciiOnly) return false;
    unsigned n=0; uint32_t v=0, min=0;
    if(c>=0xc2 && c<=0xdf) {n=1; v=c&31; min=0x80;}
    else if(c>=0xe0 && c<=0xef) {n=2; v=c&15; min=0x800;}
    else if(c>=0xf0 && c<=0xf4) {n=3; v=c&7; min=0x10000;}
    else return false;
    if(n>s.size()-i) return false;
    for(unsigned j=0;j<n;++j)
    {
      unsigned char x=s[i++];
      if((x&0xc0)!=0x80) return false;
      v=(v<<6)|(x&63);
    }
    if(v<min || v>0x10ffff || (v>=0xd800 && v<=0xdfff) ||
       (v>=0x80 && v<=0x9f)) return false;
  }
  return true;
}
struct ArchiveRecord
{
  std::string archive;
  std::vector<MemberIndex> members;
};
class ArchiveCodec
{
public:
  static constexpr size_t MaxMembers=256, MaxExtents=16384;
  static bool Valid(const ArchiveRecord& r)
  {
    if(!SafeUTF8Name(r.archive,true) || r.members.size()<2 || r.members.size()>MaxMembers)
      return false;
    std::set<std::string> names, volumes;
    std::string previous;
    int64_t lastEnd=0,lastSize=0,lastModified=0;
    size_t count=0;
    bool split=false;
    for(const auto& m:r.members)
    {
      if(!SafeUTF8Name(m.name) || !names.insert(m.name).second ||
         !m.index.Ready(m.index.Size())) return false;
      split = split || m.index.Extents().size()>1;
      for(const auto& e:m.index.Extents())
      {
        if(++count>MaxExtents || !SafeUTF8Name(e.volume,true) || e.modified<=0)
          return false;
        if(e.volume!=previous)
        {
          if(previous.empty() && e.volume!=r.archive) return false;
          if(!volumes.insert(e.volume).second || volumes.size()>IndexCodec::MaxVolumes) return false;
          previous=e.volume; lastEnd=0; lastSize=e.volumeSize; lastModified=e.modified;
        }
        if(e.volumeSize!=lastSize || e.modified!=lastModified || e.physical<lastEnd ||
           e.physical<0 || e.length<=0 || e.physical>e.volumeSize ||
           e.length>e.volumeSize-e.physical) return false;
        lastEnd=e.physical+e.length;
      }
    }
    return split && volumes.size()>1;
  }
  static std::string Encode(const ArchiveRecord& r)
  {
    if(!Valid(r)) return {};
    std::string out="RTI2";
    PutString(out,r.archive); Put(out,r.members.size());
    for(const auto& m:r.members)
    {
      PutString(out,m.name); Put(out,m.index.Size()); Put(out,m.index.Extents().size());
      for(const auto& e:m.index.Extents())
      {
        PutString(out,e.volume); Put(out,e.physical); Put(out,e.length);
        Put(out,e.volumeSize); Put(out,e.modified);
        if(out.size()>IndexCodec::MaxBytes-8) return {};
      }
    }
    Put(out,Crc(out));
    return out;
  }
  static std::optional<ArchiveRecord> Decode(std::string_view bytes,const std::string& archive)
  {
    if(bytes.size()<12 || bytes.size()>IndexCodec::MaxBytes || bytes.substr(0,4)!="RTI2") return {};
    auto p=bytes.substr(0,bytes.size()-8), tail=bytes.substr(bytes.size()-8);
    uint64_t crc;
    if(!Get(tail,crc)||crc!=Crc(p)) return {};
    p.remove_prefix(4);
    ArchiveRecord r; uint64_t count;
    if(!GetString(p,r.archive)||r.archive!=archive||!Get(p,count)||count<2||count>MaxMembers) return {};
    size_t seen=0;
    for(uint64_t j=0;j<count;++j)
    {
      MemberIndex m{"",VolumeIndex(true)};
      uint64_t total,n;
      if(!GetString(p,m.name)||!Get(p,total)||!Get(p,n)||!total||!Signed(total)||
         !n||n>IndexCodec::MaxVolumes||n>MaxExtents-seen) return {};
      seen+=static_cast<size_t>(n);
      for(uint64_t i=0;i<n;++i)
      {
        std::string volume; uint64_t physical,length,size,modified;
        if(!GetString(p,volume)||!Get(p,physical)||!Get(p,length)||!Get(p,size)||!Get(p,modified)||
           !Signed(physical)||!Signed(length)||!Signed(size)||!Signed(modified)||
           !m.index.Append(volume,physical,length,size,i!=0,i+1<n,modified)) return {};
      }
      if(!m.index.Ready(total)) return {};
      r.members.push_back(std::move(m));
    }
    if(!p.empty()||!Valid(r)) return {};
    return r;
  }
private:
  static bool Signed(uint64_t n) {return n<=uint64_t(INT64_MAX);}
  static void Put(std::string& s,uint64_t n)
  {for(unsigned i=0;i<8;++i) s.push_back(static_cast<char>((n>>(8*i))&255));}
  static bool Get(std::string_view& p,uint64_t& n)
  {
    if(p.size()<8) return false;
    n=0; for(unsigned i=0;i<8;++i) n|=uint64_t(static_cast<unsigned char>(p[i]))<<(8*i);
    p.remove_prefix(8);return true;
  }
  static void PutString(std::string& s,const std::string& v) {Put(s,v.size());s+=v;}
  static bool GetString(std::string_view& p,std::string& s)
  {
    uint64_t n;
    if(!Get(p,n)||!n||n>IndexCodec::MaxString||n>p.size()) return false;
    s.assign(p.substr(0,static_cast<size_t>(n)));p.remove_prefix(static_cast<size_t>(n));return true;
  }
  static uint32_t Crc(std::string_view s)
  {
    uint32_t crc=0xffffffffu;
    for(unsigned char c:s)
    {
      crc^=c;
      for(int i=0;i<8;++i) crc=(crc>>1)^((crc&1)?0xedb88320u:0u);
    }
    return ~crc;
  }
};
}
