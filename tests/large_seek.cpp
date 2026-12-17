// SPDX-License-Identifier: GPL-2.0-or-later
#include "../src/IndexedReader.h"
#include <cassert>
#include <iostream>

using namespace rarturbo;
constexpr int64_t GiB = int64_t{1} << 30;

static uint8_t sample(int64_t offset)
{
  return static_cast<uint8_t>(offset ^ (offset >> 31) ^ (offset >> 32));
}

struct Synthetic
{
  int64_t ReadAt(const Extent& e, int64_t physical, uint8_t* out, size_t count)
  {
    assert(physical >= e.physical);
    assert(static_cast<int64_t>(count) <= e.volumeSize - physical);
    const int64_t start = (e.volume == "first" ? 0 : 4 * GiB) + physical - 101;
    for (size_t i = 0; i < count; ++i)
      out[i] = sample(start + static_cast<int64_t>(i));
    return static_cast<int64_t>(count);
  }
};

int main()
{
  static_assert(sizeof(size_t) * 8 == EXPECT_BITS);
  VolumeIndex index;
  assert(index.Append("first", 101, 4*GiB, 4*GiB+101, false, true, 1));
  assert(index.Append("last", 101, GiB, GiB+101, true, false, 1));
  for (size_t buffer : {0, 131072})
  {
    IndexedReader<Synthetic> reader(index, Synthetic{}, buffer);
    uint8_t data[32];
    for (int64_t start : {2*GiB-8, 4*GiB-8, 4*GiB+9, 2*GiB+9})
    {
      assert(reader.Seek(start, SEEK_SET) == start);
      assert(reader.Read(data, sizeof(data)) == 32);
      for (int i=0; i<32; ++i) assert(data[i] == sample(start+i));
      assert(reader.Position() == start+32);
    }
    assert(reader.Seek(-8, SEEK_END) == 5*GiB-8);
    assert(reader.Read(data, sizeof(data)) == 8);
    assert(reader.Seek(-4*GiB, SEEK_CUR) == GiB);
    assert(reader.Seek(5*GiB+1, SEEK_SET) == -1);
    assert(reader.Position() == GiB);
  }
  std::cout << EXPECT_BITS << "-bit large seek checks passed\n";
}
