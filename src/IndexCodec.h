// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "VolumeIndex.h"
#include <optional>
#include <string_view>

namespace rarturbo
{
// A bounded, versioned binary record. CRC protects accidental cache damage,
// not malicious modification. Source volume identity must be checked separately.
struct IndexRecord
{
  std::string archive;
  std::string member;
  VolumeIndex index;
};
class IndexCodec
{
public:
  static constexpr size_t MaxBytes=4*1024*1024, MaxVolumes=4096, MaxString=8192;
  static std::string Encode(const IndexRecord& r)
  {
    if (!r.index.Ready(r.index.Size()) || r.index.Extents().size()<2 || r.index.Extents().size()>MaxVolumes ||
        !ValidString(r.archive) || !ValidString(r.member) ||
        r.index.Extents().front().volume!=r.archive)
      return {};
    std::string out="RTI1";
    PutString(out,r.archive); PutString(out,r.member);
    Put(out,r.index.Size()); Put(out,r.index.Extents().size());
    for (const auto& e:r.index.Extents())
    {
      if (!ValidString(e.volume) || e.modified<=0) return {};
      PutString(out,e.volume);
      Put(out,e.physical); Put(out,e.length); Put(out,e.volumeSize); Put(out,e.modified);
      if (out.size()>MaxBytes-8) return {};
    }
    Put(out,Crc(out));
    return out;
  }
  static std::optional<IndexRecord> Decode(std::string_view bytes, const std::string& archive)
  {
    if (bytes.size()<12 || bytes.size()>MaxBytes || bytes.substr(0,4)!="RTI1") return {};
    auto payload=bytes.substr(0,bytes.size()-8);
    auto tail=bytes.substr(bytes.size()-8);
    uint64_t crc;
    if (!Get(tail,crc) || crc!=Crc(payload)) return {};
    payload.remove_prefix(4);
    IndexRecord r;
    uint64_t total,count;
    if (!GetString(payload,r.archive) || r.archive!=archive ||
        !GetString(payload,r.member) || !Get(payload,total) || !Get(payload,count) ||
        !Signed(total) || total==0 || count<2 || count>MaxVolumes) return {};
    for (uint64_t i=0;i<count;++i)
    {
      std::string volume;
      uint64_t physical,length,size,modified;
      if (!GetString(payload,volume) || (i==0 && volume!=archive) ||
          !Get(payload,physical) || !Get(payload,length) || !Get(payload,size) ||
          !Get(payload,modified) || !Signed(physical) || !Signed(length) ||
          !Signed(size) || !Signed(modified) || !modified ||
          !r.index.Append(volume,static_cast<int64_t>(physical),static_cast<int64_t>(length),
             static_cast<int64_t>(size),i!=0,i+1<count,static_cast<int64_t>(modified))) return {};
    }
    if (!payload.empty() || !r.index.Ready(static_cast<int64_t>(total))) return {};
    return r;
  }
private:
  static bool Signed(uint64_t n) { return n<=static_cast<uint64_t>(INT64_MAX); }
  static bool ValidString(const std::string& s)
  { return !s.empty() && s.size()<=MaxString && s.find('\0')==std::string::npos; }
  static void Put(std::string& s,uint64_t n)
  { for(unsigned i=0;i<8;++i) s.push_back(static_cast<char>((n>>(8*i))&255)); }
  static bool Get(std::string_view& s,uint64_t& n)
  {
    if(s.size()<8) return false;
    n=0; for(unsigned i=0;i<8;++i) n|=uint64_t(static_cast<unsigned char>(s[i]))<<(8*i);
    s.remove_prefix(8); return true;
  }
  static void PutString(std::string& s,const std::string& v) { Put(s,v.size()); s+=v; }
  static bool GetString(std::string_view& s,std::string& v)
  {
    uint64_t n;
    if(!Get(s,n)||!n||n>MaxString||n>s.size()) return false;
    v.assign(s.substr(0,static_cast<size_t>(n))); s.remove_prefix(static_cast<size_t>(n));
    return ValidString(v);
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
