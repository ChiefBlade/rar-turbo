// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <algorithm>
#include <cstdint>
#include <limits>
#include <string>
#include <vector>

namespace rarturbo
{
struct Extent
{
  std::string volume;
  int64_t logical;
  int64_t physical;
  int64_t length;
  int64_t volumeSize;
  int64_t modified;
};

class VolumeIndex
{
public:
  VolumeIndex(bool allowSingle = false) : m_allowSingle(allowSingle) {}
  bool Append(const std::string& volume, int64_t physical, int64_t length,
              int64_t volumeSize, bool splitBefore, bool splitAfter, int64_t modified = 0)
  {
    if (m_failed || m_complete || volume.empty() || physical < 0 ||
        length <= 0 || volumeSize < physical || length > volumeSize - physical ||
        length > std::numeric_limits<int64_t>::max() - m_size ||
        splitBefore != !m_extents.empty() ||
        std::any_of(m_extents.begin(), m_extents.end(),
                    [&](const Extent& e) { return e.volume == volume; }))
    {
      m_failed = true;
      return false;
    }
    m_extents.push_back({volume, m_size, physical, length, volumeSize, modified});
    m_size += length;
    m_complete = !splitAfter;
    return true;
  }

  bool Ready(int64_t expectedSize) const
  {
    return !m_failed && m_complete && (m_extents.size() > 1 || (m_allowSingle && m_extents.size() == 1)) &&
           expectedSize == m_size;
  }

  const Extent* Locate(int64_t position) const
  {
    if (!Ready(m_size) || position < 0 || position >= m_size)
      return nullptr;
    auto it = std::upper_bound(m_extents.begin(), m_extents.end(), position,
                              [](int64_t p, const Extent& e) { return p < e.logical; });
    return &*--it;
  }

  const std::vector<Extent>& Extents() const { return m_extents; }
  int64_t Size() const { return m_size; }

  // Bounded SEEK_SET / SEEK_CUR / SEEK_END calculation without overflow.
  bool Resolve(int64_t base, int64_t offset, int64_t& result) const
  {
    if (!Ready(m_size) || base < 0 || base > m_size ||
        offset < -base || offset > m_size - base)
      return false;
    result = base + offset;
    return true;
  }

private:
  std::vector<Extent> m_extents;
  int64_t m_size = 0;
  bool m_complete = false;
  bool m_allowSingle = false;
  bool m_failed = false;
};
}
