// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "SharedIndex.h"
#include <array>
#include <string_view>

namespace rarturbo
{
// Wire format: fixed size, network byte order, domain-separated HMAC-SHA256.
// SHA256 primitive is supplied by the existing UnRAR library in production.
struct RemoteProtocol
{
  using Hash = std::array<unsigned char, 32>;
  using Nonce = std::array<unsigned char, 16>;
  static constexpr size_t RequestSize = 124, ResponseSize = 85;
  static bool DecodeToken(std::string_view hex, Hash& token)
  {
    if (hex.size() != 64) return false;
    auto digit=[](char c){ return c>='0'&&c<='9'?c-'0':c>='a'&&c<='f'?c-'a'+10:-1; };
    for(size_t i=0;i<32;++i)
    {
      int a=digit(hex[2*i]), b=digit(hex[2*i+1]);
      if(a<0 || b<0) return false;
      token[i]=static_cast<unsigned char>(a*16+b);
    }
    return true;
  }
  template<size_t N>
  static std::string Bytes(const std::array<unsigned char,N>& a)
  { return {reinterpret_cast<const char*>(a.data()), a.size()}; }
  template<class Sha>
  static Hash Mac(const Hash& key, std::string_view data, Sha sha)
  {
    std::string inner(64, char(0x36)), outer(64, char(0x5c));
    for(size_t i=0;i<key.size();++i)
    {
      inner[i]=char(key[i]^0x36);
      outer[i]=char(key[i]^0x5c);
    }
    inner.append(data.data(), data.size());
    outer+=Bytes(sha(inner));
    return sha(outer);
  }
  static bool Equal(std::string_view a, std::string_view b)
  {
    if(a.size()!=b.size()) return false;
    unsigned char diff=0;
    for(size_t i=0;i<a.size();++i)
      diff|=static_cast<unsigned char>(a[i]^b[i]);
    return diff==0;
  }
  static uint64_t NameHash(const std::string& id)
  {
    uint64_t hash=14695981039346656037ULL;
    for(unsigned char c:id) { hash^=c; hash*=1099511628211ULL; }
    return hash;
  }
  template<class Sha>
  static std::string Request(const Hash& token, const Nonce& nonce, const std::string& root,
                             const std::string& id, const std::string& record, Sha sha)
  {
    if(root.empty() || id.empty() || record.empty() || record.size()>IndexCodec::MaxBytes)
      return {};
    std::string out="RV1Q";
    out+=Bytes(nonce);
    uint64_t hash=NameHash(id);
    for(int i=7;i>=0;--i) out+=static_cast<char>((hash>>(i*8))&255);
    out+=Bytes(Mac(token,"K"+root+"\n"+id,sha));
    out+=Bytes(Mac(token,"I"+record,sha));
    out+=Bytes(Mac(token,out,sha));
    return out;
  }
  template<class Sha>
  static char Response(const Hash& token, std::string_view request, std::string_view reply, Sha sha)
  {
    if(request.size()!=RequestSize || reply.size()!=ResponseSize || reply.substr(0,4)!="RV1R" ||
       !Equal(reply.substr(4,16),request.substr(4,16)) ||
       !Equal(reply.substr(20,32),request.substr(92,32)) ||
       !Equal(reply.substr(53),Bytes(Mac(token,reply.substr(0,53),sha))))
      return '?';
    return reply[52]=='M'||reply[52]=='X'||reply[52]=='U'?reply[52]:'?';
  }
  static std::string Record(const std::string& archive,const std::string& member,const VolumeIndex& index)
  {
    auto slash=archive.rfind('/');
    if(slash==archive.npos || !index.Ready(index.Size())) return {};
    const auto parent=archive.substr(0,slash+1);
    IndexRecord r{archive.substr(slash+1),member,{}};
    const auto& extents=index.Extents();
    for(size_t i=0;i<extents.size();++i)
    {
      const auto& e=extents[i];
      if(e.volume.rfind('/')!=slash || e.volume.compare(0,parent.size(),parent)!=0 ||
         !r.index.Append(e.volume.substr(parent.size()),e.physical,e.length,e.volumeSize,
                         i!=0,i+1<extents.size(),e.modified)) return {};
    }
    return IndexCodec::Encode(r);
  }
};
}
