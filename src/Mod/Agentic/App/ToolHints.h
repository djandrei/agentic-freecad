// SPDX-License-Identifier: LGPL-2.1-or-later

#pragma once

#include <string>

#include <nlohmann/json.hpp>

namespace Agentic
{

/// The MCP annotations of a tool (readOnlyHint, destructiveHint,
/// idempotentHint, openWorldHint), or null for a name that is not in the
/// table. Clients use them to decide which calls need a confirmation.
nlohmann::json toolAnnotations(const std::string& name);

}  // namespace Agentic
