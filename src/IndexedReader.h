// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "VolumeIndex.h"
#include <cstddef>
#include <cstdio>
#include <utility>

namespace rarturbo
{
// Backend must verify volume identity and length on open, and return actual
// bytes read at the requested physical offset, or -1 on failure.
template<class Backend>
class IndexedReader
{
public:
  IndexedReader(VolumeIndex index, Backend backend, size_t readAhead=0)
    : m_index(std::move(index)), m_backend(std::move(backend)),
      m_readAhead(std::min<size_t>(readAhead, 256*1024)) {}
  int64_t Position() const { return m_position; }
  int64_t Size() const { return m_index.Size(); }

  int64_t Seek(int64_t offset, int whence)
  {
    int64_t base;
    switch (whence)
    {
      case SEEK_SET: base=0; break;
      case SEEK_CUR: base=m_position; break;
      case SEEK_END: base=Size(); break;
      default: return -1;
    }
    int64_t next;
    if (!m_index.Resolve(base, offset, next))
      return -1;
    if (next != m_position) m_bufferValid=0;
    m_position=next;
    return next;
  }

  int64_t Read(uint8_t* output, size_t count)
  {
    if (!m_index.Ready(Size()) || (count && !output) ||
        count > static_cast<uint64_t>(INT64_MAX))
      return -1;
    int64_t total=0;
    while (count && m_position < Size())
    {
      const auto* extent=m_index.Locate(m_position);
      if (!extent)
        return total ? total : -1;
      const int64_t delta=m_position-extent->logical;
      const size_t n=static_cast<size_t>(std::min<uint64_t>(
          count, static_cast<uint64_t>(extent->length-delta)));
      int64_t got;
      if (m_bufferValid && m_position>=m_bufferStart &&
          static_cast<uint64_t>(m_position-m_bufferStart)<m_bufferValid)
      {
        const auto offset=static_cast<size_t>(m_position-m_bufferStart);
        const auto take=std::min(n,m_bufferValid-offset);
        std::copy_n(m_buffer.data()+offset,take,output);
        got=static_cast<int64_t>(take);
      }
      else if (m_readAhead && n < m_readAhead)
      {
        // Never prefetch beyond the current validated extent. No worker thread.
        m_bufferValid=0;
        const auto request=static_cast<size_t>(std::min<uint64_t>(m_readAhead,extent->length-delta));
        m_buffer.resize(request);
        const auto fetched=m_backend.ReadAt(*extent,extent->physical+delta,m_buffer.data(),request);
        if (fetched<=0 || static_cast<uint64_t>(fetched)>request)
          return total ? total : -1;
        m_bufferStart=m_position;
        m_bufferValid=static_cast<size_t>(fetched);
        const auto take=std::min(n,m_bufferValid);
        std::copy_n(m_buffer.data(),take,output);
        got=static_cast<int64_t>(take);
      }
      else
      {
        m_bufferValid=0;
        got=m_backend.ReadAt(*extent, extent->physical+delta, output, n);
      }
      if (got <= 0 || static_cast<uint64_t>(got) > n)
        return total ? total : -1;
      m_position+=got;
      total+=got;
      output+=got;
      count-=static_cast<size_t>(got);
    }
    return total;
  }
private:
  VolumeIndex m_index;
  Backend m_backend;
  int64_t m_position=0;
  size_t m_readAhead=0, m_bufferValid=0;
  int64_t m_bufferStart=0;
  std::vector<uint8_t> m_buffer;
};
}
