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
  assert(S::Fetch(true,source,root,folder,read)=="RTI1");
  bytes="RTS1\nB/film.rar\nRTI1";
  assert(S::Fetch(true,source,root,folder,read).empty());
  bytes.clear();
  assert(S::Fetch(true,source,root,folder,read).empty());
  bytes="RTS1\n"+id+"\n"+std::string(rarturbo::IndexCodec::MaxBytes+1,'x');
  assert(S::Fetch(true,source,root,folder,read).empty());
  assert(calls==4);
  std::cout<<S::Name(id)<<std::endl;
}
