// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "VolumeIndex.h"
#include <utility>
#include <set>
#include <map>
#include <optional>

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
  // Set only by the native observer for RAR 1.5-4.x Stored Win32 v20/v29 or Unix v20 headers.
  bool legacyStoredSize = false;
  // RAR 1.5-4.x Mac v20 Stored, without LHD_LARGE.
  bool macStored20 = false;
  bool unknownSize = false;
  bool directory = false;
};

// One instance per successful archive listing. Deliberately rejects archives
// with any other file header, directories, redirects or unsupported flags.
class MemberCollector
{
public:
  explicit MemberCollector(bool allowSingle = false) : m_index(allowSingle) {}
  void Observe(const Observation& o)
  {
    if (m_failed)
      return;
    if (!o.eligible || o.member.empty() ||
        (m_seen && o.member != m_member) ||
        (!m_seen && (o.splitBefore || o.unknownSize)) ||
        (!o.unknownSize && o.unpacked <= 0))
    {
      m_failed = true;
      return;
    }
    if (!m_seen)
    {
      m_member = o.member;
      m_expected = o.unpacked;
      m_legacyChain = o.legacyStoredSize;
      m_macChain = o.macStored20;
      m_seen = true;
    }
    else if (o.unknownSize)
    {
      // Only a known first size followed exclusively by unknown-size
      // continuations of the same Mac v20 Stored member. Never do arithmetic
      // with UnRAR's unknown-size sentinel. Finish checks the exact byte sum.
      if (!m_macChain || !o.macStored20 || !o.splitBefore ||
          (!m_unknownTail && m_index.Extents().size() != 1))
      {
        m_failed = true;
        return;
      }
      m_unknownTail = true;
    }
    else
    {
      // Some old Win32 and Unix RAR sets put a constant placeholder in interior
      // split headers. The first and last size must still match exactly,
      // as must the successful listing and total of physical extents.
      m_legacyChain = m_legacyChain && o.legacyStoredSize;
      if (m_unknownTail || (m_usedPlaceholder && !m_legacyChain) ||
          (o.unpacked != m_expected &&
           (!m_legacyChain || !o.splitBefore || !o.splitAfter ||
            o.unpacked < o.packed)))
      {
        m_failed = true;
        return;
      }
      if (o.splitBefore && o.splitAfter)
      {
        if (m_middleSize != 0 && m_middleSize != o.unpacked)
        {
          m_failed = true;
          return;
        }
        m_middleSize = o.unpacked;
        m_usedPlaceholder = o.unpacked != m_expected;
      }
    }
    if (!m_index.Append(o.volume, o.physical, o.packed, o.volumeSize,
                        o.splitBefore, o.splitAfter, o.modified))
      m_failed = true;
  }

  const VolumeIndex* Finish(bool listingSucceeded, const std::string& member,
                            int64_t expectedSize) const
  {
    // Require corroboration by at least two matching interior headers
    // before allowing a smaller size. Keep rejecting a lone smaller value.
    if (m_usedPlaceholder && m_middleSize < m_expected && m_index.Extents().size() < 4)
      return nullptr;
    if (!listingSucceeded || m_failed || !m_seen || member != m_member ||
        expectedSize != m_expected || !m_index.Ready(expectedSize))
      return nullptr;
    return &m_index;
  }

  const VolumeIndex* Complete() const { return Finish(true, m_member, m_expected); }

private:
  VolumeIndex m_index;
  std::string m_member;
  int64_t m_expected = 0;
  int64_t m_middleSize = 0;
  bool m_legacyChain = false;
  bool m_usedPlaceholder = false;
  bool m_macChain = false;
  bool m_unknownTail = false;
  bool m_seen = false;
  bool m_failed = false;
};

// One archive may contain several separate, complete stored members. A
// rejected or incomplete member poisons the entire archive. Never build a
// listing from only a subset. Physical ordering and cross-member overlap are
// checked again in the persisted codec; the native listing must agree exactly.
struct MemberIndex
{
  std::string name;
  VolumeIndex index;
  std::optional<Extent> marker = {}; // zero-byte directory or empty file
  bool directory = false;
};
class VolumeCollector
{
public:
  void Observe(const Observation& o)
  {
    if (m_failed) return;
    if (++m_observations > 16384 || !o.eligible || o.member.empty() ||
        o.member.size() > 8192 || o.volume.size() > 32768)
    {
      m_failed = true;
      return;
    }
    if (m_members.empty() || m_members.back().name != o.member)
    {
      if ((!m_members.empty() && !m_members.back().Complete()) ||
          o.splitBefore || m_names.count(o.member) || m_members.size() >= 256)
      {
        m_failed = true;
        return;
      }
      m_names.insert(o.member);
      m_members.emplace_back(Entry{o.member});
    }
    auto& entry=m_members.back();
    if (o.packed==0 && o.unpacked==0 && !o.unknownSize && !o.splitBefore && !o.splitAfter)
    {
      if (entry.marker || entry.data.Complete() || entry.dataStarted || o.volume.empty() ||
          o.physical<0 || o.volumeSize<=0 || o.physical>o.volumeSize || o.modified<=0)
      { m_failed=true; return; }
      entry.marker=Extent{o.volume,0,o.physical,0,o.volumeSize,o.modified};
      entry.directory=o.directory;
      return;
    }
    if (entry.marker || o.directory) {m_failed=true; return;}
    entry.dataStarted=true;
    entry.data.Observe(o);
  }
  std::vector<MemberIndex> Members(bool listingSucceeded) const
  {
    std::vector<MemberIndex> out;
    if (!listingSucceeded || m_failed || m_members.empty()) return out;
    for (const auto& m : m_members)
    {
      if (m.marker) out.push_back({m.name,VolumeIndex(true),m.marker,m.directory});
      else
      {
        const auto* idx = m.data.Complete();
        if (!idx) return {};
        out.push_back({m.name, *idx});
      }
    }
    return out;
  }
  const VolumeIndex* Finish(bool listingSucceeded, const std::string& member,
                            int64_t expectedSize) const
  {
    if (!listingSucceeded || m_failed || m_members.size()!=1) return nullptr;
    auto* idx=m_members.front().data.Finish(true,member,expectedSize);
    return idx && idx->Extents().size()>1 ? idx : nullptr;
  }
  void AuthorizeCompleteListing() { m_authorized = true; }
  const VolumeIndex* FinishMember(bool listingSucceeded, const std::string& member,
                                  int64_t expectedSize) const
  {
    if (m_members.size()==1) return Finish(listingSucceeded,member,expectedSize);
    if (!listingSucceeded || m_failed || !m_authorized) return nullptr;
    for (const auto& m : m_members)
    {
      if (!m.Complete()) return nullptr;
    }
    for (const auto& m : m_members)
      if (m.name==member && !m.marker) return m.data.Finish(true,member,expectedSize);
    return nullptr;
  }
private:
  struct Entry
  {
    std::string name;
    MemberCollector data{true};
    std::optional<Extent> marker{};
    bool directory=false, dataStarted=false;
    bool Complete() const { return bool(marker) || data.Complete()!=nullptr; }
  };
  std::vector<Entry> m_members;
  std::set<std::string> m_names;
  size_t m_observations=0;
  bool m_failed=false;
  bool m_authorized=false;
};
}
