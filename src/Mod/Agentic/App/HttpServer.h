// SPDX-License-Identifier: LGPL-2.1-or-later

#pragma once

#include <mutex>
#include <string>
#include <vector>

#include <QByteArray>
#include <QDateTime>
#include <QObject>
#include <QString>
#include <QThread>

#include <Mod/Agentic/AgenticGlobal.h>

#include "RequestQueue.h"

namespace Agentic
{

class HttpListener;
class Protocol;

/// A bearer token accepted by the HTTP transport. Tokens live in memory for
/// the life of the process only; they are never written anywhere.
struct AccessToken
{
    int id {0};
    QString label;
    QString value;
    QDateTime created;
};

/// The HTTP transport: MCP Streamable HTTP without the SSE stream.
///
/// Listens on 127.0.0.1 only. Every request is a POST to /mcp carrying one
/// JSON-RPC message; the response carries the JSON-RPC response, or 202 for
/// a notification. A bearer token from the token list is required, and a
/// request with an Origin header that is not local is refused. The list starts
/// with one token labelled "startup"; the viewer adds and deletes tokens. The
/// sockets live on a thread of their own (HttpListener); requests are handled on
/// the main thread, where the documents and the interpreter live, one at a time
/// (RequestQueue). A cancellation is acted on at once.
class AgenticExport HttpServer: public QObject
{
    Q_OBJECT

public:
    explicit HttpServer(Protocol& protocol, QObject* parent = nullptr);
    ~HttpServer() override;

    bool listen(quint16 port);
    /// Stops listening, writes out the responses still in the sockets' buffers
    /// and ends the thread.
    void close();
    quint16 port() const;
    /// The token created at start (printed on stderr), even after it was deleted.
    QString token() const;
    QString url() const;

    /// Adds a token with a fresh random value and returns it.
    const AccessToken& addToken(const QString& label);
    /// Removes the token with this id; false when there is none.
    bool removeToken(int id);
    const std::vector<AccessToken>& tokens() const;
    /// True when `authorization` is "Bearer <value>" for a token in the list.
    bool accepts(const QByteArray& authorization) const;


private:
    /// Names the token in an Authorization header, or empty when it is not valid.
    QByteArray clientOf(const QByteArray& authorization) const;
    void receive(quint64 connection, const QByteArray& client, const QByteArray& body);

    RequestQueue queue;
    QThread thread;
    HttpListener* listener {nullptr};  ///< lives on the thread
    quint16 listeningPort {0};
    mutable std::mutex tokenMutex;  ///< the listener's thread reads the list
    QString startupToken;
    std::vector<AccessToken> tokenList;
    int nextTokenId {1};
};

}  // namespace Agentic
