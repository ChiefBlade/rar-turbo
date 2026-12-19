// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "IndexCodec.h"
#include <string>

namespace rarturbo
{
enum class RemoteResult { Unavailable, Mismatch, Match };
enum class RemoteMode { Off, Shadow, Fast };
// Calls the configured server once. Never caches a successful proof.
RemoteMode ConfiguredRemoteMode();
RemoteResult RemoteValidate(const std::string& archive, const std::string& member,
                            const VolumeIndex& index);
RemoteResult RemoteValidateRecord(const std::string& archive, const std::string& record);
void DisableRemoteAfterDisagreement();
// Production wrapper: retain legacy checks on miss, timeout, mismatch,
// and shadow mode. The per-volume ReadAt guards remain unchanged.
template<class Legacy>
bool ValidateWithRemote(RemoteMode mode, RemoteResult result, Legacy&& legacy)
{
  if (mode == RemoteMode::Fast && result == RemoteResult::Match)
    return true;
  return legacy();
}
}
