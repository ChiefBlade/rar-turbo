// SPDX-License-Identifier: GPL-2.0-or-later
#include "../src/RemoteUdp.h"
#include "../src/RemoteValidation.h"
#include <cassert>
#include <cstdlib>
#include <iostream>
#include <fstream>
#ifdef RARTURBO_REAL_SHA
#include "rar.hpp"
#else
#include <openssl/sha.h>
#endif
using namespace rarturbo;
RemoteProtocol::Hash Sha(std::string_view s)
{
  RemoteProtocol::Hash d{};
#ifdef RARTURBO_REAL_SHA
  sha256_context ctx;
  sha256_init(&ctx); sha256_process(&ctx,s.data(),s.size()); sha256_done(&ctx,d.data());
#else
  SHA256(reinterpret_cast<const unsigned char*>(s.data()),s.size(),d.data());
#endif
  return d;
}
std::string Hex(std::string_view s)
{
  std::string hex;
  for(unsigned char c:s) { hex+="0123456789abcdef"[c>>4]; hex+="0123456789abcdef"[c&15]; }
  return hex;
}
int main(int argc,char** argv)
{
  using P=RemoteProtocol;
  P::Hash key{};
  assert(P::DecodeToken("000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f",key));
  P::Hash invalid{};
  assert(!P::DecodeToken("abc",invalid));
  assert(!P::DecodeToken(std::string(64,'G'),invalid));
  P::Nonce nonce{};
  for(size_t i=0;i<nonce.size();++i) nonce[i]=static_cast<unsigned char>(i);
  P::Hash rfc{}; std::fill_n(rfc.begin(),20,0x0b);
  assert(Hex(P::Bytes(P::Mac(rfc,"Hi There",Sha)))=="b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7");
  VolumeIndex idx;
  const std::string base="smb://user:pass@192.168.1.3/Films/movie/";
  assert(idx.Append(base+"movie.rar",0,3,3,false,true,1700000000));
  for(int i=0;i<70;++i)
    assert(idx.Append(base+"movie.r"+(i<10?std::string("0"):std::string())+std::to_string(i),0,3,3,true,i!=69,1700000000));
  const auto record=P::Record(base+"movie.rar","movie.mkv",idx);
  assert(!record.empty());
  const auto root=std::string("smb://192.168.1.3/");
  const auto id=SharedIndex::Identity(base+"movie.rar",root);
  assert(id=="Films/movie/movie.rar");
  auto q=P::Request(key,nonce,root,id,record,Sha);
  assert(q.size()==P::RequestSize);
  assert(q.find("pass")==std::string::npos && q.find("movie")==std::string::npos);
  std::string r="RV1R"+P::Bytes(nonce)+q.substr(92)+"M";
  r+=P::Bytes(P::Mac(key,r,Sha));
  assert(P::Response(key,q,r,Sha)=='M');
  auto forged=r; forged[52]='X';
  assert(P::Response(key,q,forged,Sha)=='?');
  auto replay=q; replay[4]^=1;
  assert(P::Response(key,replay,r,Sha)=='?');
  assert(P::Response(key,q,r.substr(0,84),Sha)=='?');
  assert(P::Response(key,q,r+"x",Sha)=='?');
  // Count legacy calls, prove success alone bypasses and all other states fall back.
  int calls=0;
  auto legacy=[&]{ ++calls; return false; };
  assert(ValidateWithRemote(RemoteMode::Fast,RemoteResult::Match,legacy));
  assert(calls==0);
  for(auto mode:{RemoteMode::Off,RemoteMode::Shadow,RemoteMode::Fast})
    for(auto res:{RemoteResult::Unavailable,RemoteResult::Mismatch,RemoteResult::Match})
      if(mode!=RemoteMode::Fast || res!=RemoteResult::Match) assert(!ValidateWithRemote(mode,res,legacy));
  assert(calls==8);
  if(argc==3)
  {
    sockaddr_in peer{}; peer.sin_family=AF_INET;
    peer.sin_port=htons(static_cast<uint16_t>(std::atoi(argv[1])));
    peer.sin_addr.s_addr=htonl(0x7f000001);
    const auto start=std::chrono::steady_clock::now();
    auto response=Exchange(peer,q);
    auto elapsed=std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now()-start).count();
    auto result=P::Response(key,q,response,Sha);
    std::cout<<"result="<<result<<" elapsed_ms="<<elapsed<<"\n";
    assert(result==argv[2][0]);
    assert(elapsed<1200); // allowance for scheduling in CI
  }
  std::cout<<"Remote wire, HMAC, record and fallback checks passed\n";
}
