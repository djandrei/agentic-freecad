// SPDX-License-Identifier: LGPL-2.1-or-later

#include <atomic>

#include "CancelRequest.h"
#include "Exception.h"

namespace
{
std::atomic<bool> requested {false};
}

void Base::CancelRequest::set(bool on)
{
    requested = on;
}

bool Base::CancelRequest::isSet()
{
    return requested;
}

void Base::CancelRequest::check()
{
    if (requested) {
        throw AbortException("Operation canceled");
    }
}
