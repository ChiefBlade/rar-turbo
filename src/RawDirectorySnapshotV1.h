// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "BatchValidation.h"

namespace rarturbo
{
// Draft ABI for an OPTIONAL Kodi interface, not currently implemented by Kodi.
// Query via kodi::addon::GetInterface(Name, Version). Never reinterpret or
// extend VFSDirEntry in place: older cores do not initialize all its fields.
// Provider must receive exact source URL and use the same auth/path handling
// as StatFile. Return success only for a complete fresh raw SMB listing.
// The callback is synchronous; its name pointer is only valid during the call.
inline constexpr char RawDirectoryInterfaceName[] = "kodi.filesystem.raw-directory-stat";
inline constexpr char RawDirectoryInterfaceVersion[] = "1.0.0";
using RawDirectoryVisitor = int (*)(void*, const char*, int64_t, int64_t, int);
struct RawDirectoryInterfaceV1
{
  int (*list)(const char* parent, void* context, RawDirectoryVisitor visitor);
};

inline bool ReadRawDirectory(const RawDirectoryInterfaceV1* api,
                             const std::string& parent, DirectorySnapshot& out)
{
  out = {};
  if (!api || !api->list || parent.empty()) return false;
  struct State { DirectorySnapshot snapshot; bool failed = false; };
  State state;
  state.snapshot.parent = parent;
  const auto visit = [](void* opaque, const char* name, int64_t size, int64_t modified,
                        int regular) -> int {
    auto& s = *static_cast<State*>(opaque);
    if (s.failed) return 0;
    try
    {
      if (!name || (regular != 0 && regular != 1) ||
          s.snapshot.entries.size() >= 100000 || !BatchValidation::SimpleName(name))
      {
        s.failed = true;
        return 0;
      }
      s.snapshot.entries.push_back({name, size, modified, regular == 1});
      return 1;
    }
    catch (...)
    {
      s.failed = true;
      return 0;
    }
  };
  if (api->list(parent.c_str(), &state, visit) != 1 || state.failed) return false;
  state.snapshot.completeFreshRaw = true;
  out = std::move(state.snapshot);
  return true;
}
}
