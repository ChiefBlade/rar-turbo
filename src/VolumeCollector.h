// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "VolumeIndex.h"

namespace rarturbo
{
struct Observation
{
  std::string volume;
  std::string member;
  int64_t physical;
  int64_t packed;
  int64_t volumeSize;
  int64_t unpacked;
  bool splitBefore;
  bool splitAfter;
  bool eligible;
  int64_t modified = 0;
};

// One instance per successful archive listing. Deliberately rejects archives
// with any other file header, directories, redirects or unsupported flags.
class VolumeCollector
{
public:
  void Observe(const Observation& o)
  {
    if (m_failed)
      return;
    if (!o.eligible || o.member.empty() ||
        (m_seen && o.member != m_member) ||
        (!m_seen && o.splitBefore) || o.unpacked <= 0 ||
        (m_seen && o.unpacked != m_expected))
    {
      m_failed = true;
      return;
    }
    if (!m_seen)
    {
      m_member = o.member;
      m_expected = o.unpacked;
      m_seen = true;
    }
    if (!m_index.Append(o.volume, o.physical, o.packed, o.volumeSize,
                        o.splitBefore, o.splitAfter, o.modified))
      m_failed = true;
  }

  const VolumeIndex* Finish(bool listingSucceeded, const std::string& member,
                            int64_t expectedSize) const
  {
    if (!listingSucceeded || m_failed || !m_seen || member != m_member ||
        expectedSize != m_expected || !m_index.Ready(expectedSize))
      return nullptr;
    return &m_index;
  }

private:
  VolumeIndex m_index;
  std::string m_member;
  int64_t m_expected = 0;
  bool m_seen = false;
  bool m_failed = false;
};
}
