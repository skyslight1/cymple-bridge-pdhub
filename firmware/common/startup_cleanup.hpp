// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <stddef.h>
namespace bridge {
// Only for pre-queue startup failures. Check every descriptor before freeing any
// buffer, so a mistaken call while DMA owns a slot cannot partially tear down.
// A failed spi_slave_initialize does not grant ownership of the SPI host;
// do not call spi_slave_free on a host that might belong to another component.
template<class DescriptorType, size_t N, class Free>
constexpr bool releaseStartupStaging(DescriptorType (&descriptors)[N], Free freeBuffer) {
 for(const auto& d:descriptors)if(d.owned)return false;
 for(auto& d:descriptors) {
  if(d.tx){freeBuffer(d.tx);d.tx=nullptr;}
  if(d.rx){freeBuffer(d.rx);d.rx=nullptr;}
 }
 return true;
}
}
