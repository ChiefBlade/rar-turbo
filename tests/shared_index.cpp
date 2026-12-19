// SPDX-License-Identifier: GPL-2.0-or-later
#include "../src/SharedIndex.h"
#include <cassert>
#include <iostream>

int main()
{
  using S=rarturbo::SharedIndex;
  std::string source="smb://user:example@nas/Video/A/film.rar";
  const std::string root="smb://nas/Video", folder="smb://nas/cache/";
  std::string id=S::Identity(source,root);
  assert(id=="A/film.rar");
  assert(S::Root("    smb://nas/cache/ \t\r\n")==folder);
  assert(S::Root(" \t\r\n").empty());
  assert(S::Root(" smb://user@nas/cache/ ").empty());
  assert(S::Root(" smb://nas/ca\tche/ ").empty());
  assert(S::Root(" smb://nas/../cache/ ").empty());
  assert(S::Root(" smb://nas/my cache/ ")=="smb://nas/my cache/");
  assert(id==S::Identity(source," \t smb://nas/Video  "));
  assert(S::Identity(" "+source,root).empty());
  assert(id==S::Identity("D:\\Films\\A\\film.rar","D:/Films"));
  assert(id==S::Identity("smb://other@box/F/A/film.rar","smb://box/F/"));
  assert(S::Identity(source,"smb://nas/Vid").empty());
  assert(S::Identity(source,"smb://other/Video").empty());
  assert(S::Identity("smb://nas/Video/../a.rar",root).empty());
  assert(S::Identity("smb://nas/Video/%2fa.rar",root).empty());
  assert(S::Identity("smb://nas/Video/A/film.rar|token",root).empty());
  int calls=0;
  std::string bytes="RTS1\n"+id+"\nRTI1";
  auto read=[&](const std::string& path,size_t limit){
    ++calls;
    assert(path==folder+S::Name(id));
    assert(limit==rarturbo::IndexCodec::MaxBytes+id.size()+6);
    return bytes;
  };
  assert(S::Fetch(false,source,root,folder,read).empty());
  assert(S::Fetch(true,source,root,"smb://user@nas/cache/",read).empty());
  assert(S::Fetch(true,source,"",folder,read).empty());
  assert(calls==0);
  assert(S::Fetch(true,source,"  "+root,"    "+folder+" ",read)=="RTI1");
  bytes="RTS1\nB/film.rar\nRTI1";
  assert(S::Fetch(true,source,root,folder,read).empty());
  bytes.clear();
  assert(S::Fetch(true,source,root,folder,read).empty());
  bytes="RTS1\n"+id+"\n"+std::string(rarturbo::IndexCodec::MaxBytes+1,'x');
  assert(S::Fetch(true,source,root,folder,read).empty());
  assert(calls==4);
  bytes="RTS1\n"+id+"\nRTI1";
  std::vector<std::string> paths;
  std::vector<S::Stage> stages;
  auto log=[&](S::Stage s){stages.push_back(s);};
  auto retry=[&](const std::string& path,size_t){
    paths.push_back(path);
    return path.find('@')==std::string::npos ? std::string{} : bytes;
  };
  assert(S::Fetch(true,source,root,folder,retry,log,true)=="RTI1");
  assert(paths==std::vector<std::string>({folder+S::Name(id),
    "smb://user:example@nas/cache/"+S::Name(id)}));
  assert(stages==std::vector<S::Stage>({S::Stage::DefaultRead,S::Stage::ReusedLogin,S::Stage::PayloadReady}));
  paths.clear(); stages.clear();
  assert(S::Fetch(true,source,root,"smb://other/cache/",retry,log,true).empty());
  assert(paths.size()==1 && paths[0].find('@')==std::string::npos);
  paths.clear(); stages.clear();
  assert(S::Fetch(true,source,root,folder,retry,log,false).empty());
  assert(paths.size()==1);
  paths.clear(); stages.clear();
  assert(S::Fetch(true,source,root,folder,retry,log,true,"index user","a@b:/%#?")=="RTI1");
  assert(paths==std::vector<std::string>({"smb://index%20user:a%40b%3A%2F%25%23%3F@nas/cache/"+S::Name(id)}));
  paths.clear(); stages.clear();
  assert(S::Fetch(true,source,root,folder,retry,log,true,"","password").empty());
  assert(paths.empty());
  assert(S::Fetch(true,source,root,"/tmp/cache",retry,log,true,"user","password").empty());
  assert(paths.empty());
  assert(S::Fetch(true,source,root,"smb://user@nas/cache/",retry,log,true).empty());
  assert(paths.empty());
  auto invalid=[&](const std::string& path,size_t){
    paths.push_back(path); return std::string("invalid");
  };
  assert(S::Fetch(true,source,root,folder,invalid,log,true).empty());
  assert(paths.size()==1 && stages.back()==S::Stage::HeaderRejected);
  std::cout<<S::Name(id)<<std::endl;
}
