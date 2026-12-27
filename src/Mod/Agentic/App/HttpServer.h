// SPDX-License-Identifier: LGPL-2.1-or-later

#pragma once

#include <functional>
#include <string>
#include <vector>

#include <QByteArray>
#include <QDateTime>
#include <QHash>
#include <QObject>
#include <QString>
#include <QTcpServer>

#include <Mod/Agentic/AgenticGlobal.h>

#include "RequestQueue.h"

class QTcpSocket;

namespace Agentic
{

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
/// with one token labelled "startup"; the viewer adds and deletes tokens. Qt sockets deliver on the
/// thread that owns the server, the main thread, so requests already run
/// where the documents and the interpreter live, one at a time (RequestQueue).
class AgenticExport HttpServer: public QObject
{
    Q_OBJECT

public:
    explicit HttpServer(Protocol& protocol, QObject* parent = nullptr);

    bool listen(quint16 port);
    /// Stops listening and writes out the responses still in the sockets'
    /// buffers. Called once, before the process ends.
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


private Q_SLOTS:
    void onNewConnection();
    void onReadyRead();
    void onDisconnected();

private:
    void process(QTcpSocket* socket);
    void handle(QTcpSocket* socket, const QByteArray& head, const QByteArray& body);
    static void respond(
        QTcpSocket* socket,
        int status,
        const char* reason,
        const QByteArray& body,
        const char* contentType = "application/json"
    );

    RequestQueue queue;
    QTcpServer server;
    QString startupToken;
    std::vector<AccessToken> tokenList;
    int nextTokenId {1};
    QHash<QTcpSocket*, QByteArray> buffers;
};

}  // namespace Agentic
