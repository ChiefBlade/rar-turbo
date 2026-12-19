// SPDX-License-Identifier: GPL-2.0-or-later
// Winsock2 must precede UnRAR/Windows headers.
#include "RemoteUdp.h"
#ifdef _WIN32
#include <bcrypt.h>
#endif
#include "rar.hpp"
#include "RemoteValidation.h"
#include "RemoteProtocol.h"
#include <kodi/AddonBase.h>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <mutex>

namespace rarturbo
{
namespace
{
using Clock=std::chrono::steady_clock;
std::mutex remoteLock;
Clock::time_point retryAfter{};
bool disagreement=false;

RemoteProtocol::Hash Sha(std::string_view s)
{
  RemoteProtocol::Hash result{};
  sha256_context ctx;
  sha256_init(&ctx);
  sha256_process(&ctx,s.data(),s.size());
  sha256_done(&ctx,result.data());
  return result;
}
bool Random(RemoteProtocol::Nonce& nonce)
{
#ifdef _WIN32
  return BCryptGenRandom(nullptr,nonce.data(),static_cast<ULONG>(nonce.size()),
                         BCRYPT_USE_SYSTEM_PREFERRED_RNG)==0;
#elif defined(__APPLE__)
  arc4random_buf(nonce.data(),nonce.size());
  return true;
#else
  // Fail closed; do not use UnRAR's time-based entropy fallback.
  FILE* f=std::fopen("/dev/urandom","rb");
  if(!f) return false;
  const bool ok=std::fread(nonce.data(),1,nonce.size(),f)==nonce.size();
  std::fclose(f);
  return ok;
#endif
}

}
RemoteMode ConfiguredRemoteMode()
{
  if(!kodi::addon::GetSettingBoolean("rarturbo_server_enabled",false)) return RemoteMode::Off;
  return kodi::addon::GetSettingBoolean("rarturbo_server_shadow",true)?RemoteMode::Shadow:RemoteMode::Fast;
}
void DisableRemoteAfterDisagreement()
{
  std::lock_guard<std::mutex> l(remoteLock);
  disagreement=true;
}
RemoteResult RemoteValidateRecord(const std::string& archive,const std::string& record)
{
  if(ConfiguredRemoteMode()==RemoteMode::Off || record.empty()) return RemoteResult::Unavailable;
  auto root=SharedIndex::Root(kodi::addon::GetSettingString("rarturbo_media"));
  // Initial mapping supports a whole SMB host; no path substitution is implied.
  if(root.compare(0,6,"smb://")!=0 || root.find('/',6)!=root.size()-1)
    return RemoteResult::Unavailable;
  auto key=SharedIndex::Identity(archive,root);
  if(key.empty()) return RemoteResult::Unavailable;
  RemoteProtocol::Hash token{};
  if(!RemoteProtocol::DecodeToken(kodi::addon::GetSettingString("rarturbo_server_token"),token))
    return RemoteResult::Unavailable;
  sockaddr_in peer{};
  peer.sin_family=AF_INET;
  peer.sin_port=htons(8769);
  auto host=kodi::addon::GetSettingString("rarturbo_server_ip");
  if(inet_pton(AF_INET,host.c_str(),&peer.sin_addr)!=1) return RemoteResult::Unavailable;
  // No broadcast/multicast/unspecified destinations.
  if(!PrivateIPv4(peer)) return RemoteResult::Unavailable;
  std::lock_guard<std::mutex> lock(remoteLock);
  if(disagreement || Clock::now()<retryAfter) return RemoteResult::Unavailable;
  RemoteProtocol::Nonce nonce{};
  if(!Random(nonce)) return RemoteResult::Unavailable;
  const auto req=RemoteProtocol::Request(token,nonce,root,key,record,Sha);
  if(req.size()!=RemoteProtocol::RequestSize) return RemoteResult::Unavailable;
  const auto start=Clock::now();
  const auto reply=Exchange(peer,req);
  const auto code=RemoteProtocol::Response(token,req,reply,Sha);
  if(code=='?')
    retryAfter=Clock::now()+std::chrono::seconds(30);
  const auto us=std::chrono::duration_cast<std::chrono::microseconds>(Clock::now()-start).count();
  kodi::Log(ADDON_LOG_DEBUG,"RAR Turbo: server validation result=%d elapsed_us=%lld",
      code=='M'?1:code=='X'?-1:0,static_cast<long long>(us));
  return code=='M'?RemoteResult::Match:code=='X'?RemoteResult::Mismatch:RemoteResult::Unavailable;
}
RemoteResult RemoteValidate(const std::string& archive,const std::string& member,const VolumeIndex& index)
{
  if(ConfiguredRemoteMode()==RemoteMode::Off) return RemoteResult::Unavailable;
  return RemoteValidateRecord(archive,RemoteProtocol::Record(archive,member,index));
}
}
