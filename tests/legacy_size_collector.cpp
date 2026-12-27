// SPDX-License-Identifier: GPL-2.0-or-later
#include "../src/VolumeCollector.h"
#include <cassert>
#include <iostream>

using rarturbo::VolumeCollector;
using rarturbo::Observation;
constexpr int64_t total = 170000;
constexpr int64_t placeholder = 1200000000;

static Observation part(int i, int64_t unpacked, bool legacy=true)
{
  const int64_t packed = i==2 ? 50000 : 60000;
  Observation o{i==0 ? "test.rar" : i==1 ? "test.r00" : "test.r01",
                "movie.bin", 118, packed, 118+packed, unpacked,
                i!=0, i!=2, true, 123};
  o.legacyStoredSize = legacy;
  return o;
}

int main()
{
  // Positive reproducer: first/last agree, intermediate contains a larger
  // placeholder. Same synthetic member, complete chain, exact packed sum.
  VolumeCollector legacy;
  legacy.Observe(part(0,total));
  legacy.Observe(part(1,placeholder));
  legacy.Observe(part(2,total));
  assert(legacy.Finish(true,"movie.bin",total));
  assert(!legacy.Finish(false,"movie.bin",total));
  assert(!legacy.Finish(true,"movie.bin",total+1));
  assert(!legacy.Finish(true,"other.bin",total));

  VolumeCollector ordinary;
  for(int i=0;i<3;++i) ordinary.Observe(part(i,total,false));
  assert(ordinary.Finish(true,"movie.bin",total));

  auto reject = [](Observation first, Observation mid, Observation last) {
    VolumeCollector c;
    c.Observe(first); c.Observe(mid); c.Observe(last);
    assert(!c.Finish(true,"movie.bin",total));
  };
  reject(part(0,total,false),part(1,placeholder),part(2,total));
  reject(part(0,total),part(1,placeholder,false),part(2,total));
  reject(part(0,total),part(1,placeholder),part(2,total,false));
  reject(part(0,total),part(1,placeholder),part(2,placeholder));
  reject(part(0,total),part(1,total-1),part(2,total));
  reject(part(0,total),part(1,0),part(2,total));
  auto bad=part(1,placeholder); bad.eligible=false;
  reject(part(0,total),bad,part(2,total));
  bad=part(1,placeholder); bad.member="different.bin";
  reject(part(0,total),bad,part(2,total));
  bad=part(1,placeholder); bad.splitBefore=false;
  reject(part(0,total),bad,part(2,total));
  bad=part(1,placeholder); bad.splitAfter=false;
  reject(part(0,total),bad,part(2,total));
  bad=part(1,placeholder); bad.volumeSize--;
  reject(part(0,total),bad,part(2,total));
  bad=part(1,placeholder); bad.packed--;
  reject(part(0,total),bad,part(2,total));
  bad=part(1,placeholder); bad.volume="test.rar";
  reject(part(0,total),bad,part(2,total));
  VolumeCollector broken;
  broken.Observe(part(0,total)); broken.Observe(part(1,placeholder));
  assert(!broken.Finish(true,"movie.bin",total));
  VolumeCollector uniform;
  auto extraGood=part(1,placeholder); extraGood.volume="test.r02";
  uniform.Observe(part(0,230000)); uniform.Observe(part(1,placeholder));
  uniform.Observe(extraGood); uniform.Observe(part(2,230000));
  assert(uniform.Finish(true,"movie.bin",230000));
  VolumeCollector varying;
  auto extra=part(1,placeholder+1); extra.volume="test.r02";
  varying.Observe(part(0,230000)); varying.Observe(part(1,placeholder));
  varying.Observe(extra); varying.Observe(part(2,230000));
  assert(!varying.Finish(true,"movie.bin",230000));
  std::cout << "Legacy stored placeholder acceptance and rejection tests passed\n";
}
