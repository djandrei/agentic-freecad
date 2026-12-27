// SPDX-License-Identifier: LGPL-2.1-or-later

#include "PreCompiled.h"

#include <QHostAddress>
#include <QTcpSocket>
#include <QUrl>

#include "CallControl.h"
#include "HttpListener.h"

namespace Agentic
{

namespace
{

constexpr qint64 maxRequestBytes = 16 * 1024 * 1024;

struct Head
{
    QByteArray method;
    QByteArray path;
    QHash<QByteArray, QByteArray> headers;  // lower-case names
};

Head parseHead(const QByteArray& head)
{
    Head parsed;
    const QList<QByteArray> lines = head.split('\n');
    if (lines.isEmpty()) {
        return parsed;
    }
    const QList<QByteArray> requestLine = lines.first().trimmed().split(' ');
    if (requestLine.size() >= 2) {
        parsed.method = requestLine[0];
        parsed.path = requestLine[1];
    }
    for (int i = 1; i < lines.size(); ++i) {
        const QByteArray line = lines[i].trimmed();
        const int colon = line.indexOf(':');
        if (colon > 0) {
            parsed.headers.insert(line.left(colon).toLower(), line.mid(colon + 1).trimmed());
        }
    }
    return parsed;
}

bool originIsLocal(const QByteArray& origin)
{
    const QUrl url(QString::fromUtf8(origin));
    const QString host = url.host().toLower();
    return host == QLatin1String("localhost") || host == QLatin1String("127.0.0.1")
        || host == QLatin1String("::1");
}

}  // namespace

HttpListener::HttpListener(Authenticate authenticate, Forward forward)
    : authenticate(std::move(authenticate))
    , forward(std::move(forward))
    , server(this)
{
    connect(&server, &QTcpServer::newConnection, this, &HttpListener::onNewConnection);
}

bool HttpListener::listen(quint16 port)
{
    return server.listen(QHostAddress::LocalHost, port);
}

quint16 HttpListener::port() const
{
    return server.serverPort();
}

void HttpListener::close()
{
    server.close();
    for (const Connection& connection : std::as_const(connections)) {
        QTcpSocket* socket = connection.socket;
        while (socket->bytesToWrite() > 0 && socket->waitForBytesWritten(1000)) {
        }
    }
}

void HttpListener::onNewConnection()
{
    while (QTcpSocket* socket = server.nextPendingConnection()) {
        const quint64 id = nextConnection++;
        connections.insert(id, {socket, QByteArray()});
        connect(socket, &QTcpSocket::readyRead, this, [this, id] { read(id); });
        connect(socket, &QTcpSocket::disconnected, this, [this, id, socket] {
            connections.remove(id);
            socket->deleteLater();
        });
    }
}

void HttpListener::read(quint64 id)
{
    auto it = connections.find(id);
    if (it == connections.end()) {
        return;
    }
    QByteArray& buffer = it->buffer;
    buffer += it->socket->readAll();
    if (buffer.size() > maxRequestBytes) {
        respond(id, 413, "Payload Too Large", "{}");
        return;
    }
    const int headEnd = buffer.indexOf("\r\n\r\n");
    if (headEnd < 0) {
        return;  // wait for the complete head
    }
    const QByteArray head = buffer.left(headEnd);
    const qint64 contentLength = parseHead(head).headers.value("content-length", "0").toLongLong();
    const int bodyStart = headEnd + 4;
    if (buffer.size() - bodyStart < contentLength) {
        return;  // wait for the complete body
    }
    const QByteArray body = buffer.mid(bodyStart, static_cast<int>(contentLength));
    buffer.remove(0, bodyStart + static_cast<int>(contentLength));
    handle(id, head, body);
}

void HttpListener::handle(quint64 connection, const QByteArray& head, const QByteArray& body)
{
    const Head request = parseHead(head);

    if (request.path != "/mcp") {
        respond(connection, 404, "Not Found", R"({"error":"not found"})");
        return;
    }
    if (request.method != "POST") {
        respond(connection, 405, "Method Not Allowed", R"({"error":"POST only"})");
        return;
    }
    if (request.headers.contains("origin") && !originIsLocal(request.headers.value("origin"))) {
        respond(connection, 403, "Forbidden", R"({"error":"foreign origin"})");
        return;
    }
    const QByteArray client = authenticate(request.headers.value("authorization"));
    if (client.isEmpty()) {
        respond(connection, 401, "Unauthorized", R"({"error":"bearer token required"})");
        return;
    }
    forward(connection, client, body);
}

void HttpListener::answer(quint64 connection, const QByteArray& body)
{
    if (body.isEmpty()) {
        respond(connection, 202, "Accepted", body);
        return;
    }
    respond(connection, 200, "OK", body);
}

void HttpListener::respond(quint64 connection, int status, const char* reason, const QByteArray& body)
{
    auto it = connections.find(connection);
    if (it == connections.end()) {
        return;  // the client has gone
    }
    QByteArray out;
    out += "HTTP/1.1 " + QByteArray::number(status) + " " + reason + "\r\n";
    out += "Content-Type: application/json\r\n";
    out += "Content-Length: " + QByteArray::number(body.size()) + "\r\n";
    out += "Connection: close\r\n\r\n";
    out += body;
    QTcpSocket* socket = it->socket;
    socket->write(out);
    socket->disconnectFromHost();
}

}  // namespace Agentic
