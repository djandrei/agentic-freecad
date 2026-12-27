// SPDX-License-Identifier: LGPL-2.1-or-later

#pragma once

#include <functional>

#include <QByteArray>
#include <QHash>
#include <QObject>
#include <QTcpServer>

class QTcpSocket;

namespace Agentic
{

/// The sockets of the HTTP transport. Lives on a thread of its own, so that a
/// request is read, and a cancellation acted on, while a tool call keeps the
/// main thread busy.
class HttpListener: public QObject
{
    Q_OBJECT

public:
    /// The client an Authorization header belongs to, or empty to refuse it.
    using Authenticate = std::function<QByteArray(const QByteArray& authorization)>;
    /// Takes a request over; it is answered with answer(connection, ...).
    using Forward
        = std::function<void(quint64 connection, const QByteArray& client, const QByteArray& body)>;

    HttpListener(Authenticate authenticate, Forward forward);

    // Each of these runs on the listener's thread.
    bool listen(quint16 port);
    quint16 port() const;
    /// Sends the response; an empty body is the answer to a notification.
    void answer(quint64 connection, const QByteArray& body);
    /// Stops listening and writes out what is still in the sockets' buffers.
    void close();

private:
    void onNewConnection();
    void read(quint64 connection);
    void handle(quint64 connection, const QByteArray& head, const QByteArray& body);
    void respond(quint64 connection, int status, const char* reason, const QByteArray& body);

    struct Connection
    {
        QTcpSocket* socket {nullptr};
        QByteArray buffer;
    };

    Authenticate authenticate;
    Forward forward;
    QTcpServer server;
    QHash<quint64, Connection> connections;
    quint64 nextConnection {1};
};

}  // namespace Agentic
