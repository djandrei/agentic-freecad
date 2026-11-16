// SPDX-License-Identifier: LGPL-2.1-or-later

#include <gtest/gtest.h>
#include "src/App/InitApplication.h"

#include <QRegularExpression>

#include <Mod/Agentic/App/HttpServer.h>
#include <Mod/Agentic/App/Runtime.h>

using Agentic::HttpServer;

class HttpServerTokens: public ::testing::Test
{
protected:
    static void SetUpTestSuite()
    {
        tests::initApplication();
    }

    static QByteArray bearer(const QString& value)
    {
        return "Bearer " + value.toUtf8();
    }

    HttpServer server {Agentic::Runtime::instance().protocol()};
};

TEST_F(HttpServerTokens, startsWithTheStartupToken)
{
    ASSERT_EQ(server.tokens().size(), 1U);
    EXPECT_EQ(server.tokens()[0].label, QStringLiteral("startup"));
    EXPECT_EQ(server.tokens()[0].value, server.token());
    EXPECT_TRUE(server.accepts(bearer(server.token())));
}

TEST_F(HttpServerTokens, addedTokenIsRandomAndAccepted)
{
    const Agentic::AccessToken added = server.addToken(QStringLiteral("x"));
    EXPECT_TRUE(QRegularExpression(QStringLiteral("^[0-9a-f]{64}$")).match(added.value).hasMatch());
    EXPECT_NE(added.value, server.token());
    EXPECT_NE(added.id, server.tokens()[0].id);
    EXPECT_EQ(server.tokens().size(), 2U);
    EXPECT_TRUE(server.accepts(bearer(added.value)));
    EXPECT_TRUE(server.accepts(bearer(server.token())));
}

TEST_F(HttpServerTokens, removedTokenIsRefused)
{
    const int startupId = server.tokens()[0].id;
    const QString startup = server.token();
    const Agentic::AccessToken added = server.addToken(QString());
    EXPECT_TRUE(server.removeToken(startupId));
    EXPECT_FALSE(server.accepts(bearer(startup)));
    EXPECT_TRUE(server.accepts(bearer(added.value)));
    EXPECT_EQ(server.token(), startup);  // still reports the value printed at start
    EXPECT_FALSE(server.removeToken(startupId));
    EXPECT_FALSE(server.removeToken(9999));
}

TEST_F(HttpServerTokens, noTokensRefusesEverything)
{
    const QString startup = server.token();
    EXPECT_TRUE(server.removeToken(server.tokens()[0].id));
    EXPECT_TRUE(server.tokens().empty());
    EXPECT_FALSE(server.accepts(bearer(startup)));
    EXPECT_FALSE(server.accepts(QByteArray()));
}

TEST_F(HttpServerTokens, malformedHeadersAreRefused)
{
    const QByteArray value = server.token().toUtf8();
    EXPECT_FALSE(server.accepts(QByteArray()));
    EXPECT_FALSE(server.accepts("Bearer "));
    EXPECT_FALSE(server.accepts("Bearer " + value + "x"));
    EXPECT_FALSE(server.accepts("bearer " + value));
    EXPECT_FALSE(server.accepts(value));
}
