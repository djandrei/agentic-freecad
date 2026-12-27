// SPDX-License-Identifier: LGPL-2.1-or-later

#include "PreCompiled.h"

#include <QHostAddress>
#include <QPointer>
#include <QRandomGenerator>
#include <QTcpSocket>
#include <QUrl>

#include <Base/Console.h>

#include "HttpServer.h"
#include "Protocol.h"

namespace Agentic
{

namespace
{

constexpr qint64 maxRequestBytes = 16 * 1024 * 1024;

QString randomToken()
{
    QString token;
    for (int i = 0; i < 4; ++i) {
        token += QString::number(QRandomGenerator::system()->generate64(), 16).rightJustified(16, '0');
    }
    return token;
}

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

HttpServer::HttpServer(Protocol& protocol, QObject* parent)
    : QObject(parent)
    , queue(protocol)
{
    startupToken = addToken(QStringLiteral("startup")).value;
    connect(&server, &QTcpServer::newConnection, this, &HttpServer::onNewConnection);
}

bool HttpServer::listen(quint16 port)
{
    return server.listen(QHostAddress::LocalHost, port);
}

void HttpServer::close()
{
    server.close();
    for (auto it = buffers.constBegin(); it != buffers.constEnd(); ++it) {
        QTcpSocket* socket = it.key();
        while (socket->bytesToWrite() > 0 && socket->waitForBytesWritten(1000)) {
        }
    }
}

quint16 HttpServer::port() const
{
    return server.serverPort();
}

QString HttpServer::token() const
{
    return startupToken;
}

const AccessToken& HttpServer::addToken(const QString& label)
{
    AccessToken token;
    token.id = nextTokenId++;
    token.label = label;
    token.value = randomToken();
    token.created = QDateTime::currentDateTime();
    tokenList.push_back(token);
    Base::Console().log("Agentic: access token {} added ({})\n", token.id, label.toStdString());
    return tokenList.back();
}

bool HttpServer::removeToken(int id)
{
    for (auto it = tokenList.begin(); it != tokenList.end(); ++it) {
        if (it->id == id) {
            Base::Console().log("Agentic: access token {} deleted ({})\n", id, it->label.toStdString());
            tokenList.erase(it);
            return true;
        }
    }
    return false;
}

const std::vector<AccessToken>& HttpServer::tokens() const
{
    return tokenList;
}

bool HttpServer::accepts(const QByteArray& authorization) const
{
    for (const AccessToken& token : tokenList) {
        if (authorization == "Bearer " + token.value.toUtf8()) {
            return true;
        }
    }
    return false;
}

QString HttpServer::url() const
{
    return QStringLiteral("http://127.0.0.1:%1/mcp").arg(server.serverPort());
}

void HttpServer::onNewConnection()
{
    while (QTcpSocket* socket = server.nextPendingConnection()) {
        buffers.insert(socket, QByteArray());
        connect(socket, &QTcpSocket::readyRead, this, &HttpServer::onReadyRead);
        connect(socket, &QTcpSocket::disconnected, this, &HttpServer::onDisconnected);
    }
}

void HttpServer::onDisconnected()
{
    auto socket = qobject_cast<QTcpSocket*>(sender());
    if (socket) {
        buffers.remove(socket);
        socket->deleteLater();
    }
}

void HttpServer::onReadyRead()
{
    auto socket = qobject_cast<QTcpSocket*>(sender());
    if (!socket) {
        return;
    }
    buffers[socket] += socket->readAll();
    if (buffers[socket].size() > maxRequestBytes) {
        respond(socket, 413, "Payload Too Large", "{}");
        return;
    }
    process(socket);
}

void HttpServer::process(QTcpSocket* socket)
{
    QByteArray& buffer = buffers[socket];
    const int headEnd = buffer.indexOf("\r\n\r\n");
    if (headEnd < 0) {
        return;  // wait for the complete head
    }
    const QByteArray head = buffer.left(headEnd);
    const Head parsed = parseHead(head);
    const qint64 contentLength = parsed.headers.value("content-length", "0").toLongLong();
    const int bodyStart = headEnd + 4;
    if (buffer.size() - bodyStart < contentLength) {
        return;  // wait for the complete body
    }
    const QByteArray body = buffer.mid(bodyStart, static_cast<int>(contentLength));
    buffer.remove(0, bodyStart + static_cast<int>(contentLength));
    handle(socket, head, body);
}

void HttpServer::handle(QTcpSocket* socket, const QByteArray& head, const QByteArray& body)
{
    const Head request = parseHead(head);

    if (request.path != "/mcp") {
        respond(socket, 404, "Not Found", R"({"error":"not found"})");
        return;
    }
    if (request.method != "POST") {
        respond(socket, 405, "Method Not Allowed", R"({"error":"POST only"})");
        return;
    }
    if (request.headers.contains("origin") && !originIsLocal(request.headers.value("origin"))) {
        respond(socket, 403, "Forbidden", R"({"error":"foreign origin"})");
        return;
    }
    if (!accepts(request.headers.value("authorization"))) {
        respond(socket, 401, "Unauthorized", R"({"error":"bearer token required"})");
        return;
    }

    // The client may be gone by the time a request that had to wait is answered.
    queue.submit(
        body.toStdString(),
        [client = QPointer<QTcpSocket>(socket)](const std::string& response) {
            if (!client) {
                return;
            }
            if (response.empty()) {
                respond(client, 202, "Accepted", QByteArray());
                return;
            }
            respond(client, 200, "OK", QByteArray::fromStdString(response));
        }
    );
}

void HttpServer::respond(
    QTcpSocket* socket,
    int status,
    const char* reason,
    const QByteArray& body,
    const char* contentType
)
{
    QByteArray out;
    out += "HTTP/1.1 " + QByteArray::number(status) + " " + reason + "\r\n";
    out += "Content-Type: ";
    out += contentType;
    out += "\r\n";
    out += "Content-Length: " + QByteArray::number(body.size()) + "\r\n";
    out += "Connection: close\r\n\r\n";
    out += body;
    socket->write(out);
    socket->disconnectFromHost();
}

}  // namespace Agentic
