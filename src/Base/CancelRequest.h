// SPDX-License-Identifier: LGPL-2.1-or-later

#pragma once

#include <FCGlobal.h>

namespace Base
{

/** A request to cancel whatever is running, made by a program instead of a person.
 *
 * The cancel state of the sequencer (Esc on the progress bar) belongs to one
 * operation: it is cleared when that operation ends, and a dialog asks the
 * person to confirm it. This request holds until the one who made it takes it
 * back, so it ends all the operations of a longer piece of work, and nothing
 * asks. SequencerBase::wasCanceled() is true while it is set.
 *
 * set() and isSet() can be called from any thread.
 */
class BaseExport CancelRequest
{
public:
    static void set(bool on);
    static bool isSet();
    /// Throws Base::AbortException while the request is set.
    static void check();
};

}  // namespace Base
