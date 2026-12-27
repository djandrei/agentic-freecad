// SPDX-License-Identifier: LGPL-2.1-or-later

#include "PreCompiled.h"

#include <QCoreApplication>
#include <QRandomGenerator>

#include <Base/Console.h>

#include "CallControl.h"
#include "HttpListener.h"
#include "HttpServer.h"
#include "Protocol.h"

namespace Agentic
{

namespace
{

QString randomToken()
{
    QString token;
    for (int i = 0; i < 4; ++i) {
        token += QString::number(QRandomGenerator::system()->generate64(), 16).rightJustified(16, '0');
    }
    return token;
}

}  // namespace

HttpServer::HttpServer(Protocol& protocol, QObject* parent)
    : QObject(parent)
    , queue(protocol)
{
    startupToken = addToken(QStringLiteral("startup")).value;
}

HttpServer::~HttpServer()
{
    close();
}

bool HttpServer::listen(quint16 port)
{
    listener = new HttpListener(
        [this](const QByteArray& authorization) { return clientOf(authorization); },
        [this](quint64 connection, const QByteArray& client, const QByteArray& body) {
            receive(connection, client, body);
        }
    );
    listener->moveToThread(&thread);
    thread.setObjectName(QStringLiteral("AgenticHttp"));
    connect(&thread, &QThread::finished, listener, &QObject::deleteLater);
    thread.start();

    bool listening = false;
    QMetaObject::invokeMethod(
        listener,
        [&] {
            listening = listener->listen(port);
            listeningPort = listener->port();
        },
        Qt::BlockingQueuedConnection
    );
    if (!listening) {
        close();
        return false;
    }
    // However the event loop ends, the thread ends before the process does.
    connect(QCoreApplication::instance(), &QCoreApplication::aboutToQuit, this, &HttpServer::close);
    return true;
}

void HttpServer::close()
{
    if (!listener) {
        return;
    }
    // Runs after the answers that were handed to the listener before.
    QMetaObject::invokeMethod(listener, [this] { listener->close(); }, Qt::BlockingQueuedConnection);
    thread.quit();
    thread.wait();
    listener = nullptr;
}

// Runs on the listener's thread.
void HttpServer::receive(quint64 connection, const QByteArray& client, const QByteArray& body)
{
    std::string line = body.toStdString();
    std::string key;
    if (CallControl::instance().receive(client.toStdString(), line, key)) {
        listener->answer(connection, QByteArray());
        return;
    }
    QMetaObject::invokeMethod(
        this,
        [this, connection, line = std::move(line), key = std::move(key)] {
            queue.submit(line, key, [this, connection](const std::string& response, bool) {
                if (!listener) {
                    return;  // closed while the request ran
                }
                QMetaObject::invokeMethod(
                    listener,
                    [listener = listener, connection, body = QByteArray::fromStdString(response)] {
                        listener->answer(connection, body);
                    },
                    Qt::QueuedConnection
                );
            });
        },
        Qt::QueuedConnection
    );
}

quint16 HttpServer::port() const
{
    return listeningPort;
}

QString HttpServer::token() const
{
    return startupToken;
}

const AccessToken& HttpServer::addToken(const QString& label)
{
    const std::lock_guard<std::mutex> lock(tokenMutex);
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
    const std::lock_guard<std::mutex> lock(tokenMutex);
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
    return !clientOf(authorization).isEmpty();
}

QByteArray HttpServer::clientOf(const QByteArray& authorization) const
{
    const std::lock_guard<std::mutex> lock(tokenMutex);
    for (const AccessToken& token : tokenList) {
        if (authorization == "Bearer " + token.value.toUtf8()) {
            return "token" + QByteArray::number(token.id);
        }
    }
    return {};
}

QString HttpServer::url() const
{
    return QStringLiteral("http://127.0.0.1:%1/mcp").arg(listeningPort);
}

}  // namespace Agentic
