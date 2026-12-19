// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "VolumeIndex.h"
#include <unordered_map>

namespace rarturbo
{
// Experimental: a snapshot produced by a trusted, explicitly fresh raw-stat
// provider. Ordinary Kodi GetDirectory date_time is NOT such a provider.
// This helper is not used by the production reader yet.
struct DirectoryStat
{
  std::string name;
  int64_t size;
  int64_t modified;
  bool regular;
};
struct DirectorySnapshot
{
  std::string parent;
  bool completeFreshRaw = false;
  std::vector<DirectoryStat> entries;
};
enum class BatchResult { Unavailable, Mismatch, Match };
struct ShadowResult
{
  BatchResult candidate;
  bool fullStatValid;
};

struct BatchValidation
{
  static bool SimpleName(const std::string& name)
  {
    if(name.empty() || name=="." || name==".." || name.size()>4096) return false;
    return std::all_of(name.begin(),name.end(),[](unsigned char c){
      return c>=32 && c<127 && c!='/' && c!='\\' && c!='%' && c!='?' && c!='#' && c!='|' && c!=':' && c!='@';
    });
  }
  // Require exact directory identity and restrict this experiment to simple
  // SMB paths. In particular, never strip credentials or aliases here.
  static std::string Parent(const VolumeIndex& index)
  {
    if(!index.Ready(index.Size())) return {};
    const auto& first=index.Extents().front().volume;
    if(first.size()>16384 || first.compare(0,6,"smb://")!=0) return {};
    const auto hostEnd=first.find('/',6);
    const auto last=first.rfind('/');
    if(hostEnd==first.npos || hostEnd==6 || last<=hostEnd || last>=first.size()-1) return {};
    const auto parent=first.substr(0,last+1);
    const auto authority=first.substr(6,hostEnd-6);
    const auto at=authority.rfind('@');
    const auto host=at==authority.npos?authority:authority.substr(at+1);
    if(host.empty() || !std::all_of(host.begin(),host.end(),[](unsigned char c){
      return (c>='0' && c<='9') || (c>='a' && c<='z') || (c>='A' && c<='Z') || c=='.' || c=='-' || c=='_';
    }) || (at!=authority.npos && authority.find('@')!=at)) return {};
    if(parent.find_first_of("%?#|\\",6)!=parent.npos || parent.find("//",6)!=parent.npos ||
       parent.find("/../")!=parent.npos || parent.find("/./")!=parent.npos ||
       parent.find('@',hostEnd)!=parent.npos || parent.find(':',hostEnd)!=parent.npos ||
       std::any_of(parent.begin(),parent.end(),[](unsigned char c){return c<32 || c>=127;})) return {};
    for(const auto& e:index.Extents())
      if(e.volume.compare(0,parent.size(),parent)!=0 || !SimpleName(e.volume.substr(parent.size()))) return {};
    return parent;
  }
  static BatchResult Check(const VolumeIndex& index,const DirectorySnapshot& snapshot)
  {
    const auto parent=Parent(index);
    if(parent.empty() || !snapshot.completeFreshRaw || snapshot.parent!=parent ||
       snapshot.entries.size()>100000) return BatchResult::Unavailable;
    std::unordered_map<std::string,const DirectoryStat*> entries;
    entries.reserve(snapshot.entries.size());
    // Any case-folded collision is ambiguous for typical SMB servers. Match
    // exact spelling only; a case mismatch is resolved by the original stat.
    std::unordered_map<std::string,bool> folded;
    for(const auto& e:snapshot.entries)
    {
      if(!SimpleName(e.name)) return BatchResult::Unavailable;
      auto lower=e.name;
      for(auto& c:lower) if(c>='A'&&c<='Z') c=static_cast<char>(c-'A'+'a');
      if(!entries.emplace(e.name,&e).second || !folded.emplace(lower,true).second)
        return BatchResult::Unavailable;
    }
    bool mismatch=false;
    for(const auto& e:index.Extents())
    {
      auto it=entries.find(e.volume.substr(parent.size()));
      if(it==entries.end() || !it->second->regular || it->second->size<0 ||
         it->second->modified<=0 || e.modified<=0) return BatchResult::Unavailable;
      if(it->second->size!=e.volumeSize || it->second->modified!=e.modified) mismatch=true;
    }
    return mismatch?BatchResult::Mismatch:BatchResult::Match;
  }

  // Diagnostic stage only: never let the experimental provider override
  // the existing per-volume validator, even when it reports a match.
  template<class Provider, class FullValidator>
  static ShadowResult Probe(const VolumeIndex& index, Provider&& provider, FullValidator&& full)
  {
    BatchResult candidate=BatchResult::Unavailable;
    const auto parent=Parent(index);
    if(!parent.empty())
    {
      DirectorySnapshot snapshot;
      if(provider(parent,snapshot)) candidate=Check(index,snapshot);
    }
    return {candidate,full(index)};
  }
};
}
