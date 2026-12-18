// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "IndexCodec.h"

namespace rarturbo
{
// One trusted cache folder per explicitly mapped media tree. Never take
// the media host or parent from the shared file. Preserve case and UTF-8.
struct SharedIndex
{
  static std::string Clean(std::string path, bool allowLogin)
  {
    if (path.empty() || path.size()>32768 || path.find(char(0))!=path.npos) return {};
    std::replace(path.begin(),path.end(),'\\','/');
    size_t start=0;
    if(path.compare(0,6,"smb://")==0)
    {
      const auto slash=path.find('/',6);
      if(slash==path.npos) return {};
      const auto at=path.rfind('@',slash);
      if(at!=path.npos)
      {
        if(!allowLogin) return {};
        path.erase(6,at-5);
      }
      start=6;
    }
    else if(path.front()=='/') start=1;
    else if(path.size()>=3 && path.substr(1,2)==":/") start=3;
    else return {};
    if(path.size()<=start || path.find_first_of("@%?#|:",start)!=path.npos ||
       path.find("//",start)!=path.npos || path[start]=='/' ||
       path.find("/../")!=path.npos || path.find("/./")!=path.npos ||
       std::any_of(path.begin(),path.end(),[](unsigned char c){ return c<32; })) return {};
    return path;
  }

  static std::string Root(std::string path)
  {
    if(path.empty()) return {};
    if(path.back()!='/' && path.back()!='\\') path+='/';
    return Clean(path,false);
  }

  static std::string Identity(const std::string& archive,const std::string& media)
  {
    const auto root=Root(media);
    const auto source=Clean(archive,true);
    if(root.empty() || source.compare(0,root.size(),root)!=0 ||
       source.size()<=root.size() || source.size()-root.size()>8192) return {};
    return source.substr(root.size());
  }

  static std::string Name(const std::string& id)
  {
    uint64_t hash=14695981039346656037ULL;
    for(unsigned char c:id) { hash^=c; hash*=1099511628211ULL; }
    return "rts1-"+std::to_string(hash)+".rts";
  }

  template<class Read>
  static std::string Fetch(bool enabled,const std::string& archive,const std::string& media,
                           const std::string& folder,Read read)
  {
    if(!enabled) return {};
    const auto id=Identity(archive,media);
    const auto dest=Root(folder);
    if(id.empty() || dest.empty()) return {};
    // The hash only locates a candidate. Match the complete mapped identity
    // before handing the inner CRC-protected RTI1 to the normal decoder.
    const std::string prefix="RTS1\n"+id+"\n";
    auto data=read(dest+Name(id),prefix.size()+IndexCodec::MaxBytes);
    if(data.compare(0,prefix.size(),prefix)!=0 || data.size()>prefix.size()+IndexCodec::MaxBytes)
      return {};
    data.erase(0,prefix.size());
    return data;
  }
};
}
