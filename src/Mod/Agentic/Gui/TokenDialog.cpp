// SPDX-License-Identifier: LGPL-2.1-or-later

#include "PreCompiled.h"

#include <QClipboard>
#include <QGuiApplication>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QLabel>
#include <QLineEdit>
#include <QPointer>
#include <QPushButton>
#include <QTreeWidget>
#include <QVBoxLayout>

#include <Mod/Agentic/App/HttpServer.h>
#include <Mod/Agentic/App/Runtime.h>

#include "TokenDialog.h"

namespace Agentic
{

namespace
{

QPointer<TokenDialog> tokenWindow;

const AccessToken* findToken(int id)
{
    HttpServer* server = Runtime::instance().httpServer();
    if (!server) {
        return nullptr;
    }
    for (const AccessToken& token : server->tokens()) {
        if (token.id == id) {
            return &token;
        }
    }
    return nullptr;
}

}  // namespace

TokenDialog::TokenDialog(QWidget* parent)
    : QDialog(parent)
{
    setObjectName(QStringLiteral("Agentic_TokenDialog"));
    setWindowTitle(tr("Access tokens"));
    setModal(false);
    setAttribute(Qt::WA_DeleteOnClose);

    auto intro = new QLabel(
        tr("Bearer tokens accepted by the MCP server. They last until FreeCAD exits "
           "and are never saved.")
    );
    intro->setWordWrap(true);

    list = new QTreeWidget();
    list->setObjectName(QStringLiteral("Agentic_TokenList"));
    list->setHeaderLabels({tr("Label"), tr("Token"), tr("Created")});
    list->setRootIsDecorated(false);
    list->setSelectionMode(QAbstractItemView::SingleSelection);
    list->setEditTriggers(QAbstractItemView::NoEditTriggers);
    list->header()->setStretchLastSection(true);
    connect(list, &QTreeWidget::itemSelectionChanged, this, &TokenDialog::updateButtons);

    labelEdit = new QLineEdit();
    labelEdit->setObjectName(QStringLiteral("Agentic_TokenLabel"));
    labelEdit->setPlaceholderText(tr("label (optional)"));
    addButton = new QPushButton(tr("Add"));
    addButton->setObjectName(QStringLiteral("Agentic_TokenAdd"));
    addButton->setAutoDefault(false);
    connect(addButton, &QPushButton::clicked, this, &TokenDialog::addToken);
    connect(labelEdit, &QLineEdit::returnPressed, this, &TokenDialog::addToken);
    auto addRow = new QHBoxLayout();
    addRow->addWidget(labelEdit);
    addRow->addWidget(addButton);

    copyButton = new QPushButton(tr("Copy token"));
    copyButton->setObjectName(QStringLiteral("Agentic_TokenCopy"));
    connect(copyButton, &QPushButton::clicked, this, &TokenDialog::copyToken);
    copyCommandButton = new QPushButton(tr("Copy claude mcp add line"));
    copyCommandButton->setObjectName(QStringLiteral("Agentic_TokenCopyCommand"));
    connect(copyCommandButton, &QPushButton::clicked, this, &TokenDialog::copyCommand);
    deleteButton = new QPushButton(tr("Delete"));
    deleteButton->setObjectName(QStringLiteral("Agentic_TokenDelete"));
    connect(deleteButton, &QPushButton::clicked, this, &TokenDialog::deleteToken);
    for (QPushButton* button : {copyButton, copyCommandButton, deleteButton}) {
        button->setAutoDefault(false);
    }
    auto actionRow = new QHBoxLayout();
    actionRow->addWidget(copyButton);
    actionRow->addWidget(copyCommandButton);
    actionRow->addStretch();
    actionRow->addWidget(deleteButton);

    warning = new QLabel(tr("No tokens: every HTTP request is refused."));
    warning->setObjectName(QStringLiteral("Agentic_TokenWarning"));
    warning->setStyleSheet(QStringLiteral("color: red;"));

    auto close = new QPushButton(tr("Close"));
    close->setAutoDefault(false);
    connect(close, &QPushButton::clicked, this, &QDialog::close);
    auto closeRow = new QHBoxLayout();
    closeRow->addStretch();
    closeRow->addWidget(close);

    auto layout = new QVBoxLayout(this);
    layout->addWidget(intro);
    layout->addWidget(list);
    layout->addLayout(addRow);
    layout->addLayout(actionRow);
    layout->addWidget(warning);
    layout->addLayout(closeRow);

    resize(560, 300);
    refresh();
}

void TokenDialog::showWindow(QWidget* parent)
{
    if (!tokenWindow) {
        tokenWindow = new TokenDialog(parent);
    }
    tokenWindow->show();
    tokenWindow->raise();
    tokenWindow->activateWindow();
}

void TokenDialog::refresh()
{
    list->clear();
    HttpServer* server = Runtime::instance().httpServer();
    if (server) {
        for (const AccessToken& token : server->tokens()) {
            auto item = new QTreeWidgetItem(
                {token.label,
                 token.value.left(8) + QStringLiteral("..."),
                 token.created.toString(QStringLiteral("HH:mm:ss"))}
            );
            item->setData(0, Qt::UserRole, token.id);
            list->addTopLevelItem(item);
        }
    }
    warning->setVisible(list->topLevelItemCount() == 0);
    updateButtons();
}

void TokenDialog::updateButtons()
{
    const bool selected = selectedId() != 0;
    copyButton->setEnabled(selected);
    copyCommandButton->setEnabled(selected);
    deleteButton->setEnabled(selected);
}

int TokenDialog::selectedId() const
{
    const QList<QTreeWidgetItem*> items = list->selectedItems();
    return items.isEmpty() ? 0 : items.first()->data(0, Qt::UserRole).toInt();
}

void TokenDialog::addToken()
{
    HttpServer* server = Runtime::instance().httpServer();
    if (!server) {
        return;
    }
    const int id = server->addToken(labelEdit->text().trimmed()).id;
    labelEdit->clear();
    refresh();
    // Select the new token so that it can be copied right away.
    for (int i = 0; i < list->topLevelItemCount(); ++i) {
        if (list->topLevelItem(i)->data(0, Qt::UserRole).toInt() == id) {
            list->setCurrentItem(list->topLevelItem(i));
        }
    }
}

void TokenDialog::deleteToken()
{
    HttpServer* server = Runtime::instance().httpServer();
    const int id = selectedId();
    if (server && id != 0) {
        server->removeToken(id);
    }
    refresh();
}

void TokenDialog::copyToken()
{
    if (const AccessToken* token = findToken(selectedId())) {
        QGuiApplication::clipboard()->setText(token->value);
    }
}

void TokenDialog::copyCommand()
{
    HttpServer* server = Runtime::instance().httpServer();
    const AccessToken* token = findToken(selectedId());
    if (server && token) {
        QGuiApplication::clipboard()->setText(
            QStringLiteral(
                "claude mcp add --transport http freecad %1 --header \"Authorization: Bearer %2\""
            )
                .arg(server->url(), token->value)
        );
    }
}

}  // namespace Agentic
