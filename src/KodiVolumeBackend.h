// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "IndexedReader.h"
#include <kodi/Filesystem.h>
#include <memory>

namespace rarturbo
{
class KodiVolumeBackend
{
public:
  bool Validate(const VolumeIndex& index) const
  {
    for (const auto& e : index.Extents())
      if (!Matches(e))
        return false;
    return true;
  }
  int64_t ReadAt(const Extent& e, int64_t pos, uint8_t* out, size_t count)
  {
    if (!m_file || m_volume != e.volume)
    {
      m_file.reset();
      if (!Matches(e))
        return -1;
      std::unique_ptr<kodi::vfs::CFile> file(new kodi::vfs::CFile);
      if (!file->OpenFile(e.volume, 0) || file->GetLength() != e.volumeSize)
        return -1;
      m_file=std::move(file);
      m_volume=e.volume;
    }
    if (m_file->GetPosition()!=pos && m_file->Seek(pos, SEEK_SET)!=pos)
      return -1;
    return m_file->Read(out,count);
  }
private:
  static bool Matches(const Extent& e)
  {
    kodi::vfs::FileStatus status;
    return e.modified > 0 && kodi::vfs::StatFile(e.volume,status) &&
           status.GetSize()==static_cast<uint64_t>(e.volumeSize) &&
           static_cast<int64_t>(status.GetModificationTime())==e.modified;
  }
  std::unique_ptr<kodi::vfs::CFile> m_file;
  std::string m_volume;
};
using KodiReader=IndexedReader<KodiVolumeBackend>;
}
