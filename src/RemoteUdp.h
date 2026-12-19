// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <fcntl.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#endif
#include "RemoteProtocol.h"
#include <chrono>
namespace rarturbo
{
struct Socket
{
#ifdef _WIN32
  SOCKET fd=INVALID_SOCKET;
  bool initialized=false;
  Socket()
  {
    WSADATA data{};
    initialized=WSAStartup(MAKEWORD(2,2),&data)==0;
    if(initialized) fd=socket(AF_INET,SOCK_DGRAM,IPPROTO_UDP);
  }
  ~Socket(){ if(fd!=INVALID_SOCKET) closesocket(fd); if(initialized) WSACleanup(); }
  bool Ready() const { return fd!=INVALID_SOCKET; }
  bool Nonblocking() const { u_long enabled=1; return ioctlsocket(fd,FIONBIO,&enabled)==0; }
#else
  int fd=socket(AF_INET,SOCK_DGRAM,IPPROTO_UDP);
  ~Socket(){ if(fd>=0) close(fd); }
  bool Ready() const { return fd>=0 && fd<FD_SETSIZE; }
  bool Nonblocking() const { return fcntl(fd,F_SETFL,O_NONBLOCK)==0; }
#endif
};
inline std::string Exchange(sockaddr_in peer, const std::string& request)
{
  Socket s;
  if(!s.Ready() || !s.Nonblocking()) return {};
  if(connect(s.fd,reinterpret_cast<sockaddr*>(&peer),sizeof(peer))!=0) return {};
  if(send(s.fd,request.data(),static_cast<int>(request.size()),0)!=static_cast<int>(request.size()))
    return {};
  const auto deadline=std::chrono::steady_clock::now()+std::chrono::milliseconds(750);
  const auto rem=std::chrono::duration_cast<std::chrono::microseconds>(deadline-std::chrono::steady_clock::now()).count();
  if(rem<=0) return {};
  timeval timeout{};
  timeout.tv_sec=static_cast<decltype(timeout.tv_sec)>(rem/1000000);
  timeout.tv_usec=static_cast<decltype(timeout.tv_usec)>(rem%1000000);
  fd_set readset; FD_ZERO(&readset); FD_SET(s.fd,&readset);
#ifdef _WIN32
  if(select(0,&readset,nullptr,nullptr,&timeout)!=1) return {};
#else
  if(select(s.fd+1,&readset,nullptr,nullptr,&timeout)!=1) return {};
#endif
  char reply[RemoteProtocol::ResponseSize+1];
  auto n=recv(s.fd,reply,sizeof(reply),0);
  if(n!=static_cast<int>(RemoteProtocol::ResponseSize)) return {};
  return {reply,static_cast<size_t>(n)};
}
inline bool PrivateIPv4(sockaddr_in peer)
{
  const auto ip=ntohl(peer.sin_addr.s_addr);
  return (ip>>24)==10 || (ip>>24)==127 || (ip>>20)==0xac1 ||
         (ip>>16)==0xc0a8 || (ip>>22)==0x191;
}
}
