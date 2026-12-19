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
    // Only trim user-entered roots, never archive names or credentials.
    // Reject embedded control characters and all other invalid path syntax.
    constexpr const char* whitespace=" \t\r\n";
    const auto first=path.find_first_not_of(whitespace);
    if(first==path.npos) return {};
    const auto last=path.find_last_not_of(whitespace);
    path=path.substr(first,last-first+1);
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

  // Credential routing is independent from the persisted identity.
  // Never reuse source credentials for a different configured SMB host.
  static std::string Host(const std::string& path)
  {
    auto clean=Clean(path,true);
    if(clean.compare(0,6,"smb://")!=0) return {};
    return clean.substr(6,clean.find('/',6)-6);
  }

  static std::string SourceLogin(const std::string& path)
  {
    if(path.compare(0,6,"smb://")!=0) return {};
    auto slash=path.find('/',6);
    auto at=path.find('@',6);
    if(slash==path.npos || at==path.npos || at<=6 || at>=slash ||
       path.find('@',at+1)<slash) return {};
    auto login=path.substr(6,at-6);
    if(login.find_first_of("\\?#|")!=login.npos ||
       std::any_of(login.begin(),login.end(),[](unsigned char c){return c<=32 || c>=127;}))
      return {};
    return login;
  }

  static std::string EncodeLogin(const std::string& value)
  {
    const char* hex="0123456789ABCDEF";
    std::string out;
    for(unsigned char c:value)
    {
      if((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||
          c=='-'||c=='_'||c=='.'||c=='~') out+=static_cast<char>(c);
      else {out+='%';out+=hex[c>>4];out+=hex[c&15];}
    }
    return out;
  }

  enum class Stage { IdentityRejected, FolderRejected, DefaultRead, ReusedLogin,
                     ExplicitLogin, CredentialsRejected, NoBytes, HeaderRejected, PayloadReady };
  struct NoLog {void operator()(Stage) const {}};

  template<class Read,class Log=NoLog>
  static std::string Fetch(bool enabled,const std::string& archive,const std::string& media,
                           const std::string& folder,Read read,Log log=Log{},
                           bool reuse=false,const std::string& user={},const std::string& password={})
  {
    if(!enabled) return {};
    const auto id=Identity(archive,media);
    const auto dest=Root(folder);
    if(id.empty()) {log(Stage::IdentityRejected);return {};}
    if(dest.empty()) {log(Stage::FolderRejected);return {};}
    const auto host=Host(dest);
    const auto name=Name(id);
    const std::string prefix="RTS1\n"+id+"\n";
    const auto limit=prefix.size()+IndexCodec::MaxBytes;
    std::string data;
    if(!user.empty() || !password.empty())
    {
      if(host.empty() || user.empty() || user.size()>1024 || password.size()>1024 ||
         user.find(char(0))!=user.npos || password.find(char(0))!=password.npos)
      {log(Stage::CredentialsRejected);return {};}
      log(Stage::ExplicitLogin);
      data=read("smb://"+EncodeLogin(user)+":"+EncodeLogin(password)+"@"+dest.substr(6)+name,limit);
    }
    else
    {
      log(Stage::DefaultRead);
      data=read(dest+name,limit);
      if(data.empty() && reuse && !host.empty() && host==Host(archive))
      {
        const auto login=SourceLogin(archive);
        if(!login.empty())
        {
          log(Stage::ReusedLogin);
          data=read("smb://"+login+"@"+dest.substr(6)+name,limit);
        }
      }
    }
    if(data.empty()) {log(Stage::NoBytes);return {};}
    if(data.compare(0,prefix.size(),prefix)!=0 || data.size()>limit)
    {log(Stage::HeaderRejected);return {};}
    data.erase(0,prefix.size());
    log(Stage::PayloadReady);
    return data;
  }
};
}
